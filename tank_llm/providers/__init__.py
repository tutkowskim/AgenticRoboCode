"""Model sources; live providers accept only URL, API key, and model."""

from .base import ModelSource
from .compatible import ModelProvider

__all__ = ["ModelProvider", "ModelSource"]
