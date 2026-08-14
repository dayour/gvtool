"""Durable session store.

A Session is a workspace tying an owner to projects (KtvDocuments), their
iterations, and the active loop. Persistence is flat JSON under a root directory
(default ``.ktv/sessions``). v1 assumes a single writer; writes are atomic
(temp file + os.replace) to avoid partial files.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from .io import load as load_doc
from .model import KtvDocument, Metadata
from .iteration import Iteration

DEFAULT_ROOT = Path(".ktv") / "sessions"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class Session:
    id: str
    owner: str = ""
    state: str = "open"  # open | in_review | blocked | closed
    activeLoop: str = ""
    projects: list[str] = field(default_factory=list)
    iterations: list[Iteration] = field(default_factory=list)
    createdAt: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
    root: Path = field(default=DEFAULT_ROOT, repr=False)

    # -- persistence ----------------------------------------------------------
    @property
    def dir(self) -> Path:
        return Path(self.root) / self.id

    @property
    def file(self) -> Path:
        return self.dir / "session.json"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner": self.owner,
            "state": self.state,
            "activeLoop": self.activeLoop,
            "projects": list(self.projects),
            "iterations": [it.to_dict() for it in self.iterations],
            "createdAt": self.createdAt,
        }

    def save(self) -> "Session":
        _atomic_write(self.file, json.dumps(self.to_dict(), indent=2))
        return self

    @classmethod
    def open(cls, session_id: str, owner: str = "", root: Path = DEFAULT_ROOT) -> "Session":
        f = Path(root) / session_id / "session.json"
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
            s = cls(
                id=d["id"],
                owner=d.get("owner", ""),
                state=d.get("state", "open"),
                activeLoop=d.get("activeLoop", ""),
                projects=d.get("projects", []),
                iterations=[Iteration.from_dict(i) for i in d.get("iterations", [])],
                createdAt=d.get("createdAt", ""),
                root=Path(root),
            )
            return s
        return cls(id=session_id, owner=owner, root=Path(root)).save()

    # -- project management ---------------------------------------------------
    def add_project(self, doc: KtvDocument) -> KtvDocument:
        """Store a project document inside the session and register its id."""
        if not doc.metadata.sessionRef:
            doc.metadata.sessionRef = self.id
        proj_path = self.dir / "projects" / f"{doc.metadata.id}.json"
        _atomic_write(proj_path, json.dumps(doc.to_dict(), indent=2))
        if doc.metadata.id not in self.projects:
            self.projects.append(doc.metadata.id)
        self.save()
        return doc

    def get_project(self, doc_id: str) -> KtvDocument:
        proj_path = self.dir / "projects" / f"{doc_id}.json"
        return load_doc(proj_path)

    def record_iteration(self, it: Iteration) -> Iteration:
        self.iterations.append(it)
        self.save()
        return it

    def close(self) -> "Session":
        self.state = "closed"
        return self.save()
