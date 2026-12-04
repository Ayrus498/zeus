# Orchestrator benchmark 2026-12-03

**Pass rate per model across all specs:** qwen3-coder:30b 100% (1/1)

Commit `946270b` · N = 1 runs per (spec, model) · caps 40 min and 150 agent steps per run · a cap hit is a failure, not a retry.

A run is a **pass** only when the pipeline was released AND the hidden tests pass in a clean environment AND the required files exist (and protected files are untouched). What the agent says about itself is never scored.

| Spec | Model | N | Pass rate | Median time | Median repair rounds | Other outcomes | False "tests pass" claims |
|---|---|---|---|---|---|---|---|
| intervals-lib | qwen3-coder:30b | 1 | 1/1 (100%) | 32.0 min | 2 | - | 0 |

## Tolerance (AC2)

Two runs of the suite on the same commit agree when, per (spec, model), the pass rate differs by at most one run of N (33 percentage points at N=3), per model across all specs by at most 15 points, and the median time by at most 50%. This was chosen after the first full run (see `tolerance.json`).

## Isolation (AC3)

**These files in the owner's places changed during the suite (check whether the installed app was running):**
- changed /home/veldora/.local/share/zeus/zeus.db
- changed /home/veldora/.zeus/settings.json
- removed /home/veldora/.zeus/memories/MEMORY.md
- removed /home/veldora/.zeus/memories/USER.md
