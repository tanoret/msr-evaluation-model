"""The evidence format must itself refuse to overstate.

These tests pin the two properties that make :mod:`msr_em.vv` worth having: a reference value nobody
checked cannot produce a passing case, and the pass/fail decision is reconstructible from a stored
record without rerunning the test that wrote it.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from msr_em.vv.matrix import render_matrix, summarise, write_matrix
from msr_em.vv.records import (
    BenchmarkKind,
    BenchmarkRecord,
    BenchmarkStatus,
    TranscriptionError,
    duplicate_case_ids,
    load_records,
    write_record,
)


def _record(**overrides: object) -> BenchmarkRecord:
    payload: dict[str, object] = {
        "case_id": "hagen_poiseuille_limit",
        "title": "Friction factor reduces to 64/Re as Re -> 0",
        "kind": BenchmarkKind.VERIFICATION,
        "quantity": "darcy_friction_factor",
        "unit": "",
        "reference_value": 0.064,
        "tolerance": 1.0e-6,
        "source": "Hagen-Poiseuille exact solution",
        "source_locator": "laminar limit",
        "transcription_confirmed": True,
    }
    payload.update(overrides)
    return BenchmarkRecord.model_validate(payload)


class TestTranscriptionGate:
    """An unconfirmed reference value cannot yield a passing case, however well the numbers agree."""

    def test_perfect_agreement_on_an_unconfirmed_reference_does_not_pass(self) -> None:
        record = _record(transcription_confirmed=False).evaluate(0.064)
        assert record.margin == 0.0
        assert record.status is BenchmarkStatus.UNCONFIRMED_REFERENCE
        assert not record.passed

    def test_assert_passed_raises_transcription_error_for_an_unconfirmed_reference(self) -> None:
        record = _record(transcription_confirmed=False).evaluate(0.064)
        with pytest.raises(TranscriptionError, match="transcription_confirmed"):
            record.assert_passed()

    def test_a_passing_status_cannot_be_constructed_directly_without_confirmation(self) -> None:
        with pytest.raises((ValidationError, TranscriptionError)):
            _record(transcription_confirmed=False, status=BenchmarkStatus.VALIDATED, computed_value=0.064)

    def test_confirmed_reference_within_tolerance_passes(self) -> None:
        record = _record().evaluate(0.064 + 1.0e-9)
        assert record.status is BenchmarkStatus.VERIFIED
        assert record.passed
        record.assert_passed()

    def test_validation_kind_reports_validated_not_verified(self) -> None:
        record = _record(kind=BenchmarkKind.VALIDATION, case_id="msre_beta_eff").evaluate(0.064)
        assert record.status is BenchmarkStatus.VALIDATED


class TestToleranceArithmetic:
    def test_relative_tolerance_margin(self) -> None:
        record = _record(reference_value=100.0, tolerance=0.01, tolerance_kind="relative")
        assert record.evaluate(101.0).margin == pytest.approx(1.0)
        assert record.evaluate(100.5).margin == pytest.approx(0.5)
        assert record.evaluate(102.0).status is BenchmarkStatus.FAILED

    def test_absolute_tolerance_margin(self) -> None:
        record = _record(reference_value=100.0, tolerance=2.0, tolerance_kind="absolute")
        assert record.evaluate(102.0).margin == pytest.approx(1.0)
        assert record.evaluate(103.0).status is BenchmarkStatus.FAILED

    def test_sigma_tolerance_uses_the_reference_sigma(self) -> None:
        record = _record(reference_value=0.0666, tolerance=2.0, tolerance_kind="sigma", reference_sigma=0.001)
        assert record.evaluate(0.0686).margin == pytest.approx(1.0)
        assert record.evaluate(0.0700).status is BenchmarkStatus.FAILED

    def test_sigma_tolerance_without_a_sigma_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="reference_sigma"):
            _record(tolerance_kind="sigma")

    def test_relative_deviation_is_signed(self) -> None:
        record = _record(reference_value=100.0, tolerance=0.5).evaluate(95.0)
        assert record.relative_deviation == pytest.approx(-0.05)
        assert record.deviation == pytest.approx(-5.0)

    def test_non_finite_computed_value_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="finite"):
            _record().evaluate(float("nan"))

    def test_failure_message_names_the_source_and_both_values(self) -> None:
        record = _record(reference_value=100.0, tolerance=0.01).evaluate(150.0)
        with pytest.raises(AssertionError) as excinfo:
            record.assert_passed()
        message = str(excinfo.value)
        assert "150" in message
        assert "100" in message
        assert record.source in message


class TestRecordValidation:
    def test_case_id_must_be_snake_case(self) -> None:
        with pytest.raises(ValidationError, match="snake_case"):
            _record(case_id="not a case id")

    def test_source_is_mandatory(self) -> None:
        with pytest.raises(ValidationError):
            _record(source="")

    def test_tolerance_must_be_positive(self) -> None:
        with pytest.raises(ValidationError):
            _record(tolerance=0.0)

    def test_records_are_frozen(self) -> None:
        record = _record()
        with pytest.raises(ValidationError):
            record.case_id = "mutated"  # type: ignore[misc]

    def test_unknown_fields_are_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _record(looks_validated=True)


class TestPersistence:
    def test_round_trip_preserves_the_pass_fail_decision(self, tmp_path: object) -> None:
        from pathlib import Path

        directory = Path(str(tmp_path)) / "vv"
        original = _record().evaluate(0.064)
        write_record(original, directory)
        (loaded,) = load_records(directory)
        assert loaded == original
        assert loaded.passed
        assert loaded.margin == original.margin

    def test_written_json_is_canonical_and_stable(self, tmp_path: object) -> None:
        from pathlib import Path

        directory = Path(str(tmp_path)) / "vv"
        record = _record().evaluate(0.064)
        first = write_record(record, directory).read_text(encoding="utf-8")
        second = write_record(record, directory).read_text(encoding="utf-8")
        assert first == second
        assert first.endswith("\n")
        payload = json.loads(first)
        assert list(payload) == sorted(payload)

    def test_loading_a_missing_directory_yields_no_records(self, tmp_path: object) -> None:
        from pathlib import Path

        assert load_records(Path(str(tmp_path)) / "absent") == []

    def test_duplicate_case_ids_are_detectable(self) -> None:
        records = [_record(), _record(), _record(case_id="other")]
        assert duplicate_case_ids(records) == ["hagen_poiseuille_limit"]

    def test_records_survive_a_separate_process(self, tmp_path: object) -> None:
        from pathlib import Path

        directory = Path(str(tmp_path)) / "vv"
        write_record(_record().evaluate(0.064), directory)
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                f"from msr_em.vv import load_records;print(load_records(__import__('pathlib').Path({str(directory)!r}))[0].status.value)",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.strip() == "verified"


class TestMatrixRendering:
    def test_matrix_renders_with_no_records(self) -> None:
        rendered = render_matrix([])
        assert "No cases recorded" in rendered
        assert "GENERATED" in rendered

    def test_matrix_flags_unconfirmed_references_in_their_own_section(self) -> None:
        confirmed = _record().evaluate(0.064)
        unconfirmed = _record(case_id="unchecked", transcription_confirmed=False).evaluate(0.064)
        rendered = render_matrix([confirmed, unconfirmed])
        assert "Unconfirmed reference values" in rendered
        assert "`unchecked`" in rendered
        # The confirmed case must not appear in the unconfirmed section.
        tail = rendered.split("Unconfirmed reference values", 1)[1]
        assert "`hagen_poiseuille_limit`" not in tail

    def test_matrix_lists_failing_cases_explicitly(self) -> None:
        rendered = render_matrix([_record(reference_value=100.0, tolerance=0.01).evaluate(150.0)])
        assert "Failing cases" in rendered

    def test_summary_counts_by_kind_and_confirmation(self) -> None:
        records = [
            _record().evaluate(0.064),
            _record(case_id="msre", kind=BenchmarkKind.VALIDATION, transcription_confirmed=False).evaluate(0.064),
        ]
        summary = summarise(records)
        assert summary["total"] == 2
        assert summary["verification"] == 1
        assert summary["validation"] == 1
        assert summary["transcription_confirmed"] == 1

    def test_write_matrix_creates_parent_directories(self, tmp_path: object) -> None:
        from pathlib import Path

        target = Path(str(tmp_path)) / "nested" / "matrix.md"
        write_matrix(target, [_record().evaluate(0.064)])
        assert target.is_file()
        assert "hagen_poiseuille_limit" in target.read_text(encoding="utf-8")
