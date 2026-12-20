"""Completion Verifier — deterministic gate for <ALL_TASKS_COMPLETED>.

The verifier answers one question: "Is the task contract satisfied?" If not,
it returns a recovery prompt that the orchestration layer can inject as the
next user turn, forcing the model to continue instead of failing the run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.artifact_ledger import ArtifactLedger
from core.task_contract import TaskContract


@dataclass
class CompletionVerificationResult:
    """Outcome of a completion verification attempt."""

    accepted: bool
    reasons: list[str]
    recovery_prompt: str = ""
    metadata: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "reasons": list(self.reasons),
            "recovery_prompt": self.recovery_prompt,
            "metadata": self.metadata or {},
        }


class CompletionVerifier:
    """Verify whether an AI completion claim satisfies the active contract."""

    def verify(
        self,
        contract: TaskContract | None,
        ledger: ArtifactLedger | None,
        ai_response: str = "",
    ) -> CompletionVerificationResult:
        """Return a deterministic completion verdict.

        Args:
            contract: Active task contract (None/empty means no artifact gate).
            ledger: Artifact ledger with current artifact states.
            ai_response: The raw AI response that claimed completion.

        Returns:
            ``CompletionVerificationResult`` with acceptance flag and recovery
            prompt if blocked.
        """
        if not contract or contract.is_empty():
            return CompletionVerificationResult(
                accepted=True,
                reasons=[],
                recovery_prompt="",
                metadata={"contract_empty": True},
            )

        if ledger is None:
            return CompletionVerificationResult(
                accepted=False,
                reasons=["Artifact ledger not available."],
                recovery_prompt="Continue working; the artifact ledger is not initialized.",
                metadata={"ledger_missing": True},
            )

        satisfied, reasons = ledger.is_contract_satisfied()
        if satisfied:
            return CompletionVerificationResult(
                accepted=True,
                reasons=[],
                recovery_prompt="",
                metadata={"contract_satisfied": True},
            )

        recovery_prompt = self._build_recovery_prompt(contract, ledger, reasons)
        return CompletionVerificationResult(
            accepted=False,
            reasons=list(reasons),
            recovery_prompt=recovery_prompt,
            metadata={
                "contract_satisfied": False,
                "missing_count": len(ledger.missing_required()),
                "unverified_count": len(ledger.unverified_required()),
                "failed_count": len(ledger.failed_required()),
            },
        )

    def _build_recovery_prompt(
        self,
        contract: TaskContract,
        ledger: ArtifactLedger,
        reasons: list[str],
    ) -> str:
        """Build a model-visible recovery prompt when completion is blocked."""
        missing = ledger.missing_required()
        unverified = ledger.unverified_required()
        failed = ledger.failed_required()

        lines: list[str] = [
            "ALL_TASKS_COMPLETED was emitted, but the task contract is not yet satisfied.",
            "",
        ]

        if missing:
            lines.append("Missing required artifacts — create these before finishing:")
            for req in missing:
                lines.append(f"  - {req.path} ({req.artifact_type})")
            lines.append("")

        if unverified:
            lines.append("Written but not verified — read or verify these before finishing:")
            for req in unverified:
                lines.append(f"  - {req.path}")
            lines.append("")

        if failed:
            lines.append("Failed artifacts — fix and retry:")
            for req in failed:
                lines.append(f"  - {req.path}")
            lines.append("")

        lines.extend(
            [
                "Continue by addressing the items above. Do not emit <ALL_TASKS_COMPLETED> "
                "again until all required artifacts exist and are verified.",
            ]
        )

        return "\n".join(lines)


__all__ = [
    "CompletionVerifier",
    "CompletionVerificationResult",
]
