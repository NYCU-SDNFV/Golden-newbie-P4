"""Typed JSON result contracts for Lab 4 checks."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CheckOutcome:
    case: str
    passed: bool
    measurements: dict[str, object]
    errors: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "case": self.case,
            "passed": self.passed,
            "measurements": self.measurements,
            "errors": self.errors,
        }
