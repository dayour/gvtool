"""Iteration records: a versioned attempt at a document within a session."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .model import KtvDocument, Metadata, ReviewPass


@dataclass
class Iteration:
    target: str            # metadata.id of the document being iterated
    version: int
    parentVersion: int = 0
    changeSummary: str = ""
    review: list[ReviewPass] = field(default_factory=list)
    accepted: bool = False
    createdAt: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "version": self.version,
            "parentVersion": self.parentVersion,
            "changeSummary": self.changeSummary,
            "review": [r.to_dict() for r in self.review],
            "accepted": self.accepted,
            "createdAt": self.createdAt,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Iteration":
        return cls(
            target=d["target"],
            version=d["version"],
            parentVersion=d.get("parentVersion", 0),
            changeSummary=d.get("changeSummary", ""),
            review=[ReviewPass.from_dict(r) for r in d.get("review", [])],
            accepted=d.get("accepted", False),
            createdAt=d.get("createdAt", ""),
        )

    def to_document(self) -> KtvDocument:
        """Represent this iteration as a control-plane KtvDocument."""
        return KtvDocument(
            kind="Iteration",
            metadata=Metadata(id=f"{self.target}-v{self.version}", title=f"Iteration v{self.version}"),
            spec={
                "target": self.target,
                "version": self.version,
                "parentVersion": self.parentVersion,
                "changeSummary": self.changeSummary,
                "review": [r.to_dict() for r in self.review],
                "accepted": self.accepted,
            },
        )
