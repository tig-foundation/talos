# The best holds until a candidate clears it

Date: 2026-12-08. Status: approach A chosen by the owner on 2026-12-08, who asked for the
implementation the same day.

## Why

The best is the code that later iterations edit, and its score is the bar they must clear
(`talos/loop.py::Loop._best_bar`). `talos/scoring.py::improves` replaces the best with any
candidate that beats the baseline on training, whatever the best's own score. A candidate
that beats the baseline by less than the best does therefore becomes the new parent and the
new bar, so both drop.

MEASURED 2026-12-08 from `state.json` of job `20261207-105631-energy_arbitrage` on tig-adi
(`~/talos-rtb/runs/`; native scoring, greedy, one chain). The script walks `hypotheses` and
compares the `mean_rel_delta` of each iteration that became the best with the one it replaced:

- 126 of the 200 iterations became the best. 77 of them had a training mean at or below the
  best they replaced: 39 lower and 38 equal.
- The largest drop was from #13 at +0.404% to #16 at +0.150%. The second largest was from the
  run's highest best, #104 at +0.560%, to #105 at +0.317%. The final best, #200, is at
  +0.332%.
- 11 of the 126 had a mean above every earlier best's.

Correction, 2026-12-08: the second bullet first named #104 to #105 as the largest drop. We
recounted with the same walk before opening the pull request and found the drop from #13 to
#16 larger (0.254 against 0.243 percentage points). The other figures in this section came
out the same.

The rule was written this way on purpose (design spec 2026-09-11 §7.7,
`tests/test_loop.py::test_win_with_lower_delta_than_a_false_positive_best`). The package ships
`state.best`, so a candidate that passes held-out has to be the best. Every candidate that
beats the baseline gets a held-out check, so every such candidate was made the best. This
ties the choice of parent to the choice of which candidates are checked on held-out.

## Goals

- The best is replaced only by a candidate that clears it under the error ceiling: a higher
  mean, and a worst track no lower than the best's worst track less `track_tolerance`
  (`talos/scoring.py::clears`). This is already the rule while the best does not beat the
  baseline (issue #32).
- A candidate gets a held-out check only when it becomes the best and beats the baseline. A
  confirmed candidate is then still the best at that moment, so `won` and the package keep
  their meaning without any change to either.
- A scoring job does not score held-out nonces for a candidate that will not become the best.

## Non-goals

- Changing `beats`, any challenge's `BeatRule`, or the nonce sets.
- Changing anneal's accept rule. Anneal accepts a worse candidate as a chain's current node
  by design, and that never moved the job's best.
- Repairing the best of a job that has already run. A resumed job keeps the best it has, and
  the new rule applies from there.
- Anything in `run-to-budget`. This change does not depend on it.

## What this gives up

A best that failed held-out stays the parent and the bar. A later candidate with a lower
training score is not checked on held-out, even if it would have passed. Today's test pins the
opposite: k=5 gains 4% on training and fails held-out, k=3 gains 2% and is confirmed. Under
the new rule k=3 fails on score and the job keeps researching from k=5.

In the measured run #85 and #86 (+0.429%) were confirmed below the earlier high of +0.464% at
#46, so on the same sequence of candidates they would not have been checked. #88 (+0.517%)
would have been. The sequence would not be the same, because later edits would have started
from #46. Whether fewer, stronger checks find a better candidate is what the next run measures.

## Approaches

**A. A candidate under the best fails (chosen).** One rule decides both the parent and the
held-out check: only a new best is checked. The confirmed candidate is always the best, so
the package needs no change and the work builds on `main`. There are far fewer checks against
the one held-out set (11 instead of 126 on the measured sequence, counting by mean), and on
a native job the candidates under the best are no longer re-scored on the metered runtime.
The cost is the section above.

**B. A candidate under the best still gets the held-out check, and a pass is shipped without
becoming the best.** Runs confirm as often as today. It needs a slot for the confirmed
candidate that is separate from the best, which exists only on the unpushed `run-to-budget`
branch, and it keeps today's number of held-out checks. The owner chose A.

**C. A candidate that passes held-out replaces the best even from below.** Rejected: it needs
the held-out result of every candidate under the best, so it has B's checks, and the parent
would still drop on a pass.

## Design

**The rule (`talos/scoring.py::improves`).** We remove the `_wins(d, rule) or` term. What is
left is the error ceiling and `clears` against the bar. With no best on a mainnet start the
bar is the baseline against itself, (0, 0). Every challenge's `margin` is 0
(`talos/challenges.py::BeatRule`), so a candidate that beats the baseline also clears that
bar. The first candidate that beats the baseline therefore still becomes the best and is
still checked. `clears` compares means with `>`, so a candidate
that scores the same as the best does not replace it.

**The loop (`talos/loop.py::Loop._score_candidate`).** We call `_confirm` only when the
candidate became the best and beats the baseline. A candidate that beats the baseline but
does not clear the best is recorded as `failed:score`, like any other candidate under the
best. No outcome value is added. `worst_track_shortfall` still fills `error` when the mean was
over the best's and the worst track was not.

With several chains or a template start, a candidate that clears its own chain's best but not
the job's is `accepted` into the chain, as today. It is not the job's best, so it is not
checked on held-out, even if it beats the baseline.

**Native jobs.** `_validate_and_finish` runs only for a candidate that would become the best,
and `talos/scoring.py::validation_failure` applies `improves` to the metered result. Both
follow the new rule without further code: a metered result that beats the baseline but does
not clear the best is demoted as `not_improved`.

**Scoring jobs.** Today the job scores held-out whenever training beats the baseline
(`talos/scoring.py::holdout_decision`, called from `talos/bench.py::ModalBench.evaluate`,
`FakeBench.evaluate` and `talos/c3_job.py`). We give the request the bar so the job can apply
the loop's rule:

- `EvalRequest.bar: Bar | None = None`, and `holdout_decision(..., bar=None)`. When the
  training results beat the baseline but do not clear the bar, the decision is
  `(False, "not_best")`. `"not_best"` joins `HOLDOUT_REASONS`.
- The loop sets the bar on metered research requests and on native validation requests, from
  `state.best`. With no best it sends none, because any candidate that beats the baseline
  clears an empty bar, and a template start's bar is minus infinity, which should not go
  through JSON. The baseline, calibration and `talos compile` requests send none.
- The C3 and local payload carries `bar` only when it is set, and `request_hash` leaves it
  out, as it does `stop_at_error_ceiling`. A resume after an upgrade must reattach to the job
  an older version submitted instead of submitting a second one.
- The loop does not depend on the job obeying. If held-out rows come back for a candidate
  that did not become the best (a job submitted by an older version), the loop drops them.

**State and resume.** The state format does not change.

**Docs.** `docs/architecture.md`: the flowchart (the held-out check follows "new best that
beats the baseline"), the "Becomes the best" paragraph, the chains paragraph and the
validation paragraph. `README.md` and `docs/usage.md`: the sentences that say a candidate
that beats the baseline on training is scored again on held-out.

**Together with `run-to-budget`.** The two changes are independent. When they meet on one
branch, `_keep_confirmed` keeps its check, and its docstring loses the reason "improves()
makes any baseline-beater the best".

## What to expect in a run

These follow from the rule and need no code.

- Fewer iterations count as improvements, so `runs_since_improvement` reaches the distill and
  reset thresholds more often.
- There are fewer `confirming` and `false_positive` events, and fewer `new best` lines.

## Calls I made (check these)

- The branch starts from `origin/main`, not from `run-to-budget`.
- The scoring jobs skip held-out for a candidate that will not become the best. On a metered
  job this saves one held-out pass per such candidate. It is the larger half of the code
  change; without it the rule and the loop alone would still stop the best from dropping.
- A new held-out reason, `not_best`, instead of reusing `not_won`, so the job log says why
  held-out was skipped.
- A candidate that ties the best does not replace it.

## Left to the builder

- Test layout, following the fakes in `tests/test_loop.py`. Each new or changed test names the
  mutation it catches.
- These tests pin the old rule and are inverted, not deleted:
  `tests/test_scoring.py::test_a_win_is_an_improvement_even_under_a_higher_best`, the last
  assertion of `tests/test_scoring.py::test_a_stepping_stone_must_also_beat_the_current_best`
  (a +2% result under a +3% best), and
  `tests/test_loop.py::test_win_with_lower_delta_than_a_false_positive_best`.
- Correction 2026-12-08: a fourth test pins the old rule, found by applying the change to a
  scratch copy and running the suite.
  `tests/test_loop.py::test_two_greedy_chains_take_turns_and_keep_their_own_parent` expects
  the second chain's nodes to become the job's best; they are now `accepted` into their chain.
  It also needs the distill threshold raised, because three iterations in a row without a new
  best now occur in it and the distill call would consume a scripted provider reply.
  `tests/test_loop.py::test_false_positive_returns_to_research` keeps its outcome, because
  its second candidate scores above the first.
- The wording of the docs and of the job log line.
