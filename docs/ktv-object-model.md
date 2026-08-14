# KTV Unified Object Model & Schema Specification

**Status:** Draft v1 (`ktv/v1`)
**Scope:** Guidance Video Tools (KT Video / "KTV") — Meeting Sanitizer, Clip Extractor, Demo Video Creator, Technical Explainer Studio, Web Walkthrough, and the standalone Learning Series.
**Machine-readable schema:** [`docs/schema/ktv.v1.schema.json`](schema/ktv.v1.schema.json) (JSON Schema Draft 2020-12)
**Worked example:** [`docs/schema/example-creator.ktv.json`](schema/example-creator.ktv.json)

---

## 1. Why a unified model

Today every workflow ships its own bespoke YAML/JSON shape:

| Workflow | Source of truth | Shape |
|---|---|---|
| Meeting Sanitizer | `sanitizer/instructions.py::EditInstructions` + templates | `video`, `vtt`, `keep_speakers`, `segments`, `layout_overrides`, `settings` |
| Clip Extractor | `sanitizer/clip_extractor.py::ClipSpec` | `id`, `title`, `start`, `end`, `category`, `tags`, `manual` |
| Demo Video Creator | `creator/video_creator.py::VideoScript` + `Scene` | `title`, `resolution`, `voice`, `scenes[]` |
| Technical Explainer | same renderer as Creator | `scenes[]` (image-led) |
| Web Walkthrough | `creator/web_walkthrough.py` | `url`, `steps[]` (`goto`/`scroll`/`click`/`wait`) |
| Learning Series | `scripts/generate_evaluation_learning_series.py` | per-part Creator scripts + mermaid |
| Gallery | `test/demo_manifest.yaml` | `demos[]` entries |
| Review | `*.review.json` | `pass`, `status`, `viewer_question`, `result` |

These overlap heavily (render settings, voice, validation, review passes) but cannot be queried, validated, or orchestrated uniformly. The unified model puts **one envelope** around all of them.

## 2. The envelope

Every KTV object — input spec *or* control-plane resource — is a **`KtvDocument`**:

```yaml
apiVersion: ktv/v1
kind: <Kind>          # discriminator
metadata: { id, title, owner, tags, sessionRef, ... }
spec: { ... }         # author-controlled, shape depends on kind
status: { ... }       # tool-appended: phase, artifacts, reviews, mediaSummary
```

This is a Kubernetes-style `apiVersion/kind/metadata/spec/status` pattern. Benefits: one validator, one storage shape, uniform `status.phase` lifecycle, and a clean place to attach reviews, iterations, and orchestration.

### Lifecycle (`status.phase`)

```
draft ──▶ reviewed ──▶ rendered ──▶ validated ──▶ published
            │                                         ▲
            └────────────── iterate ──────────────────┘   (failed at any stage)
```

## 3. Entity-relationship overview

```mermaid
graph TD
  subgraph DataPlane["Data plane (exists today)"]
    SRC[MediaSource]
    SAN[SanitizeJob]
    CLIP[ClipExtractionJob]
    CRE[CreatorScript]
    TECH[TechnicalExplainer]
    WALK[WebWalkthrough]
    SER[LearningSeries]
    TPL[Template]
    ART[Artifact + MediaSummary]
    REV[ReviewPass]
    DEMO[Demo / Manifest entry]
  end
  subgraph ControlPlane["Control plane (proposed)"]
    TOOL[Tool]
    AG[Agent]
    SESS[Session]
    ITER[Iteration]
    LOOP[Loop]
    MCP[McpServer]
    A2A[A2AContract]
    APIM[ApiGateway]
  end

  TPL -.merges into.-> SAN
  SRC --> SAN
  SRC --> CLIP
  SAN --> ART
  CLIP --> ART
  CRE --> ART
  TECH --> ART
  WALK --> ART
  SER --> CRE
  ART --> REV
  ART --> DEMO

  TOOL -->|renders| ART
  AG -->|calls| TOOL
  AG -->|skills| LOOP
  SESS -->|owns| CRE & SAN & CLIP
  SESS -->|drives| LOOP
  LOOP --> ITER
  ITER --> REV
  MCP -->|exposes| TOOL
  A2A -->|handoff| AG
  APIM -->|fronts| TOOL
```

## 4. Gap analysis — what exists vs. what's missing

Direct answer to "is there an MCP, A2A, APIM, agent, tool, session, review, iterate, and loops yet?"

| Concept | Status | Evidence in repo | Gap |
|---|---|---|---|
| **MCP** | ❌ Missing | No server; `skills/*.md` are Copilot CLI/Claw prompts, not MCP tools | Add `McpServer` that exposes the four tools |
| **A2A** | ❌ Missing | No agent-to-agent contract | Add `A2AContract` (planner→author→reviewer→renderer) |
| **APIM** | ❌ Missing | App is local Streamlit + CLI only (`launch.cmd` → `streamlit run app.py`) | Add `ApiGateway` facade if hosted |
| **Agent** | 🟡 Partial (informal) | "Agent" exists only as *content* (`learning_series/evaluating_agents`) and as skill markdown for an external assistant | No agent runtime/registry; add `Agent` kind + roles |
| **Tool** | 🟡 Partial (implicit) | 4 real tools as CLI entries (`sanitize.py`, `clip_extractor.py`, `video_creator.py`, `web_walkthrough.py`) | Not a registry; add `Tool` descriptors |
| **Session** | ❌ Missing (ephemeral only) | Streamlit `st.session_state` is per-tab, not persisted | Add durable `Session` tying owner→projects→iterations |
| **Review** | ✅ Exists (informal) | `*.review.json`, `generation-report.json::script_reviews`, two-pass orientation/engagement | Formalize as `ReviewPass` (done in schema) |
| **Iterate** | 🟡 Partial (manual) | "tweak and re-run until satisfied" (`instructions.py` header, maker skill) | No versioned record; add `Iteration` |
| **Loops** | 🟡 Partial (as content + review loop) | "maker value loop", "production evidence loop" (mermaid); 2-pass review loop | No orchestration object; add `Loop` |

**Summary:** Only **Review** is a real, persisted artifact today. **Tool**, **Agent**, **Iterate**, and **Loops** exist informally (CLI entries, skill markdown, prose, review passes). **MCP**, **A2A**, **APIM**, and durable **Session** do not exist yet. The unified schema adds all of them as first-class `kind`s so they can be authored, validated, and orchestrated the same way as the data-plane specs.

## 5. Data-plane kinds (grounded in current code)

### 5.1 `SanitizeJob` → `EditInstructions`
`spec`: `template?`, `source{video,vtt}`, `keep_speakers[]`, `segments[{start,end}]`, `layout_overrides[{segment,masks[Rect]}]`, `render{crf,audio_enhance,...}`, `disturbance_detection{admin_patterns,reaction_patterns,standalone_admin_patterns}`, `output`.
Internal decision objects (not authored, produced by `MeetingEditor`): `Disturbance`, `MuteRange`, `Rect`, `Issue`, `LayoutProfile`.

### 5.2 `ClipExtractionJob` → `ClipSpec[]`
`spec`: `source`, `clips[{id,title,start,end,category,description,manual,tags}]`, `render{crf=20,audio_enhance}`, `output_dir`. Each clip is re-encoded then ffprobe-validated.

### 5.3 `CreatorScript` / `TechnicalExplainer` → `VideoScript` + `Scene[]`
`spec`: `title`, `resolution`, `fps`, `voice`, `voice_rate`, `voice_pitch`, `background_music`, `music_volume`, `music_mood`, `font`, `font_bold`, `scenes[]`. Scene: `visual(slide|image|video|blank)`, `title`, `subtitle`, `bullets[]`, `narration`, `image`, `video`, `duration`, `transition`, `background`, `text_color`, `accent_color`, `icon`, `animation`. (Technical Explainer uses the same renderer, image-led.)

### 5.4 `WebWalkthrough`
`spec`: `url`, `title`, `max_screen_seconds`, `steps[{label,action,narration,screenshot}]`. Actions: `goto | wait | pause | scroll:<fraction|y> | click:<text>`.

### 5.5 `LearningSeries`
`spec`: `series`, `rendered`, `parts[{source,script,video,mermaid}]` — each part is a `CreatorScript`.

### 5.6 `Template`
Reusable defaults merged into a job (`sanitizer/templates/*.yaml`): `description`, `settings{crf,audio_enhance,disturbance_detection}`.

### 5.7 `Demo`
Gallery entry (`test/demo_manifest.yaml`): `kind`, `tool`, `topic`, `status`, `production_status(final|test|draft)`, `featured`, `front_page`, `media`/`video`, `config` (pointer to the producing `KtvDocument`), `thumbnail`, `supporting_assets[]`.

### 5.8 Shared `status`
`phase`, `iteration`, `reviews[ReviewPass]`, `artifacts[{path,type,validated}]`, `mediaSummary{duration,has_video,has_audio,video_codec,audio_codec}` (from `media_pipeline.media_summary` / ffprobe), `errors[]`.

## 6. Control-plane kinds (proposed unification)

| Kind | Purpose | Key fields |
|---|---|---|
| `Tool` | Formalize each workflow | `name`, `entrypoint`, `acceptsKind[]`, `produces[]`, `deterministic`, `auditMode`, `mcpToolName` |
| `Agent` | Drive tools via skills | `role(planner\|author\|reviewer\|renderer\|publisher)`, `skills[]`, `tools[]`, `model`, `handoffTo[]` |
| `Session` | Durable workspace | `owner`, `projects[]`, `activeLoop`, `state` |
| `Iteration` | Versioned attempt | `target`, `version`, `parentVersion`, `changeSummary`, `review[]`, `accepted` |
| `Loop` | Orchestrate lifecycle | `type(production\|maker_value\|evidence)`, `stages[]`, `exitCriteria`, `maxIterations` |
| `McpServer` | Expose tools over MCP | `transport`, `exposes[]`, `resources[]` |
| `A2AContract` | Agent handoff | `from`, `to`, `payloadKind`, `expectation` |
| `ApiGateway` | APIM facade | `basePath`, `routes[{method,path,tool,auth}]`, `rateLimit` |

### Reference orchestration (how they compose)

```mermaid
sequenceDiagram
  participant U as Owner
  participant S as Session
  participant L as Loop (production)
  participant Au as Agent: author
  participant Rv as Agent: reviewer
  participant T as Tool: video_creator
  U->>S: open session, add CreatorScript
  S->>L: start loop (draft→review→iterate→render→validate→publish)
  L->>Au: draft scenes
  Au->>Rv: A2AContract(payloadKind=CreatorScript)
  Rv-->>L: status.reviews[] (pass/fail)
  alt failed
    L->>Au: Iteration v+1
  else passed
    L->>T: render (Tool, deterministic)
    T-->>L: artifact + mediaSummary (validated)
    L-->>U: phase=published
  end
```

## 7. Adoption path (non-breaking)

1. **Wrap, don't rewrite.** Add a thin loader that reads existing YAML and emits a `KtvDocument` (`kind` inferred from current parser used). Parsers keep working.
2. **Validate.** Wire `docs/schema/ktv.v1.schema.json` into `test/smoke_media_pipeline.py` so every example validates.
3. **Promote review.** Have each tool write `status.reviews` and `status.mediaSummary` into a sidecar `*.ktv.json` instead of (or alongside) `*.review.json`.
4. **Add control plane incrementally:** `Tool` registry first (pure description), then `McpServer` exposing those tools, then `Session`/`Loop`/`Iteration`, then `Agent`/`A2A`, and `ApiGateway` only if the hub is hosted beyond local Streamlit.

## 8. Files in this spec

- `docs/ktv-object-model.md` — this document.
- `docs/schema/ktv.v1.schema.json` — JSON Schema (validated, Draft 2020-12).
- `docs/schema/example-creator.ktv.json` — worked example (validates green).
