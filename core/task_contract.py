"""Task Contract — deterministic required-artifact checklist for a user request.

The contract compiler turns a user request into an explicit, model-visible list
of artifacts that must exist before <ALL_TASKS_COMPLETED> can be accepted. It
reuses the existing ``RequestSpecCompiler`` for plain file requests and adds
structured-phase scenario extraction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class ArtifactRequirement:
    """A single artifact required by the task contract."""

    path: str
    artifact_type: Literal["file", "directory", "test_result", "command_result"] = "file"
    required: bool = True
    description: str = ""
    # Verification methods accepted as proof of existence
    accepted_verifications: tuple[str, ...] = ("write", "read", "terminal")

    def __post_init__(self) -> None:
        self.path = str(self.path or "").strip()
        self.description = str(self.description or "").strip()


@dataclass
class TaskContract:
    """Compiled contract for a user request."""

    source_request: str
    artifacts: list[ArtifactRequirement] = field(default_factory=list)
    forbidden_artifacts: list[ArtifactRequirement] = field(default_factory=list)
    required_verifications: list[str] = field(default_factory=list)
    completion_criteria: str = ""

    def is_empty(self) -> bool:
        """Return True if the contract does not require any artifacts."""
        return not self.artifacts and not self.forbidden_artifacts

    def required_paths(self) -> list[str]:
        """Return all required artifact paths."""
        return [a.path for a in self.artifacts if a.required and a.path]

    def to_prompt_section(self) -> str:
        """Return a concise, model-readable contract section for prompt injection."""
        if self.is_empty():
            return ""
        lines = [
            "📋 TASK ARTIFACT CONTRACT",
            "The following artifacts must exist and be verified before <ALL_TASKS_COMPLETED> can be accepted.",
        ]
        if self.completion_criteria:
            lines.append(f"Completion criteria: {self.completion_criteria}")
        for artifact in self.artifacts:
            if not artifact.required:
                continue
            badge = artifact.artifact_type.upper()
            verifications = "/".join(artifact.accepted_verifications)
            lines.append(f"  • [{badge}] {artifact.path} — {artifact.description} (verify via: {verifications})")
        if self.forbidden_artifacts:
            lines.append("Forbidden artifacts that must NOT be created:")
            for artifact in self.forbidden_artifacts:
                lines.append(f"  • {artifact.path} — {artifact.description}")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-friendly dict."""
        return {
            "source_request": self.source_request,
            "completion_criteria": self.completion_criteria,
            "required_verifications": list(self.required_verifications),
            "artifacts": [
                {
                    "path": a.path,
                    "artifact_type": a.artifact_type,
                    "required": a.required,
                    "description": a.description,
                    "accepted_verifications": list(a.accepted_verifications),
                }
                for a in self.artifacts
            ],
            "forbidden_artifacts": [
                {
                    "path": a.path,
                    "artifact_type": a.artifact_type,
                    "required": a.required,
                    "description": a.description,
                    "accepted_verifications": list(a.accepted_verifications),
                }
                for a in self.forbidden_artifacts
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskContract":
        """Deserialize from a dict."""
        artifacts = [
            ArtifactRequirement(
                path=str(a.get("path", "")),
                artifact_type=str(a.get("artifact_type", "file")),  # type: ignore[arg-type]
                required=bool(a.get("required", True)),
                description=str(a.get("description", "")),
                accepted_verifications=tuple(a.get("accepted_verifications", ("write", "read", "terminal")) or []),
            )
            for a in (data.get("artifacts") or [])
        ]
        forbidden = [
            ArtifactRequirement(
                path=str(a.get("path", "")),
                artifact_type=str(a.get("artifact_type", "file")),  # type: ignore[arg-type]
                required=bool(a.get("required", True)),
                description=str(a.get("description", "")),
                accepted_verifications=tuple(a.get("accepted_verifications", ("write", "read", "terminal")) or []),
            )
            for a in (data.get("forbidden_artifacts") or [])
        ]
        return cls(
            source_request=str(data.get("source_request", "")),
            artifacts=artifacts,
            forbidden_artifacts=forbidden,
            required_verifications=list(data.get("required_verifications") or []),
            completion_criteria=str(data.get("completion_criteria", "")),
        )


class TaskContractCompiler:
    """Compile a user request into a deterministic ``TaskContract``."""

    # Structured phase scenarios: explicit filenames like "project_gamma/comments.json"
    # Accept both "create file impact_report.json" and bare "create impact_report.json".
    _PHASE_EXPLICIT_FILE_RE = re.compile(
        r"(?:create|write|generate|produce|add)\s+(?:the\s+)?(?:file\s+)?"
        r"['\"]?([A-Za-z0-9_.\\/\-]+\.[A-Za-z0-9]{1,6})['\"]?",
        re.IGNORECASE,
    )
    # Direct quoted paths anywhere in the request
    _QUOTED_PATH_RE = re.compile(
        r"['\"]([A-Za-z0-9_.\\/\-]+\.(?:json|md|py|txt|html|htm|css|js|php|xml|csv|yml|yaml|sql|log))['\"]",
        re.IGNORECASE,
    )
    # Directories that must exist
    _DIRECTORY_RE = re.compile(
        r"(?:create|ensure|make)\s+(?:the\s+)?directory\s+['\"]?([A-Za-z0-9_.\\/\-]+)['\"]?",
        re.IGNORECASE,
    )

    def compile(self, request_text: str, intent_state: dict[str, Any] | None = None) -> TaskContract:
        """Compile a ``TaskContract`` from the user request.

        Args:
            request_text: The original user message.
            intent_state: Optional parsed intent metadata (primary_intent, etc.).

        Returns:
            A ``TaskContract``; empty for chat/analyze intents.
        """
        text = str(request_text or "").strip()
        if not text:
            return TaskContract(source_request=text)

        primary_intent = ""
        if intent_state:
            primary_intent = str(intent_state.get("primary_intent") or "").strip().lower()

        # Chat/analyze intents do not require artifacts.
        if primary_intent in ("chat", "analyze_explain"):
            return TaskContract(source_request=text)

        artifacts: list[ArtifactRequirement] = []
        seen_paths: set[str] = set()

        # 1. Plain file requests via RequestSpecCompiler.
        try:
            from core.request_spec_validator import RequestSpecCompiler

            spec = RequestSpecCompiler().compile(text)
            for path in spec.required_files or []:
                norm = self._normalize_path(path)
                if norm and norm not in seen_paths:
                    seen_paths.add(norm)
                    artifacts.append(
                        ArtifactRequirement(
                            path=norm,
                            artifact_type="file",
                            description="Required by user request",
                        )
                    )
        except Exception:
            # RequestSpecCompiler may be unavailable in some test environments.
            pass

        # 2. Explicit phase-scenario filenames.
        for match in self._PHASE_EXPLICIT_FILE_RE.finditer(text):
            path = self._normalize_path(match.group(1))
            if path and path not in seen_paths:
                seen_paths.add(path)
                artifacts.append(
                    ArtifactRequirement(
                        path=path,
                        artifact_type="file",
                        description="Explicitly named in structured scenario",
                    )
                )

        # 3. Quoted paths that look like concrete files.
        for match in self._QUOTED_PATH_RE.finditer(text):
            path = self._normalize_path(match.group(1))
            if path and path not in seen_paths:
                seen_paths.add(path)
                artifacts.append(
                    ArtifactRequirement(
                        path=path,
                        artifact_type="file",
                        description="Quoted file path",
                    )
                )

        # 4. Explicit directories.
        for match in self._DIRECTORY_RE.finditer(text):
            path = self._normalize_path(match.group(1))
            if path and path not in seen_paths:
                seen_paths.add(path)
                artifacts.append(
                    ArtifactRequirement(
                        path=path,
                        artifact_type="directory",
                        description="Required directory",
                    )
                )

        return TaskContract(
            source_request=text,
            artifacts=artifacts,
            completion_criteria="All required artifacts must exist and be verified before completion.",
        )

    @staticmethod
    def _normalize_path(path: str) -> str:
        """Normalize a path for stable comparison and display."""
        p = str(path or "").strip().replace("\\", "/")
        # Drop leading ./ or ././ noise.
        while p.startswith("./"):
            p = p[2:]
        return p


__all__ = [
    "ArtifactRequirement",
    "TaskContract",
    "TaskContractCompiler",
]
