"""KTV framework exceptions."""

from __future__ import annotations


class KtvError(Exception):
    """Base class for all KTV framework errors."""


class SchemaValidationError(KtvError):
    """A KtvDocument failed JSON Schema validation."""

    def __init__(self, messages: list[str]):
        self.messages = messages
        super().__init__("; ".join(messages) if messages else "schema validation failed")


class KindInferenceError(KtvError):
    """Legacy document could not be unambiguously classified into a kind."""


class ToolNotFoundError(KtvError):
    """No registered tool/adapter can handle the requested kind."""


class CapabilityError(KtvError):
    """A tool was asked to perform a capability it does not support."""


class AdapterError(KtvError):
    """An adapter failed while bridging to or from a legacy tool."""
