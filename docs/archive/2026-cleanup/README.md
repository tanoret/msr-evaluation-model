# Archived progress documents (2026 cleanup)

These eleven files were written as completion announcements during earlier development rounds.
They are kept for history and are **not** a description of current capability.

Several of them describe work whose root cause was still open when they were written. The clearest
example is `DEBUG_BIM_CONNECTIONS.md`, which reports "skipped interfaces" in the 3D view as a
rendering problem. The actual cause was measured in 2026-09 and is structural:

```
minimal:        17 components, 10 interfaces →   7 orphans (41%)
standard:       55 components, 12 interfaces →  44 orphans (80%)
detailed:       92 components, 17 interfaces →  76 orphans (83%)
comprehensive: 249 components, 22 interfaces → 227 orphans (91%)
dangling: interface L-300 references component tag 'OG-301', which is never generated
```

Component count scales 4.5× with `detail_level`; interface count only 1.8×. The renderer was
skipping interfaces because most components genuinely have none, and `PlantDesignPackage` had no
referential-integrity validation to catch the dangling endpoint.

The same defect is the root cause behind the tag-prefix workarounds in `diagram_svg.py` and the
inflated pipe radii described in `PIPE_DEBUG_FIXES.md`.

## Where to look instead

| Question | Authoritative source |
|---|---|
| What works, and what test proves it? | [`STATUS.md`](../../../STATUS.md) |
| Which defects are still open? | [`tests/test_known_defects.py`](../../../tests/test_known_defects.py) |
| What has a published source behind it? | [`docs/vv/`](../../vv/) |
| How do I run it? | [`docs/user/QUICK_START.md`](../../user/QUICK_START.md) |
| How do I develop on it? | [`DEVELOPER_SETUP.md`](../../../DEVELOPER_SETUP.md) |

Claims in `STATUS.md` are machine-checked: `msr-em status-check` (run in CI) fails if any ✅ row
does not name a test node that exists and passes. No such check governed the documents in this
directory.
