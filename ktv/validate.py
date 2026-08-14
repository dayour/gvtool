"""JSON Schema validation for KtvDocuments."""

from __future__ import annotations

from typing import Iterable

from jsonschema import Draft202012Validator

from .errors import SchemaValidationError
from .schema import load_schema


def _validator() -> Draft202012Validator:
    return Draft202012Validator(load_schema())


def iter_errors(doc: dict) -> list[str]:
    """Return a list of human-readable validation error messages (empty = valid)."""
    errors = sorted(_validator().iter_errors(doc), key=lambda e: list(e.path))
    out = []
    for e in errors:
        loc = "/".join(str(p) for p in e.path) or "<root>"
        out.append(f"{loc}: {e.message}")
    return out


def is_valid(doc: dict) -> bool:
    return not iter_errors(doc)


def validate(doc: dict) -> dict:
    """Validate a document dict; raise SchemaValidationError on failure."""
    errors = iter_errors(doc)
    if errors:
        raise SchemaValidationError(errors)
    return doc


def validate_all(docs: Iterable[dict]) -> dict[int, list[str]]:
    """Validate many docs; return {index: [errors]} for any that fail."""
    failures = {}
    for i, d in enumerate(docs):
        errs = iter_errors(d)
        if errs:
            failures[i] = errs
    return failures
