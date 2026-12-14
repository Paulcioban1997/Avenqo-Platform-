"""Interchangeable editing engines (OpenCode, Aider, Codex CLI, V4 structured) behind one supervisor."""
from .adapters import AiderEngine, CodexEngine, CustomCliEngine, Engine, OpenCodeEngine
from .common import Availability, EngineResult, EngineTask
from .structured import StructuredEngine
from .supervisor import EngineHealth, EngineSupervisor, Outcome, build_supervisor
from .workspace import ValidationReport, validate_changes

__all__ = ["AiderEngine", "CodexEngine", "CustomCliEngine", "Engine", "OpenCodeEngine", "StructuredEngine", "Availability",
           "EngineResult", "EngineTask", "EngineHealth", "EngineSupervisor", "Outcome", "build_supervisor", "ValidationReport",
           "validate_changes"]
