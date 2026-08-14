# KTV Framework & SDK — Full Specification

**Package:** `ktv` v0.1.0 · **Schema:** `ktv/v1` · **Python:** ≥3.10 (tested on 3.14)
**Status:** Data-plane runtime is implemented and tested (19/19). Control-plane: Session,
Iteration, Loop, MCP implemented; Agent/A2A/APIM are schema-level (experimental).

This document specifies the framework that operationalizes the
[KTV Unified Object Model](ktv-object-model.md). The model defines *what* the objects are;
this spec defines *how* the SDK, tools, orchestration, and CLI behave.

---

## 1. Goals & non-goals

**Goals**
- One envelope (`KtvDocument`) and one validator for every KTV artifact.
- Wrap — never rewrite — the four existing runtimes (Sanitizer, Clip Extractor, Creator, Walkthrough).
- A **review-first loop**: nothing renders until a preflight review passes.
- **Audit mode is ffmpeg-free** and fully testable; **render** is opt-in.
- Dependency-light: stdlib + `pyyaml` + `jsonschema`. MCP/render deps are optional extras.

**Non-goals (v0.1)**
- Replacing the Streamlit hub or the media pipeline.
- Real Agent/A2A/APIM runtimes (schema stubs only; see §11 roadmap).
- Multi-writer concurrency on the session store (single-writer assumed).

## 2. Architecture

```mermaid
flowchart TB
  subgraph SDK["ktv SDK"]
    IO["io.py<br/>load/dump + legacy sniff"]
    MODEL["model.py<br/>KtvDocument envelope"]
    VAL["validate.py<br/>jsonschema"]
    REV["review.py<br/>preflight reviewer"]
    LOOP["loop.py<br/>orchestrator"]
    SESS["session.py / iteration.py"]
    subgraph TOOLS["tools.py — capability registry"]
      A1["adapters/sanitizer"]
      A2["adapters/clip"]
      A3["adapters/creator (+technical)"]
      A4["adapters/walkthrough"]
    end
    MCP["mcp_server.py (optional)"]
    CLI["cli.py — ktv ..."]
  end
  subgraph LEGACY["Existing runtimes (unchanged)"]
    L1["meeting_editor.py"]
    L2["clip_extractor.py"]
    L3["video_creator.py"]
    L4["web_walkthrough.py"]
    MP["media_pipeline.py (ffprobe)"]
  end
  IO-->MODEL-->VAL
  LOOP-->REV & TOOLS & SESS
  TOOLS-->|render only|LEGACY
  A1-.->L1
  A2-.->L2
  A3-.->L3
  A4-.->L4
  LEGACY-->MP
  CLI-->LOOP & IO & VAL & TOOLS
  MCP-->TOOLS & LOOP
```

## 3. Package layout

| Module | Responsibility |
|---|---|
| `ktv/model.py` | `KtvDocument`, `Metadata`, `Status`, `ReviewPass`, `MediaSummary`, `Artifact`, `ExecutionPlan`; enums `Kind/Phase/Outcome/Mode/Validation` |
| `ktv/schema.py` | Locate/load `docs/schema/ktv.v1.schema.json` |
| `ktv/validate.py` | `validate`, `iter_errors`, `is_valid` |
| `ktv/io.py` | `load`/`dump`/`dumps`; legacy `sniff`/`infer_kind`/`to_document` |
| `ktv/tools.py` | `Capability`, `BaseAdapter`, `ToolRegistry`, `default_registry()` |
| `ktv/adapters/*` | One adapter per runtime; `plan()` (audit) + `render()` |
| `ktv/review.py` | `Reviewer` (preflight lint), `outcome_of()` |
| `ktv/iteration.py` | `Iteration` record |
| `ktv/session.py` | `Session` durable store (atomic JSON) |
| `ktv/loop.py` | `Loop` orchestrator, `LoopResult` |
| `ktv/mcp_server.py` | `build_dispatch()`, `serve()` (lazy `mcp`) |
| `ktv/cli.py` / `__main__.py` | `ktv` command-line |

## 4. The envelope & state model

Every object is `apiVersion: ktv/v1` + `kind` + `metadata` + `spec` + `status`.
The **four state axes are independent** (a key correctness fix from design review):

| Axis | Values | Meaning |
|---|---|---|
| `status.phase` | draft → reviewed → rendered → validated → published / failed | Lifecycle position |
| `status.outcome` | pending / passed / needs_changes / failed | Review/run result |
| `status.mode` | audit / render | What produced this status |
| `status.validation` | none / plan_validated / media_validated | Validation depth |

**Audit** reaches `reviewed` + `plan_validated` and never sets a `mediaSummary`.
**Render** can reach `validated` + `media_validated` and (with `publish=True`) `published`.

## 5. Capability model

Adapters declare a subset of `{validate, audit, render, review}`. The registry dispatches by
capability, not by a 1:1 kind→executor map — so non-renderable kinds and shared executors are
first-class. All four built-ins support `validate, audit, render`.

```python
from ktv.tools import default_registry, Capability
reg = default_registry()
reg.get("CreatorScript").supports(Capability.render)   # True
reg.audit(doc)                                          # ExecutionPlan (ffmpeg-free)
reg.render(doc)                                         # RenderResult (needs ffmpeg)
```

### Audit = concrete plan, never fake media
`plan()` returns an `ExecutionPlan { summary, steps[], warnings[], estimated_duration, outputs_planned[] }`
computed purely from `spec`. It imports **no** heavy module. `render()` lazily imports the legacy
runtime and returns a `RenderResult { artifacts[], media: MediaSummary }` normalized from
`media_pipeline.media_summary` (`video_streams→has_video`, etc.).

## 6. Review-first loop

`Loop.run(doc, *, mode="audit", author=None, max_iterations=5, publish=False, render_anyway=False, session=None)`

```mermaid
stateDiagram-v2
  [*] --> schema
  schema --> draft: valid
  schema --> failed: invalid
  draft --> review
  review --> review: needs_changes & author (≤max)
  review --> reviewed_block: needs_changes & no author
  review --> plan: passed
  plan --> audit_done: mode=audit
  plan --> render: mode=render
  render --> validated: media ok
  render --> failed: media bad
  validated --> published: publish=true
```

- **Blocks render on failed review** by default (review-first). With an `author` callback it
  iterates up to `max_iterations`; otherwise stops at `reviewed`/`needs_changes`.
- `render_anyway=True` is the only way to bypass a failing review.
- Each iteration can be recorded into a `Session` as an `Iteration`.

## 7. SDK API reference (essentials)

```python
import ktv

doc = ktv.load("script.yaml")              # enveloped or legacy → KtvDocument
ktv.validate(doc.to_dict())                # raises SchemaValidationError on failure
ktv.iter_errors(doc.to_dict())             # list[str]

plan = ktv.default_registry().audit(doc)   # ExecutionPlan
passes = ktv.Reviewer().review(doc)        # list[ReviewPass]

result = ktv.Loop().run(doc, mode="audit") # LoopResult
result.doc.status.phase                    # "reviewed"
result.accepted                            # outcome == passed

s = ktv.Session.open("sess-1", owner="karima")
s.add_project(doc); s.get_project(doc.id)
```

Key types: `KtvDocument`, `Metadata`, `Status`, `ReviewPass`, `MediaSummary`, `Artifact`,
`ExecutionPlan`, `LoopResult`, `Iteration`, `Session`, `ToolRegistry`, `Capability`, `Kind`.

## 8. CLI reference

| Command | Purpose |
|---|---|
| `ktv validate <path...>` | Schema-validate (enveloped or legacy) |
| `ktv audit <path>` | Print the ffmpeg-free execution plan |
| `ktv review <path>` | Run the preflight review |
| `ktv run <path> [--render] [--publish] [--session ID] [-o out]` | Run the loop (audit default) |
| `ktv convert <legacy> [--kind K] [-o out]` | Wrap legacy YAML into `ktv/v1` |
| `ktv tools` / `ktv kinds` | List tool descriptors / schema kinds |
| `ktv init <kind> [-o out]` | Scaffold a starter document |
| `ktv session show <id>` | Print a stored session |

## 9. Legacy adoption (non-breaking)

`io.load` prefers an explicit `apiVersion/kind` (always wins). Legacy files are classified by
scored sniffers (`keep_speakers`→SanitizeJob, `clips[]`→ClipExtractionJob, `url`+`steps`→WebWalkthrough,
`scenes[]`→CreatorScript, `series`+`parts`→LearningSeries). A near-tie **raises**
`KindInferenceError` rather than misclassify. `CreatorScript` and `TechnicalExplainer` share a
shape, so TechnicalExplainer must be declared explicitly.

## 10. MCP exposure (optional)

`ktv.mcp_server.build_dispatch()` returns `{tool_name: fn(args)→result}` that works with **no**
extra deps: `ktv_validate`, `ktv_audit`, `ktv_review`, `ktv_run`, `ktv_list_tools`.
`serve()` lazily imports `mcp` (extra `pip install ktv[mcp]`) and exposes the same tools over stdio.

## 11. Extending the framework

1. Subclass `BaseAdapter`, set `kind`, `capabilities`, implement `plan()` (+ `render()`).
2. Register it: `default_registry().register(MyAdapter())`.
3. Add the kind + spec `$def` to `ktv.v1.schema.json`.
4. (Optional) Add an orientation rubric in `review.py`.

## 12. Testing

`python test/test_ktv_framework.py` — 19 stdlib-unittest cases (schema, model round-trip, legacy
inference, audit plans, review, loop incl. author-iteration, session persistence, CLI). All
audit-mode; no ffmpeg/TTS required. Runs in <0.3s.

## 13. Roadmap

| Item | State | Next step |
|---|---|---|
| Sanitizer/Clip/Creator/Walkthrough adapters | ✅ Implemented + tested | Render-mode integration test with synthetic media |
| Session / Iteration / Loop | ✅ Implemented | Wire into Streamlit hub project state |
| MCP server | ✅ Dispatch + lazy serve | Publish tool JSON schemas; register in client |
| Agent | 🟡 Schema only | Add `Agent` runtime that calls tools via skills |
| A2A | 🟡 Schema only | Implement planner→author→reviewer handoff using `A2AContract` |
| APIM | 🟡 Schema only | Only if the hub is hosted beyond local Streamlit |
| LearningSeries / Template / Demo | 🟡 Model + loader | Dedicated adapters (series = batch of CreatorScripts) |
