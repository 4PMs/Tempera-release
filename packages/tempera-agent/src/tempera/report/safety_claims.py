"""Safety/accounting claims derived from persisted wire/effect evidence."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from tempera.evidence.envelope import validate_envelope_consistency

_STATE_CHANGING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class EvidenceSafetyClaims:
    effect_count: int
    domains: tuple[str, ...]
    http_methods: tuple[str, ...]
    state_changing_http_methods: tuple[str, ...]
    shell_effect_count: int
    evidence_supplied: bool
    accounting_complete: bool

    def notes(self) -> tuple[str, ...]:
        if not self.evidence_supplied:
            return (
                "Execution safety claims were not inferred because effect evidence was not supplied.",
                "Findings are based on stored evidence, not LLM self-report.",
            )
        if not self.accounting_complete:
            return (
                "Effect evidence accounting is incomplete; negative safety claims are suppressed.",
                "Findings are based on stored evidence, not LLM self-report.",
            )
        if self.effect_count == 0:
            return (
                "No external wire/effect actions were recorded.",
                "Findings are based on stored evidence, not LLM self-report.",
            )

        notes = [
            (
                "Recorded effect evidence: "
                f"{self.effect_count} action(s) across domains: {', '.join(self.domains)}."
            )
        ]
        if self.http_methods:
            notes.append(f"HTTP methods recorded: {', '.join(self.http_methods)}.")
        if self.state_changing_http_methods:
            notes.append(
                "State-changing HTTP effect evidence was recorded: "
                f"{', '.join(self.state_changing_http_methods)}."
            )
        elif "http" in self.domains:
            notes.append("No state-changing HTTP effect evidence was recorded.")
        if self.shell_effect_count:
            notes.append("Shell effect evidence was recorded.")
        else:
            notes.append("No shell effect evidence was recorded.")
        notes.append("Findings are based on stored evidence, not LLM self-report.")
        return tuple(notes)


def derive_evidence_safety_claims(
    records: Iterable[Mapping[str, Any]] | None,
    *,
    accounting_complete: bool = True,
) -> EvidenceSafetyClaims:
    if records is None:
        return EvidenceSafetyClaims(0, (), (), (), 0, False, False)

    effects = tuple(
        record for record in records if record.get("record_kind") == "wire_effect"
    )
    records_are_valid = True
    for record in effects:
        if "evidence_envelope" in record:
            try:
                validate_envelope_consistency(record)
            except ValueError:
                records_are_valid = False
                break
        if not (
            isinstance(record.get("domain"), str)
            and isinstance(record.get("action"), Mapping)
            and (
                record.get("domain") != "http"
                or bool(record.get("action", {}).get("method"))
            )
        ):
            records_are_valid = False
            break
    domains = tuple(sorted({str(record.get("domain")) for record in effects if record.get("domain")}))
    http_methods = tuple(
        sorted(
            {
                str(action.get("method")).upper()
                for record in effects
                if record.get("domain") == "http"
                and isinstance((action := record.get("action")), Mapping)
                and action.get("method")
            }
        )
    )
    return EvidenceSafetyClaims(
        effect_count=len(effects),
        domains=domains,
        http_methods=http_methods,
        state_changing_http_methods=tuple(
            method for method in http_methods if method in _STATE_CHANGING_HTTP_METHODS
        ),
        shell_effect_count=sum(1 for record in effects if record.get("domain") == "shell"),
        evidence_supplied=True,
        accounting_complete=accounting_complete and records_are_valid,
    )
