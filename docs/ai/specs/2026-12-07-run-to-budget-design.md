# Run to budget: no stop on the first held-out pass

Date: 2026-12-07. Status: approved approach (option 1 below), design pending approval.

## Why

A run stops as soon as one candidate passes held-out confirmation. On 2026-12-04 the
energy_arbitrage run on tig-adi (`20261204-192044-energy_arbitrage`) stopped at iteration 16 of a
200-iteration budget on a pass whose worst track was +0.003% (SE 0.27%). The rest of the
budget went unused. The default should be to use the whole budget. Stopping on the first
pass becomes opt-in.

## Goals

- By default a run continues after a held-out pass until a budget dimension runs out (or the
  user stops it, or it fails).
- `--stop-on-win` restores today's behavior: the first held-out pass ends the run with status
  `won`.
- When a run ends, the package ships the best confirmed candidate if there is one, otherwise
  the training best (today's behavior for a run with no pass). "Best confirmed" is ranked on
  training (decided 2026-12-07): a new pass replaces the confirmed candidate only if its
  training delta clears the confirmed one's under `scoring.clears` (higher mean, worst track
  within `track_tolerance`, issue #32). Most recent would not do: `scoring.improves` makes any
  baseline-beating candidate the research best, so a later pass can be weaker. Ranking on
  held-out would add selection on the shared held-out set.
  Update 2026-12-09: the reason "a later pass can be weaker" no longer holds. Since PR #105
  (`docs/ai/specs/2026-12-08-best-holds-until-cleared-design.md`) the best is replaced only by
  a candidate that clears it, and only a new best is checked on held-out, so a later pass has
  a higher training mean than the confirmed candidate. The check stays, as that design says.
  It can still refuse a pass whose worst track fell further under the confirmed one's than
  `track_tolerance` over several bests, which needs a tolerance above 0.
- Final status: `won` if any candidate was confirmed, `exhausted` if none was. Exit codes keep
  their meaning (0 on `won`, 1 otherwise), so the tig-adi nightly runner needs no change.

## Non-goals

- Re-confirming the final candidate on fresh held-out nonces. Running longer means more
  confirmations against the same held-out set, which makes a chance pass more likely. That
  is a separate change.
- Changing the beat rule, the default budgets, or how research picks its parent.
- A config-file key for the flag. CLI only.

## Approaches

1. **Separate confirmed slot (chosen).** New `JobState.confirmed_best: Candidate | None` and a
   `runs/<job>/confirmed/` directory, updated on a pass that clears the confirmed candidate. `state.best` keeps its two
   roles as the research parent and the bar. The package ships `confirmed_best` when set.
2. **Pin `state.best` to the confirmed candidate.** Rejected: `best` is the parent and the bar,
   so pinning it stops research from building on later training gains, which is the point
   of running on.
3. **Rebuild the confirmed candidate at package time from `iterations/NNNN/`.** Rejected: a
   native-scored candidate's validated metered training results live on the `Candidate`, not
   in the iteration directory. Rebuilding them duplicates logic and breaks if the
   directory layout changes.

## Design

**Flag.** `talos run --stop-on-win` (default off). Stored in `job.json` (`JobSpec`) so
`--resume` keeps it. Old `job.json` files without the key load as `False`. A job created
before this change and already `won` is terminal, as today.

**Loop (`talos/loop.py::_confirm`).** On a held-out pass:
- append to `state.confirmed` and mark the hypothesis/node outcome `won` (unchanged);
- if `confirmed_best` is None, or `clears(cand.delta["mean_rel_delta"],
  cand.delta["worst_rel_delta"], Bar.of(confirmed_best.delta), rule)`, set
  `state.confirmed_best = cand` and write `runs/<job>/confirmed/`. Both deltas are metered:
  a native candidate reaches `_confirm` only after metered validation replaced its delta;
- with `--stop-on-win`: status `won`, stop reason "beat baseline on training and held-out
  nonces", event `won` (unchanged);
- without: status back to `researching`, event `confirmed` carrying the same `holdout` payload
  plus `shipped` (the confirmed candidate's iteration after this pass) and `replaced`
  (whether this pass became it). The log line reads
  `#N confirmed: held-out ... (worst track ...)`, with `; package keeps #M` appended when
  the pass did not replace #M.

**End of run (`run()`).** On `BudgetExhausted`: status `won` if `confirmed_best` is set, else
`exhausted`. In both cases the stop reason is the budget dimension. `cancelled`, `failed` and
`paused` keep their status. The package still ships `confirmed_best` if set.

**State.** `confirmed_best` serialized like `best` (`to_dict`/`from_dict`). Older state files
load with `None`. For an old `won` job, `best` is the confirmed candidate, so the fallback is
right.

**Package (`talos/package.py`).** The shipped candidate is `confirmed_best or best`. Every place
that reads `state.best` to describe the submission (scores, README confirmed/false-positive
wording, diff vs baseline, hyperparameters) uses the shipped candidate. If the training best
is a later, unconfirmed iteration, the README says so in one line and names it (its files are
in `runs/<job>/best/`).

**Resume / extend (`talos/cli.py`).** A `won` job whose stop reason is a budget dimension is
treated like `exhausted`. It continues with the matching `--budget-*` flag, and the same
"add budget with ..." hint is printed. A `won` job stopped by `--stop-on-win` (stop reason is the
win reason) is not resumable, as today. A continued `won` job goes back to `researching` with
`confirmed_best` kept.

**Submission hint (`_print_submission_hint`).** Decided by whether the shipped candidate is
confirmed, not by status alone, so a cancelled run with a confirmed candidate gets the
"code to submit" message.

**Report and inspect.** `holdout_points` and the held-out diamonds accept the `confirmed` event
kind as well as `won`. The node and summary views flag the confirmed candidate separately
from the current training best (`talos inspect --json` gains `confirmed_best`: iteration,
title, held-out delta). `talos status` shows the confirmed iteration during a run.

**Docs.** `docs/usage.md` (flag, statuses, "a won job cannot be continued" sentence),
`docs/json-output.md` (event kind `confirmed`, `confirmed_best` field),
`docs/architecture.md` flowchart (pass → keep researching unless `--stop-on-win`), README
sample output if it changes.

## Calls I made (check these)

- New event kind `confirmed` for a pass that does not stop the run, so `won` in the event
  stream still means the run ended. Consumers that only know `won` miss mid-run passes until
  updated.
- Hypothesis/node outcome stays `won` for every confirmed iteration. That label is
  per-iteration and already used by `package.py` and the report.
- A cancelled or failed run with a confirmed candidate keeps its status (exit 1) but ships
  the confirmed candidate.

## Left to the builder

- Exact wording of the log and README lines.
- Test layout, following the existing `tests/test_loop.py` fakes. Each new test states the
  mutation it catches, as elsewhere in the suite.
