"""Verification and validation evidence.

This package holds the machine-readable record of *what has actually been checked against what*.
It exists because a benchmark reported in prose is indistinguishable from a benchmark that was never
run, and because a number transcribed from a source document by nobody in particular is not evidence.

Two rules are enforced by construction:

1. :class:`BenchmarkRecord` requires a ``source`` and a ``transcription_confirmed`` flag. A record
   with ``transcription_confirmed=False`` is *not* permitted to report ``status="validated"`` — see
   :meth:`BenchmarkRecord.evaluate`. So a benchmark cannot be claimed as validated on a reference
   value that nobody checked against the source document.
2. The reference value, the computed value, and the tolerance are all stored, so the pass/fail
   decision is reproducible from the record alone rather than depending on the test that wrote it.

The records are written to ``docs/vv/data/`` as JSON by the benchmark suite under
``tests/benchmarks/`` and rendered into ``docs/vv/matrix.md`` by :mod:`msr_em.vv.matrix`.
"""

from __future__ import annotations

from msr_em.vv.matrix import render_matrix, summarise
from msr_em.vv.records import (
    DEFAULT_RECORD_DIR,
    BenchmarkKind,
    BenchmarkRecord,
    BenchmarkStatus,
    TranscriptionError,
    load_records,
    write_record,
)

__all__ = [
    "DEFAULT_RECORD_DIR",
    "BenchmarkKind",
    "BenchmarkRecord",
    "BenchmarkStatus",
    "TranscriptionError",
    "load_records",
    "render_matrix",
    "summarise",
    "write_record",
]
