# Contributing

Start with [`DEVELOPER_SETUP.md`](DEVELOPER_SETUP.md) for installation and the five mechanisms that
enforce honesty mechanically. This file covers process.

## The one rule

**Do not claim capability that does not exist.**

Everything below is machinery in service of that rule. The repository's characteristic failure mode
has been documents announcing completed work whose root causes were still open — see
[`docs/archive/2026-cleanup/`](docs/archive/2026-cleanup/) for eleven examples. If you are about to
write a summary document describing what you finished, write a test and a `STATUS.md` row instead.

## Pull request checklist

- [ ] `pre-commit run --all-files` passes
- [ ] `pytest -q` passes, including `tests/test_known_defects.py`
- [ ] `python -m msr_em.cli status-check` passes
- [ ] Every new capability has a `STATUS.md` row naming the test that proves it
- [ ] Every new physical number cites a source in `msr_em/properties/citations.py` or a `BenchmarkRecord`
- [ ] If you fixed a defect: the strict xfail is removed **and** the `STATUS.md` row is updated
- [ ] `CHANGELOG.md` has an entry under `## Unreleased`

## If your change fixes a known defect

The strict xfail will turn XPASS, which pytest reports as a failure. That is the design. Do this:

1. Remove the `@pytest.mark.xfail` decorator from the test in `tests/test_known_defects.py`.
2. Move the test out of the ledger into the module's own test file — the ledger is for *open*
   defects, and `status-check` rejects a ✅ row that cites the ledger.
3. Change the `STATUS.md` row from ❌/🟡 to ✅ with the appropriate qualifier
   (`unit`, `integration`, or `benchmark`) and the new node id.
4. Note it in `CHANGELOG.md`.

## What earns which symbol

| You have | Symbol |
|---|---|
| A passing unit test | ✅ unit |
| A passing test that crosses module boundaries | ✅ integration |
| Agreement with a *published* value, within a stated tolerance, with `transcription_confirmed=True` | ✅ benchmark |
| Working code, a known gap you can state | 🟡 partial |
| Working code and nothing external confirming the numbers | ⚪ unvalidated |
| An intention | ❌ absent |

"It ran without crashing" is ⚪, not ✅. "The plot looks right" is ⚪. "It matches the ORNL-TM-1647
Table 4 value within 3 %" is ✅ benchmark — and only if you personally read Table 4.

## Physics changes

Correlations and material properties get extra scrutiny because incorrect ones are invisible:

- Name the correlation and its source in the docstring (author, year, and where it came from).
- State the validity range, and make out-of-range evaluation warn rather than silently extrapolate.
- Add the analytical limit check to `tests/benchmarks/` — for example, a friction correlation must
  reduce to Hagen-Poiseuille as Re → 0.
- Check dimensions. Two shipped defects (`UA = 0.030·P_MW`, and `Nu ∝ (Ra·Pr)^(1/3)` double-counting
  Pr) were dimensional errors that no amount of plotting would have revealed.

## Commit messages

Imperative subject under 72 characters, then a body explaining *why*. Name the phase when it
applies:

```
P2: replace Blasius with Haaland so roughness is consumed

HydraulicLoopSpec.roughness_mm was populated by the synthesiser and never read by
_friction_factor, so surface finish could not affect pressure drop. Haaland is an
explicit Colebrook approximation, accurate to ~1.5% over 4e3 < Re < 1e8.

Flips tests/test_known_defects.py::test_friction_factor_consumes_roughness.
```

## Reporting a defect you are not fixing

Add it to `tests/test_known_defects.py` as a strict xfail that asserts the correct behaviour, with a
`reason` that names the file and line. Then add or downgrade the `STATUS.md` row. A defect recorded
this way cannot be silently fixed or silently forgotten — which is more than a prose issue achieves.
