"""KTV command-line interface (stdlib argparse, zero extra deps).

    ktv validate <path...>          schema-validate documents (enveloped or legacy)
    ktv audit <path>                print the ffmpeg-free execution plan
    ktv review <path>               run the deterministic preflight review
    ktv run <path> [--render]       run the review-first loop (audit by default)
    ktv convert <legacy> [-o out]   wrap a legacy YAML into a ktv/v1 document
    ktv tools                       list registered tool descriptors
    ktv kinds                       list valid kinds from the schema
    ktv init <kind> [-o out]        scaffold a starter document
    ktv session show <id>           print a stored session
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .errors import KtvError
from .io import dump, dumps, load
from .loop import Loop
from .model import KtvDocument, Metadata
from .review import Reviewer
from .schema import schema_kinds
from .session import Session
from .tools import default_registry
from .validate import iter_errors


def _print_plan(plan) -> None:
    print(f"  {plan.summary}")
    for s in plan.steps:
        print(f"    - {s}")
    if plan.estimated_duration:
        print(f"  estimated duration: ~{plan.estimated_duration:.0f}s")
    if plan.outputs_planned:
        print(f"  outputs: {', '.join(plan.outputs_planned)}")
    if plan.warnings:
        print("  warnings:")
        for w in plan.warnings:
            print(f"    ! {w}")


def _scaffold(kind: str) -> KtvDocument:
    specs = {
        "CreatorScript": {
            "title": "My Explainer",
            "resolution": "1920x1080",
            "voice": "en-US-AriaNeural",
            "scenes": [
                {"title": "Intro", "visual": "slide",
                 "narration": "Describe what this is and why the viewer should care."}
            ],
        },
        "SanitizeJob": {
            "source": {"video": "recording.mp4", "vtt": "transcript.vtt"},
            "keep_speakers": ["Presenter One"],
            "output": "output.mp4",
        },
        "ClipExtractionJob": {
            "source": {"video": "recording.mp4"},
            "clips": [{"title": "Key moment", "start": 0, "end": 30}],
        },
        "WebWalkthrough": {
            "url": "http://localhost:8601",
            "max_screen_seconds": 4.0,
            "steps": [{"label": "Open the portal", "action": "goto",
                       "narration": "Introduce the product and the tour."}],
        },
    }
    if kind not in specs:
        raise KtvError(f"No scaffold for kind '{kind}'. Try one of: {', '.join(specs)}")
    return KtvDocument(kind=kind, metadata=Metadata(id=f"new-{kind.lower()}", title=kind),
                       spec=specs[kind])


def cmd_validate(args) -> int:
    rc = 0
    for path in args.paths:
        try:
            doc = load(path)
            errors = iter_errors(doc.to_dict())
        except KtvError as e:
            print(f"FAIL  {path}: {e}")
            rc = 1
            continue
        if errors:
            rc = 1
            print(f"FAIL  {path} [{doc.kind}]")
            for e in errors:
                print(f"      - {e}")
        else:
            print(f"OK    {path} [{doc.kind}]")
    return rc


def cmd_audit(args) -> int:
    doc = load(args.path)
    plan = default_registry().audit(doc)
    print(f"AUDIT [{doc.kind}] {doc.metadata.id}")
    _print_plan(plan)
    return 0 if plan.ok else 1


def cmd_review(args) -> int:
    doc = load(args.path)
    passes = Reviewer().review(doc)
    print(f"REVIEW [{doc.kind}] {doc.metadata.id}")
    rc = 0
    for p in passes:
        flag = "PASS" if p.ok else "NEEDS"
        if not p.ok:
            rc = 1
        print(f"  [{flag}] {p.pass_name}: {p.result}")
    return rc


def cmd_run(args) -> int:
    doc = load(args.path)
    session = Session.open(args.session) if args.session else None
    mode = "render" if args.render else "audit"
    result = Loop().run(doc, mode=mode, publish=args.publish, session=session)
    st = result.doc.status
    print(f"RUN [{doc.kind}] {doc.metadata.id}")
    print(f"  phase={st.phase} outcome={st.outcome} mode={st.mode} validation={st.validation}")
    for p in st.reviews:
        print(f"  [{'PASS' if p.ok else 'NEEDS'}] {p.pass_name}")
    if result.plan:
        _print_plan(result.plan)
    if st.errors:
        for e in st.errors:
            print(f"  ! {e}")
    if args.out:
        dump(result.doc, args.out)
        print(f"  wrote {args.out}")
    return 0 if st.outcome in ("passed", "") and st.phase != "failed" else 1


def cmd_convert(args) -> int:
    doc = load(args.path, hint=args.kind)
    out = args.out or (args.path.rsplit(".", 1)[0] + ".ktv.yaml")
    dump(doc, out)
    print(f"converted {args.path} -> {out} [{doc.kind}]")
    return 0


def cmd_tools(_args) -> int:
    for d in default_registry().descriptors():
        caps = ",".join(d.get("capabilities", []))
        print(f"  {d['name']:<28} kind={d['acceptsKind'][0]:<20} caps={caps}")
    return 0


def cmd_kinds(_args) -> int:
    for k in schema_kinds():
        print(f"  {k}")
    return 0


def cmd_init(args) -> int:
    doc = _scaffold(args.kind)
    if args.out:
        dump(doc, args.out)
        print(f"wrote {args.out} [{doc.kind}]")
    else:
        print(dumps(doc))
    return 0


def cmd_session(args) -> int:
    if args.action == "show":
        s = Session.open(args.id)
        print(json.dumps(s.to_dict(), indent=2))
        return 0
    print("unknown session action")
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ktv", description="KTV unified video framework")
    p.add_argument("--version", action="version", version=f"ktv {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="schema-validate documents")
    v.add_argument("paths", nargs="+")
    v.set_defaults(func=cmd_validate)

    a = sub.add_parser("audit", help="print execution plan")
    a.add_argument("path")
    a.set_defaults(func=cmd_audit)

    r = sub.add_parser("review", help="run preflight review")
    r.add_argument("path")
    r.set_defaults(func=cmd_review)

    run = sub.add_parser("run", help="run the review-first loop")
    run.add_argument("path")
    run.add_argument("--render", action="store_true", help="render media (needs ffmpeg)")
    run.add_argument("--publish", action="store_true")
    run.add_argument("--session", help="session id to persist into")
    run.add_argument("-o", "--out", help="write resulting document")
    run.set_defaults(func=cmd_run)

    c = sub.add_parser("convert", help="wrap legacy YAML into ktv/v1")
    c.add_argument("path")
    c.add_argument("--kind", help="force a kind instead of inferring")
    c.add_argument("-o", "--out")
    c.set_defaults(func=cmd_convert)

    t = sub.add_parser("tools", help="list tool descriptors")
    t.set_defaults(func=cmd_tools)

    k = sub.add_parser("kinds", help="list schema kinds")
    k.set_defaults(func=cmd_kinds)

    i = sub.add_parser("init", help="scaffold a starter document")
    i.add_argument("kind")
    i.add_argument("-o", "--out")
    i.set_defaults(func=cmd_init)

    s = sub.add_parser("session", help="inspect sessions")
    s.add_argument("action", choices=["show"])
    s.add_argument("id")
    s.set_defaults(func=cmd_session)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KtvError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
