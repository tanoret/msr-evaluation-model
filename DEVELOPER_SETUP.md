# Developer setup

## Install

```bash
git clone <this repo> && cd msr_em_platform
python -m venv .venv && source .venv/bin/activate    # Python 3.11 or 3.12
pip install -e ".[dev]"
pre-commit install
```

The editable install is required. There is deliberately **no `sys.path` manipulation** anywhere in
the repository — it used to be duplicated across all eight entry points, and
`tests/test_packaging.py` now fails if it comes back. If `import msr_em` fails, you skipped
`pip install -e`.

## The commands CI runs

```bash
pre-commit run --all-files                          # hooks: ruff, ruff-format, mypy, honesty gates
ruff check . && ruff format --check . && mypy       # lint and types
pytest -q --cov=src --cov-report=term-missing       # unit + integration
pytest -q tests/benchmarks -m benchmark             # V&V against MSRE/ARE + analytical solutions
pytest -q tests/test_known_defects.py               # strict-xfail defect ledger
python -m msr_em.cli status-check                   # every STATUS.md ✅ maps to a passing test
streamlit run app.py                                # walk Step 1 -> HAZOP; export a bundle
```

## The rules that are enforced mechanically

This repository previously accumulated fourteen documents announcing completed work whose root
causes were still open. The response is not more documentation — it is to make specific kinds of
overstatement *impossible to express*. Five mechanisms do that. Understand them before adding code.

### 1. `STATUS.md` is the only claim surface, and it is parsed

`STATUS.md` uses the `montecarlo_gpu` legend: ✅ / 🟡 / ⚪ / ❌. The rule is **every ✅ names a
CI-runnable test**. The `status-consistency` job runs `msr-em status-check`, which:

- parses every capability table,
- collects the pytest node ids cited by ✅ rows,
- runs them, and fails if any is missing, misnamed, skipped, or failing.

A ✅ row may not cite `tests/test_known_defects.py` (that would be a claim backed by a known
failure), and an ❌ row may cite *only* that file (the xfail is the evidence of absence). Both
directions are checked.

New capability ⇒ write the test first, then add the row naming it. There is no other order that works.

### 2. Known defects are strict xfails

`tests/test_known_defects.py` asserts **correct** behaviour and marks each test
`xfail(strict=True)` while the defect is open. Strictness is the mechanism: when you fix a defect,
the test turns XPASS, which pytest reports as a **failure**. You cannot fix a defect without
noticing, and you cannot fix one without also updating `STATUS.md`.

Every entry cites the source location of the defect. `tests/test_status_file.py` enforces that:
an xfail with no `reason`, a non-strict xfail, or a reason that names no source file fails CI.

### 3. `UncertainValue` requires a source for every σ  *(P1)*

`msr_em.properties.uncertainty.UncertainValue` validates that a non-`None` `sigma` is accompanied by
a non-empty `source`. This exists because `step3_engine.py` reported `keff_sigma_pcm = 1.1e5/√N` —
Monte Carlo statistics — for a deterministic table lookup. Under `UncertainValue` that is a
`ValidationError`, not a plausible-looking number.

### 4. Inline material constants are rejected  *(P1)*

`tests/test_no_orphan_properties.py` walks the AST of the physics modules looking for bare float
literals that smell like material properties. `msr_em/properties/` is the single source of truth;
before it existed, salt cp was hardcoded as 1.9, 1.8, and 1.65 kJ/kg-K in three modules that
disagreed with each other.

### 5. `transcription_confirmed` on benchmark records  *(P5)*

A `BenchmarkRecord` carries `transcription_confirmed: bool`. A benchmark cannot be reported as
validated on a number nobody checked against the source document.

## Layout

```
src/msr_em/           engine, synthesis, properties, numerics, hazop, geometry, store
src/msr_scope_v1/     the scope schema and its rule evaluator
pages/                Streamlit pages; import msr_em, contain no physics
tests/                pytest; tests/benchmarks/ holds V&V cases (marker: benchmark)
docs/user/            user-facing guides
docs/vv/              verification and validation matrix
docs/archive/         historical progress documents — NOT a description of current capability
```

## Typing policy

`mypy` runs strict on the modules where correctness is load-bearing —
`msr_em.properties`, `msr_em.hazop`, `msr_em.numerics`, `msr_em.conservation`, `msr_em.topology`,
`msr_em.scenarios`, `msr_em.backends`, `msr_em.store` — and lenient on the older visualisation and
synthesis modules. Do not relax the strict list. When you touch a lenient module substantially,
move it to the strict list rather than widening the exemption.

## Adding a physical correlation or property

1. Put the value in `msr_em/properties/data/*.yaml` with `source`, `T_range`, and `sigma`.
2. Register the citation in `msr_em/properties/citations.py` (DOI, ORNL-TM number, or MSTDB ID).
3. Add a test in `tests/test_properties_against_citations.py` reproducing the source table within σ.
4. If it replaces an inline constant, delete the constant — do not leave both.
5. Add the `STATUS.md` row naming your test.

Correlations additionally need an analytical limit check in `tests/benchmarks/` (Hagen-Poiseuille,
Blasius, Churchill-Chu, ANS-5.1, inhour, lumped capacitance, 1-D conduction).

## Things that are deliberately not true yet

Read the "Honest summary" at the bottom of `STATUS.md` before drawing any engineering conclusion
from output this platform produces. In short: neutron transport is never solved, `keff` is an
algebraic identity, and the thermal transient integrator is explicit Euler with its instability
concealed by rate limiters.
