"""Structural interface shared by live and offline model sources."""

from contextlib import AbstractAsyncContextManager
from typing import Protocol

from agents import Model


class ModelSource(Protocol):
    def open_model(self) -> AbstractAsyncContextManager[Model]: ...

    def describe(self) -> dict[str, str]:
        """Return non-secret configuration suitable for local archives."""
        ...
