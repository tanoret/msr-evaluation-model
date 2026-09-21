"""The :class:`BenchmarkRecord` — one row of verification or validation evidence.

A record answers five questions that a passing test on its own does not:

* what was compared (``quantity``, ``case_id``),
* against what (``source``, ``source_locator``, ``reference_value``),
* how closely it had to agree (``tolerance``, ``tolerance_kind``),
* what we actually got (``computed_value``),
* and whether a human read the reference value out of the source document
  (``transcription_confirmed``).

The last one is the reason this module exists. Without it, a "validated against MSRE" claim is
indistinguishable from a number someone half-remembered, and the repository's documented failure mode
is exactly that kind of claim.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Iterator, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Records live under docs/ because they are evidence for a reader, not code for an interpreter.
DEFAULT_RECORD_DIR = Path("docs/vv/data")


class TranscriptionError(ValueError):
    """Raised when a record claims validation on a reference value nobody confirmed."""


class BenchmarkKind(StrEnum):
    """Whether a case checks the code against mathematics or against the world.

    ``VERIFICATION`` compares against an analytical or otherwise exact solution: the question is
    "did we solve the equations we intended to solve". ``VALIDATION`` compares against measurement
    from an operated plant or experiment: the question is "were they the right equations".
    """

    VERIFICATION = "verification"
    VALIDATION = "validation"


class BenchmarkStatus(StrEnum):
    """The outcome of a case.

    ``VALIDATED`` / ``VERIFIED`` are only reachable through :meth:`BenchmarkRecord.evaluate`, and
    only when ``transcription_confirmed`` is true.
    """

    VERIFIED = "verified"
    VALIDATED = "validated"
    FAILED = "failed"
    UNCONFIRMED_REFERENCE = "unconfirmed_reference"
    NOT_RUN = "not_run"


ToleranceKind = Literal["relative", "absolute", "sigma"]


class BenchmarkRecord(BaseModel):
    """One comparison of a computed quantity against a reference value.

    The record is the unit of evidence. ``tests/benchmarks/`` writes one per case; ``docs/vv``
    renders them; CI compares a fresh run against the stored ``tolerance`` so a regression is a test
    failure rather than a quietly worse number.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str = Field(min_length=1, description="Stable snake_case identifier, unique across the suite.")
    title: str = Field(min_length=1)
    kind: BenchmarkKind
    quantity: str = Field(min_length=1, description="What was compared, e.g. 'beta_eff_circulating'.")
    unit: str = Field(description="Unit of reference_value and computed_value; '' for dimensionless.")

    reference_value: float
    computed_value: float | None = None

    tolerance: float = Field(gt=0.0)
    tolerance_kind: ToleranceKind = "relative"
    reference_sigma: float | None = Field(default=None, gt=0.0)

    source: str = Field(min_length=1, description="Author/report and year, e.g. 'ORNL-TM-1647 (1967)'.")
    source_locator: str = Field(
        default="",
        description="Where in the source: table, figure, page, or equation number. Empty is permitted but discouraged.",
    )
    transcription_confirmed: bool = Field(
        default=False,
        description="True only if a human read reference_value out of the source document itself.",
    )

    status: BenchmarkStatus = BenchmarkStatus.NOT_RUN
    notes: str = ""
    test_node_id: str = Field(default="", description="The pytest node id that produces this record.")

    @field_validator("case_id")
    @classmethod
    def _case_id_is_snake_case(cls, value: str) -> str:
        if not all(character.isalnum() or character == "_" for character in value):
            msg = f"case_id must be snake_case alphanumerics, got {value!r}"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _sigma_tolerance_needs_sigma(self) -> BenchmarkRecord:
        if self.tolerance_kind == "sigma" and self.reference_sigma is None:
            msg = f"{self.case_id}: tolerance_kind='sigma' requires reference_sigma"
            raise ValueError(msg)
        if self.status in {BenchmarkStatus.VERIFIED, BenchmarkStatus.VALIDATED} and not self.transcription_confirmed:
            msg = (
                f"{self.case_id}: status={self.status.value!r} requires transcription_confirmed=True. "
                "A benchmark cannot be reported as passing on a reference value nobody checked against the source."
            )
            raise TranscriptionError(msg)
        return self

    # ------------------------------------------------------------------ #
    # evaluation
    # ------------------------------------------------------------------ #
    @property
    def deviation(self) -> float | None:
        """Signed ``computed - reference`` in the record's unit, or ``None`` if not run."""
        if self.computed_value is None:
            return None
        return self.computed_value - self.reference_value

    @property
    def relative_deviation(self) -> float | None:
        """Signed deviation as a fraction of the reference, or ``None`` if not run or reference is 0."""
        if self.computed_value is None or self.reference_value == 0.0:
            return None
        return (self.computed_value - self.reference_value) / abs(self.reference_value)

    @property
    def margin(self) -> float | None:
        """Deviation expressed in units of the tolerance. ``<= 1`` passes."""
        if self.computed_value is None:
            return None
        absolute = abs(self.computed_value - self.reference_value)
        if self.tolerance_kind == "absolute":
            return absolute / self.tolerance
        if self.tolerance_kind == "sigma":
            # Guarded by the model validator.
            assert self.reference_sigma is not None
            return absolute / (self.tolerance * self.reference_sigma)
        if self.reference_value == 0.0:
            return absolute / self.tolerance
        return (absolute / abs(self.reference_value)) / self.tolerance

    def evaluate(self, computed_value: float) -> BenchmarkRecord:
        """Return a new record carrying ``computed_value`` and the resulting status.

        A record whose reference value was never confirmed against the source cannot pass: it
        returns :attr:`BenchmarkStatus.UNCONFIRMED_REFERENCE` regardless of how well the numbers
        agree. That is the point — agreement with an unchecked number is not evidence.
        """
        if not math.isfinite(computed_value):
            msg = f"{self.case_id}: computed_value must be finite, got {computed_value!r}"
            raise ValueError(msg)

        candidate = self.model_copy(update={"computed_value": computed_value, "status": BenchmarkStatus.NOT_RUN})
        margin = candidate.margin
        assert margin is not None

        if not self.transcription_confirmed:
            status = BenchmarkStatus.UNCONFIRMED_REFERENCE
        elif margin <= 1.0:
            status = BenchmarkStatus.VERIFIED if self.kind is BenchmarkKind.VERIFICATION else BenchmarkStatus.VALIDATED
        else:
            status = BenchmarkStatus.FAILED
        return candidate.model_copy(update={"status": status})

    @property
    def passed(self) -> bool:
        """True only for a confirmed reference that was met within tolerance."""
        return self.status in {BenchmarkStatus.VERIFIED, BenchmarkStatus.VALIDATED}

    def assert_passed(self) -> None:
        """Raise :class:`AssertionError` with a fully self-describing message if the case did not pass."""
        if self.passed:
            return
        if self.status is BenchmarkStatus.UNCONFIRMED_REFERENCE:
            raise TranscriptionError(
                f"{self.case_id}: reference value {self.reference_value} {self.unit} from {self.source} "
                f"is not marked transcription_confirmed, so this case cannot be reported as passing."
            )
        raise AssertionError(
            f"{self.case_id} ({self.title}) FAILED: {self.quantity} computed {self.computed_value} {self.unit} "
            f"vs reference {self.reference_value} {self.unit} from {self.source} {self.source_locator}; "
            f"tolerance {self.tolerance} ({self.tolerance_kind}), margin {self.margin:.3f}x."
        )


# ---------------------------------------------------------------------- #
# persistence
# ---------------------------------------------------------------------- #
def write_record(record: BenchmarkRecord, directory: Path | None = None) -> Path:
    """Write ``record`` to ``directory/<case_id>.json`` and return the path.

    The payload is canonicalised (sorted keys, 2-space indent, trailing newline) so that a record
    that has not changed produces no diff.
    """
    target_dir = DEFAULT_RECORD_DIR if directory is None else directory
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{record.case_id}.json"
    payload = record.model_dump(mode="json")
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load_records(directory: Path | None = None) -> list[BenchmarkRecord]:
    """Load every ``*.json`` record in ``directory``, sorted by ``case_id``.

    Returns an empty list if the directory does not exist, so a caller can render a matrix before
    any benchmark has run without special-casing.
    """
    source_dir = DEFAULT_RECORD_DIR if directory is None else directory
    if not source_dir.is_dir():
        return []
    records: list[BenchmarkRecord] = []
    for path in sorted(source_dir.glob("*.json")):
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
        records.append(BenchmarkRecord.model_validate(payload))
    return sorted(records, key=lambda record: record.case_id)


def iter_records(records: Iterable[BenchmarkRecord], kind: BenchmarkKind | None = None) -> Iterator[BenchmarkRecord]:
    """Yield ``records``, optionally filtered to one :class:`BenchmarkKind`."""
    for record in records:
        if kind is None or record.kind is kind:
            yield record


def duplicate_case_ids(records: Sequence[BenchmarkRecord]) -> list[str]:
    """Return any ``case_id`` appearing more than once, sorted."""
    seen: dict[str, int] = {}
    for record in records:
        seen[record.case_id] = seen.get(record.case_id, 0) + 1
    return sorted(case_id for case_id, count in seen.items() if count > 1)
