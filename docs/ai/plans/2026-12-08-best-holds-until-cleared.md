# The Best Holds Until Cleared Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The research best is replaced only by a candidate that clears it, and only a new best that beats the baseline is checked on held-out nonces.

**Architecture:** `talos/scoring.py::improves` loses its "or beats the baseline" term, and the loop confirms only a candidate that became the best. The request then carries the best's bar (`EvalRequest.bar`), so `talos/scoring.py::holdout_decision`, which every backend calls, skips held-out scoring for a candidate that will not become the best.

**Tech Stack:** Python 3.11, pytest, ruff, agentify. No new dependency.

**Spec:** `docs/ai/specs/2026-12-08-best-holds-until-cleared-design.md`

## Global Constraints

- Work only in the worktree `/home/fibonadithya/TIG/Talos-best-holds`, branch `best-holds-until-cleared` (cut from `origin/main` at `a6941a0`). Never edit or check out anything in `/home/fibonadithya/TIG/Talos`.
- Python is the worktree's `.venv/bin/python` (3.11, already built with `uv venv --python 3.11 .venv` and `uv pip install --python .venv/bin/python -r requirements-dev.txt -e ".[all]"`). Never `python3 -m venv`, never `.venv/bin/pip`.
- The gate is `make check PYTHON=.venv/bin/python`. Baseline MEASURED 2026-12-08 on the untouched worktree: ruff `All checks passed!`, pytest `1277 passed, 16 deselected in 41.70s`, agentify `level 1: PASS`.
- Every pytest call carries `-m "not live"`. Never run `talos run`, `talos compile` or any live test.
- No `.py` line this plan adds is over 100 characters. ruff does not check this; each task has the check command. Docs keep the wrapping of the file they are in.
- The tasks run in order, one at a time. Task 2 starts from Task 1's commit: both edit `talos/scoring.py`, `talos/loop.py`, `tests/test_loop.py`, `docs/architecture.md` and `docs/usage.md`.
- Do not change `beats`, `_wins`, `clears`, any `BeatRule`, the nonce sets, `talos/lineage.py`, or the state format.
- Every new or changed test carries a `# mutation:` comment that names the code change it catches.
- Docs describe the system in the third person and state the rule directly. No metaphors.
- Stage explicit paths. Never `git add -A`, `git add .` or `git commit -a`. Run `git status --short` before each commit.
- Commit messages end with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- No push and no pull request in this plan.

## Review Focus

Each line is pinned by a test in the task named.

1. A scoring job submitted before the upgrade ignores the bar and returns held-out rows for a candidate under the best. The loop must drop them and not report a win. Task 2, `test_holdout_rows_for_a_candidate_under_the_best_are_dropped`.
2. Under `--search anneal`, a candidate that beats the baseline but not the best now reaches `Loop._anneal_step`, which no such candidate reached before. It must be treated like any worse candidate and never confirmed. Task 1, `test_anneal_treats_a_win_under_the_best_like_any_worse_candidate`.
3. A candidate that scores exactly the same as the best (38 of the 77 replacements in the measured run). It must not replace the best or get a held-out check. Task 1, the two `ties_the_best` tests.
4. No best yet: the first candidate of a job, and a template start, whose bar is minus infinity. The request must carry no bar, so nothing infinite reaches the payload JSON. Task 2, `test_the_request_carries_the_bests_bar`.
5. A `--track` job. The bar and the job's decision are both computed on the focus track's nonces. Task 2, `test_focused_job_skips_holdout_under_the_best`.

One more effect to know while editing tests: fewer iterations count as improvements, so three non-improving iterations in a row come sooner and the loop makes its distill LLM call. A test that scripts the provider reply by reply then loses its place. `test_two_greedy_chains_take_turns_and_keep_their_own_parent` needs `thresholds=Thresholds(distill=99)` for this reason.

---

### Before Task 1: commit the design and this plan

- [ ] **Step 1: Commit both documents**

```bash
cd /home/fibonadithya/TIG/Talos-best-holds
git status --short
git add docs/ai/specs/2026-12-08-best-holds-until-cleared-design.md docs/ai/plans/2026-12-08-best-holds-until-cleared.md
git commit -m "docs: best-holds-until-cleared design and plan"
```

Expected: `git status --short` shows only those two files, both untracked.

---

### Task 1: The best is replaced only by a candidate that clears it

**Files:**
- Modify: `talos/scoring.py` (`improves`, and the docstring of `validation_failure`)
- Modify: `talos/loop.py` (`Loop._score_candidate`: the comment above `wins = beats(...)` and the `if wins:` before `_confirm`)
- Test: `tests/test_scoring.py`, `tests/test_loop.py`
- Docs: `docs/architecture.md`, `README.md`, `docs/usage.md`

**Interfaces:**
- Consumes: nothing.
- Produces: `improves(d, bar, rule)` is True only when `d.error_rate <= rule.error_ceiling` and `clears(d.mean_rel_delta, d.worst_rel_delta, bar, rule)`. `Loop._score_candidate` calls `_confirm` only when `improved and wins`. In `tests/test_loop.py`: `B2`, `UNDER_BEST` and `k3_holds_up`, which Task 2's tests reuse.

- [ ] **Step 1: Change the scoring tests**

In `tests/test_scoring.py`, replace `test_a_win_is_an_improvement_even_under_a_higher_best` with:

```python
def test_a_win_under_a_higher_best_is_not_an_improvement():
    # +1% on every track beats the baseline, under a best at +5%
    win = bundle_delta(IBASE, irows(10100, 10100, 10100, 10100, 10100))
    assert win.mean_rel_delta == 0.01 and win.worst_rel_delta == 0.01
    # mutation: restoring the beats() disjunct in improves() lets any candidate that beats the
    # baseline replace a better best, so the parent and the bar drop
    assert not improves(win, Bar(0.05, 0.05), BeatRule())
    assert improves(win, Bar(0.005, 0.005), BeatRule())  # control: it clears a lower best


def test_a_candidate_that_ties_the_best_is_not_an_improvement():
    win = bundle_delta(IBASE, irows(10100, 10100, 10100, 10100, 10100))
    # mutation: `>=` on the mean in clears() replaces the best with an equal-scoring candidate
    assert not improves(win, Bar(0.01, 0.01), BeatRule())
```

In `test_a_stepping_stone_must_also_beat_the_current_best`, replace the last comment and the `big` lines with:

```python
    # beating the baseline is not enough: +2% under a +3% best is not an improvement
    big = vrows([102, 102, 102, 102])
    # mutation: restoring the beats() disjunct in improves() validates it
    assert validation_failure(True, big, big, VBASE, Bar(0.03, 0.03), VRULE)[0] == "not_improved"
    assert validation_failure(True, big, big, VBASE, Bar(0.01, 0.01), VRULE)[0] is None
```

- [ ] **Step 2: Change the loop tests**

In `tests/test_loop.py`, replace `test_win_with_lower_delta_than_a_false_positive_best` with:

```python
B2 = Budget(usd=None, hours=None, iterations=2, compute_usd=None)
# Iteration 1 moves k=1 to k=5 (+4%, the best). Iteration 2 moves k=5 to k=3: +2%, which
# beats the baseline and is under the best.
UNDER_BEST = [hyp("a"), edit(5), hyp("b"), edit(3, frm=5)]


def k3_holds_up(challenge, files, ns):
    """quality_from_files on training; on held-out only k=3 beats the baseline's 100."""
    k = int(re.search(r"let k = (\d+);", files["mod.rs"]).group(1))
    if ns.start >= 1_000_000:
        return [100 + (2 if k == 3 else 0) for _ in ns.nonces()]
    return [100 + k - 1 for _ in ns.nonces()]


def test_a_win_under_a_false_positive_best_is_not_checked_on_held_out(tmp_path):
    # k=5 fails held-out and stays the best. k=3 would pass held-out, but it is under the best.
    loop, fp, fb, store = make(tmp_path, UNDER_BEST, k3_holds_up, B2)
    st = loop.run()
    # mutation: restoring the beats() disjunct in improves() makes k=3 the best and the job won
    # mutation: confirming on `wins` alone reports won with k=5 still in state.best
    assert st.status == "exhausted" and st.best.iteration == 1
    assert "let k = 5;" in st.best.files["mod.rs"]
    assert st.hypotheses[1]["outcome"] == "failed:score"
    assert st.confirmed == [] and st.false_positives == [1]


def test_a_candidate_that_ties_the_best_does_not_replace_it(tmp_path):
    def capped(challenge, files, ns):
        k = int(re.search(r"let k = (\d+);", files["mod.rs"]).group(1))
        if ns.start >= 1_000_000:
            return [100 for _ in ns.nonces()]
        return [100 + min(k, 5) - 1 for _ in ns.nonces()]  # k=6 scores what k=5 does
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(6, frm=5)], capped,
                               B2)
    st = loop.run()
    # mutation: `>=` on the mean in clears() makes the tie the best and checks it on held-out
    assert [h["outcome"] for h in st.hypotheses] == ["improved", "failed:score"]
    assert st.best.iteration == 1 and st.false_positives == [1]
```

In `test_two_greedy_chains_take_turns_and_keep_their_own_parent`: pass `thresholds=Thresholds(distill=99)` to `make`, and replace the outcomes assertion with the two below. Chain 1's nodes 2 and 4 beat the baseline (+2%, +3%) under chain 0's best, so they are `accepted` into their chain and not checked on held-out. The other assertions stay as they are.

```python
    assert [h["outcome"] for h in st.hypotheses] == [
        "improved", "accepted", "improved", "accepted", "failed:score", "failed:score",
        "improved"]
    # mutation: confirming a chain-only node gives false_positives [1, 2, 3, 4, 7]
    assert st.best.iteration == 7 and st.false_positives == [1, 3, 7]
```

Add after `test_a_native_loss_is_not_validated`:

```python
def test_a_native_win_under_the_best_is_not_validated(tmp_path):
    fb = FakeBench(heldout_flat)
    loop, fp, _, store = native(tmp_path, UNDER_BEST, bench=fb, budget=B2)
    st = loop.run()
    # mutation: restoring the beats() disjunct in improves() re-scores k=3 on the metered
    # runtime, a fourth call
    assert [c.mode for c in fb.calls] == ["native", "metered", "native"]
    assert [v["iteration"] for v in st.validations] == [1]
    assert st.best.iteration == 1 and st.hypotheses[1]["outcome"] == "failed:score"
```

Add after `test_anneal_rejects_when_the_draw_is_over_p`:

```python
def test_anneal_treats_a_win_under_the_best_like_any_worse_candidate(tmp_path, monkeypatch):
    # k=3 is +2%: it beats the baseline and is 0.03 below its parent, the best at +5%
    monkeypatch.setattr("talos.loop.draw", lambda job_id, chain, iteration: 0.0)
    loop, fp, fb, store = annealing(tmp_path, [hyp("up"), edit(6), hyp("back"), edit(3, frm=6)],
                                    stop_after=2)
    st = loop.run()
    node = st.nodes[1]
    # mutation: restoring the beats() disjunct in improves() makes node 2 the job best, with
    # no accept decision recorded
    assert node.outcome == "accepted" and st.chains[0].current == 2
    assert node.probability == pytest.approx(math.exp(-0.03 / 0.04775))
    assert st.best.iteration == 1
    # mutation: confirming on `wins` alone checks the accepted node: false_positives [1, 2]
    assert st.false_positives == [1] and st.confirmed == []
```

- [ ] **Step 3: Run the changed tests and see them fail**

Run: `timeout 300 .venv/bin/python -m pytest -q -m "not live" tests/test_scoring.py tests/test_loop.py`
Expected: exactly these 8 fail, the rest pass: the two new scoring tests, `test_a_stepping_stone_must_also_beat_the_current_best`, the four new loop tests, and `test_two_greedy_chains_take_turns_and_keep_their_own_parent`.

- [ ] **Step 4: Change `improves` in `talos/scoring.py`**

`improves(d: BundleDelta, bar: Bar, rule: BeatRule) -> bool` returns the error-ceiling check and `clears(...)` only; the `_wins(d, rule) or` term goes. Rewrite its docstring to say: the best is the code later iterations edit and the bar they must clear; a candidate replaces it only by clearing it under the error ceiling; beating the baseline is neither required (stepping stones, user decision 2026-09-29) nor enough (a weaker candidate would replace a better best); the mean alone is not enough either (issue #32). In the docstring of `validation_failure`, replace "(improves(): it clears the current best, or beats the baseline)" with "(improves(): it clears the current best)".

- [ ] **Step 5: Gate the confirmation in `talos/loop.py::Loop._score_candidate`**

Change `if wins:` before `self._confirm(cand, res.holdout, res.holdout_reason)` to `if improved and wins:`. Replace the three-line comment that starts `# spec §7.7:` with one that says: only a candidate that became the best is checked on held-out, so a confirmed candidate is always `state.best`; a candidate that beats the baseline without clearing the best fails on score like any other.

- [ ] **Step 6: Run the tests and see them pass**

Run: `timeout 300 .venv/bin/python -m pytest -q -m "not live" tests/test_scoring.py tests/test_loop.py`
Expected: all pass.

- [ ] **Step 7: Update the docs**

`docs/architecture.md`, flowchart. Replace the `beats{...}` node line with these two:

```
    clears{"Clears the best?<br/>mean up, worst track held"}
    beats{"The new best beats<br/>the baseline on training?"}
```

and replace the three edges from `errors -- yes --> beats` to `beats -- yes --> confirm --> confirmed` with:

```
    errors -- yes --> clears
    clears -- no --> failed
    clears -- "yes (it becomes the best)" --> beats
    beats -- no --> failed
    beats -- yes --> confirm --> confirmed
```

`docs/architecture.md`, prose. Each paragraph keeps its `path::symbol` references.
- The paragraph that starts `"Becomes the best"`: it is no longer "a separate, looser rule". State that a candidate becomes the best only when it clears the best under the error ceiling (mean above the best's, worst track no lower than the best's worst less `track_tolerance`); that a candidate scoring the same as the best does not replace it; that beating the baseline is not required, so a stepping stone is kept, and not enough, so a candidate that beats the baseline with a lower score than the best is recorded as `failed:score`; and that only a candidate that became the best and beats the baseline is checked on held-out, so the confirmed candidate is always the best. Keep the sentences on the no-best bar and on the `error` naming the track.
- "Chains and the accept rule": add that a candidate accepted into its chain without becoming the job's best is not checked on held-out, even when it beats the baseline. In the next paragraph, "An accepted-worse candidate is never validated, confirmed or packaged" becomes a statement about any candidate accepted without becoming the job's best.
- "Validation": where it says the rule "is not `beats` alone", add that beating the baseline is not enough either: a metered result that beats the baseline under the best is demoted as `not_improved`.

`README.md` line 29: "A candidate that beats the baseline on training is scored again on held-out nonces" becomes a candidate that becomes the best and beats the baseline on training.
`docs/usage.md` line 382 (`--track`): "When a candidate wins on training" becomes "When a new best wins on training".

Leave `README.md` line 90 and `talos/data/agent_guide.md` as they are: they describe the candidate being confirmed, which is still one that beat the baseline on training.

- [ ] **Step 8: Run the gate and the line-length check**

Run: `make check PYTHON=.venv/bin/python`
Expected: ruff `All checks passed!`, pytest `1281 passed, 16 deselected` (1277, plus 6 new tests, minus the 2 they replace), agentify `level 1: PASS`.

Run:
```bash
git diff -U0 -- '*.py' | .venv/bin/python -c "import sys; bad=[l for l in sys.stdin.read().splitlines() if l.startswith('+') and not l.startswith('+++') and len(l) > 101]; print(bad); sys.exit(bool(bad))"
```
Expected: `[]`.

- [ ] **Step 9: Commit**

```bash
git status --short
git add talos/scoring.py talos/loop.py tests/test_scoring.py tests/test_loop.py docs/architecture.md README.md docs/usage.md
git commit -m "Keep the best until a candidate clears it, not until one beats the baseline"
```

- [ ] **Step 10: Mutation-check the tests**

Only after the commit, so that restoring a file cannot lose work. `git status --short` must print nothing before the first row. For each row: make the change, run `PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=<scratchpad>/pyc/t1-<row number> timeout 300 .venv/bin/python -m pytest -q -m "not live" -p no:cacheprovider tests/test_scoring.py tests/test_loop.py`, confirm every named test fails, then `git restore <file>`. `<scratchpad>` is the running session's own scratchpad directory, and each row gets a new cache directory under it. After the last row `git status --short` prints nothing again. A named test that passes under its mutation is a defect in the test: fix the test and commit the fix.

| # | Mutation | Must fail |
|---|---|---|
| 1 | `improves`: put `_wins(d, rule) or` back | `test_a_win_under_a_higher_best_is_not_an_improvement`, `test_a_win_under_a_false_positive_best_is_not_checked_on_held_out`, `test_a_native_win_under_the_best_is_not_validated` |
| 2 | loop: `if improved and wins:` back to `if wins:` | `test_a_win_under_a_false_positive_best_is_not_checked_on_held_out`, `test_anneal_treats_a_win_under_the_best_like_any_worse_candidate` |
| 3 | `clears`: `mean_delta >= bar.mean` | `test_a_candidate_that_ties_the_best_is_not_an_improvement`, `test_a_candidate_that_ties_the_best_does_not_replace_it` |

---

### Task 2: The scoring job skips held-out for a candidate that will not become the best

**Files:**
- Modify: `talos/scoring.py` (`holdout_decision`)
- Modify: `talos/bench.py` (`HOLDOUT_REASONS`, `EvalRequest`, `ModalBench.evaluate`, `FakeBench.evaluate`)
- Modify: `talos/c3_jobdir.py` (`payload`, `request_hash`)
- Modify: `talos/c3_job.py` (`main`)
- Modify: `talos/loop.py` (`Loop._request`)
- Test: `tests/test_bench.py`, `tests/test_c3_jobdir.py`, `tests/test_c3_job.py`, `tests/test_c3_bench.py`, `tests/test_loop.py`
- Docs: `docs/architecture.md`, `docs/usage.md`

**Interfaces:**
- Consumes: Task 1's `improves` and the `improved and wins` gate; `B2`, `UNDER_BEST`, `k3_holds_up` in `tests/test_loop.py`.
- Produces:
  - `holdout_decision(baseline_training, training, rule, bar: Bar | None = None) -> tuple[bool, str]`
  - `EvalRequest.bar: Bar | None = None`, the last field
  - `"not_best"` in `HOLDOUT_REASONS`
  - payload key `"bar"`: `{"mean": float, "worst": float}`, present only when the request has a bar

- [ ] **Step 1: Write the bench and scoring tests**

In `tests/test_bench.py`, import `Bar` from `talos.scoring` and add:

```python
def test_holdout_decision_skips_a_win_that_does_not_clear_the_bar():
    tr = base(110)  # +10% on a baseline of 100
    # mutation: ignoring the bar scores held-out for a candidate the loop will not confirm
    assert holdout_decision(base(100), tr, BeatRule(), Bar(0.2, 0.2)) == (False, "not_best")
    assert holdout_decision(base(100), tr, BeatRule(), Bar(0.05, 0.05)) == (True, "won")
    # a tie with the bar does not clear it
    assert holdout_decision(base(100), tr, BeatRule(), Bar(0.1, 0.1)) == (False, "not_best")
    # mutation: letting the bar replace the win check scores held-out for a candidate that
    # clears a low bar without beating the baseline
    assert holdout_decision(base(100), base(100), BeatRule(), Bar(-1.0, -1.0)) == (
        False, "not_won")
    # the baseline measurement has no baseline to beat and is never skipped
    assert holdout_decision(None, tr, BeatRule(), Bar(0.2, 0.2)) == (True, "forced")


def test_fake_bench_skips_holdout_for_a_win_under_the_bar():
    fb = FakeBench(lambda ch, files, ns: [110 for _ in ns.nonces()])
    r = req(baseline=base(100))
    r.bar = Bar(0.2, 0.2)
    res = fb.evaluate(r)
    # mutation: FakeBench.evaluate not passing request.bar hides the skip from every loop test
    assert res.holdout is None and res.holdout_reason == "not_best" and fb.holdout_runs == 0
    r.bar = Bar(0.05, 0.05)
    assert fb.evaluate(r).holdout_reason == "won" and fb.holdout_runs == 1
```

Add after `test_modal_evaluate_skips_holdout_on_a_loss_and_charges_each_call`:

```python
def test_modal_evaluate_skips_holdout_for_a_win_under_the_bar(monkeypatch):
    starmaps = []

    class Fn:
        def hydrate(self):
            pass

        def remote(self, files):
            return {"ok": True, "artifact_id": "art", "output": "ok"}

        def starmap(self, args):
            starmaps.append(len(batch_tasks(args)))
            return batch_rows(args, runtime_ms=1000)

    mod = types.ModuleType("modal")
    mod.exception = types.SimpleNamespace(NotFoundError=type("NotFoundError", (Exception,), {}))
    mod.Function = types.SimpleNamespace(from_name=lambda app, name: Fn())
    monkeypatch.setitem(sys.modules, "modal", mod)
    b = ModalBench()
    r = req(baseline=base(50))  # candidate 100 against a baseline of 50: +100%
    r.bar = Bar(2.0, 2.0)
    res = b.evaluate(r)
    # mutation: ModalBench.evaluate not passing request.bar pays for a held-out run per win
    assert starmaps == [3] and res.holdout is None and res.holdout_reason == "not_best"
```

- [ ] **Step 2: Write the job tests**

In `tests/test_c3_jobdir.py`, import `Bar` from `talos.scoring` and add after `test_the_stop_flag_is_in_the_payload_only_when_set_and_never_in_the_hash`:

```python
def test_the_bar_is_in_the_payload_only_when_set_and_never_in_the_hash():
    # Absent by default, so a request without it is byte-for-byte what it was
    assert "bar" not in c3_jobdir.payload(req())
    r = req()
    r.bar = Bar(0.04, 0.01)
    # mutation: dropping it from the payload, and the job scores held-out on every win
    assert c3_jobdir.payload(r)["bar"] == {"mean": 0.04, "worst": 0.01}
    # mutation: hashing it makes a resume after the upgrade miss the job the old version
    # submitted for the same files and nonces, and submit a second, still-billing one
    assert c3_jobdir.request_hash(r) == c3_jobdir.request_hash(req())
    zero = req()
    zero.bar = Bar(0.0, 0.0)
    # mutation: a truthiness test on the bar's values drops a best that ties the baseline
    assert c3_jobdir.payload(zero)["bar"] == {"mean": 0.0, "worst": 0.0}
```

In `tests/test_c3_job.py`, import `Bar` from `talos.scoring`, give `setup` a `bar=None` parameter that sets `req.bar = bar` next to `req.stop_at_error_ceiling = stop`, and add after `test_loss_skips_holdout`:

```python
def test_a_win_under_the_bar_skips_holdout(tmp_path):
    mono, work, art = setup(tmp_path, bar=Bar(0.5, 0.5))  # 120 against 100 is +20%
    logs = []
    c3_job.main(workdir=work, artifacts_dir=art, run=fake_run(quality=120), monorepo=mono,
                log=logs.append)
    r = json.loads((art / "results.json").read_text())
    # mutation: the job not reading the bar from the payload scores held-out for nothing
    assert r["holdout"] is None and r["holdout_reason"] == "not_best"
    assert r["started"] == {"training": True, "holdout": False}
    assert any("not_best" in line for line in logs)


def test_a_win_over_the_bar_scores_holdout(tmp_path):
    mono, work, art = setup(tmp_path, bar=Bar(0.1, 0.1))
    c3_job.main(workdir=work, artifacts_dir=art, run=fake_run(quality=120), monorepo=mono,
                log=lambda *a: None)
    r = json.loads((art / "results.json").read_text())
    # mutation: skipping held-out whenever the payload has a bar leaves a new best unconfirmed
    assert r["holdout_reason"] == "won"
    assert [x["nonce"] for x in r["holdout"]] == [1_000_000, 1_000_001]
```

In `tests/test_c3_bench.py`, add after `test_timed_out_during_holdout_marks_holdout_reason_timeout`:

```python
def test_a_not_best_result_reads_back_with_no_holdout(tmp_path):
    doc = results_doc(n=2, holdout=False)
    doc["holdout_reason"] = "not_best"
    b, _ = bench(tmp_path, FakeC3(["RUNNING", "COMPLETED"], doc))
    r = b.evaluate(req(n=2))
    # mutation: leaving "not_best" out of HOLDOUT_REASONS makes EvalResult reject the job's
    # result, and the client reports the job as unreadable
    assert r.holdout is None and r.holdout_reason == "not_best"
```

- [ ] **Step 3: Write the loop tests**

In `tests/test_loop.py`, import `Bar` from `talos.scoring`. In `test_a_win_under_a_false_positive_best_is_not_checked_on_held_out` add a last line:

```python
    # mutation: a request without the bar scores held-out for k=3 as well
    assert fb.holdout_runs == 1
```

and add after it:

```python
def test_the_request_carries_the_bests_bar(tmp_path):
    loop, fp, fb, store = make(tmp_path, UNDER_BEST, k3_holds_up, B2)
    loop.run()
    # mutation: sending the no-best bar puts (0, 0), or minus infinity on a template start,
    # into the payload
    assert fb.calls[0].bar is None
    # mutation: a request without the bar never lets the job skip held-out
    assert fb.calls[1].bar == Bar(0.04, 0.04)


class OldJobBench(FakeBench):
    """A job submitted by a version without the bar: it scores held-out on any win."""

    def evaluate(self, request):
        return super().evaluate(replace(request, bar=None))


def test_holdout_rows_for_a_candidate_under_the_best_are_dropped(tmp_path):
    fb = OldJobBench(k3_holds_up)
    loop, fp, _, store = make(tmp_path, UNDER_BEST, budget=B2, bench=fb)
    st = loop.run()
    assert fb.holdout_runs == 2  # the old job did score held-out for k=3, and it passed
    # mutation: confirming on `wins` alone reports won with k=5 still in state.best
    assert st.status == "exhausted" and st.confirmed == [] and st.best.iteration == 1
    assert st.false_positives == [1]


def test_focused_job_skips_holdout_under_the_best(tmp_path):
    loop, fp, fb, store = make(tmp_path, UNDER_BEST, heldout_flat, B2, track="t",
                               two_tracks=True)
    st = loop.run()
    assert st.best.iteration == 1 and st.false_positives == [1]
    # mutation: a focused job's request without the bar scores held-out for k=3: the focus
    # track's held-out nonces and the other track's guard nonces
    assert fb.holdout_runs == 1 and fb.calls[1].bar == Bar(0.04, 0.04)
```

Add after `test_a_native_win_under_the_best_is_not_validated`:

```python
def test_native_validation_carries_the_bar_and_research_does_not(tmp_path):
    fb = FakeBench(heldout_flat)
    loop, fp, _, store = native(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(6, frm=5)],
                                bench=fb, budget=B2)
    st = loop.run()
    assert [c.mode for c in fb.calls] == ["native", "metered", "native", "metered"]
    # mutation: a native research request with a bar puts a held-out rule on a call that
    # scores no held-out; a validation without one scores held-out under the best
    assert [c.bar for c in fb.calls] == [None, None, None, Bar(0.04, 0.04)]
    assert st.best.iteration == 2
```

- [ ] **Step 4: Run the new tests and see them fail**

Run: `timeout 300 .venv/bin/python -m pytest -q -m "not live" tests/test_bench.py tests/test_c3_jobdir.py tests/test_c3_job.py tests/test_c3_bench.py tests/test_loop.py`
Expected: 11 fail: 10 of the 11 new tests, and `test_a_win_under_a_false_positive_best_is_not_checked_on_held_out` on its new last line. The eleventh new test, `test_a_win_over_the_bar_scores_holdout`, passes already: it is the control for an over-eager skip.

- [ ] **Step 5: Give `holdout_decision` the bar (`talos/scoring.py`)**

`holdout_decision(baseline_training, training, rule, bar: Bar | None = None) -> tuple[bool, str]`. The decisions, in this order: no baseline is `(True, "forced")`; an unscoreable delta or a delta that does not win is `(False, "not_won")`; a win with a bar that `improves(d, bar, rule)` rejects is `(False, "not_best")`; otherwise `(True, "won")`. Compute `bundle_delta` once. The docstring says the bar is the best's, sent by the loop so the job applies the loop's rule.

- [ ] **Step 6: Carry the bar on the request (`talos/bench.py`)**

Add `"not_best"` to `HOLDOUT_REASONS`. Add `bar: Bar | None = None` as the last field of `EvalRequest`, with a comment: the best's mean and worst-track deltas; a job skips held-out for a candidate that beats the baseline without clearing it; None when there is no best, and on the baseline, calibration and compile requests. Pass `request.bar` to `holdout_decision` in `ModalBench.evaluate` and in `FakeBench.evaluate`.

- [ ] **Step 7: Put the bar in the job payload (`talos/c3_jobdir.py`, `talos/c3_job.py`)**

In `payload`: `p["bar"] = asdict(request.bar)` only when `request.bar is not None`. In `request_hash`: pop `"bar"` beside `"stop_at_error_ceiling"`, and extend that comment to cover it. In `c3_job.main`: build `Bar(**payload["bar"])` when `payload.get("bar") is not None`, else `None`, and pass it to `holdout_decision`.

- [ ] **Step 8: Set the bar in `talos/loop.py::Loop._request`**

Pass `bar=Bar.of(self.state.best.delta) if self.state.best else None` to `EvalRequest`. In the `scoring == "native"` branch also set `req.bar = None`, since that request scores no held-out. In the docstring of `Loop._confirm`, "scores held-out only on a win" becomes "scores held-out only for a win that clears the best".

- [ ] **Step 9: Run the tests and see them pass**

Run: `timeout 300 .venv/bin/python -m pytest -q -m "not live" tests/test_bench.py tests/test_c3_jobdir.py tests/test_c3_job.py tests/test_c3_bench.py tests/test_loop.py tests/test_scoring.py`
Expected: all pass, including `test_request_hash_is_unchanged_from_before_hyperparameters_existed`.

- [ ] **Step 10: Update the docs**

`docs/architecture.md`, at the end of the "Becomes the best" paragraph: the scoring job applies the same rule before it scores held-out (`talos/scoring.py::holdout_decision`); the request carries the best's bar (`talos/bench.py::EvalRequest`), and a candidate that beats the baseline without clearing it comes back with the held-out reason `not_best` and no held-out rows.
`docs/usage.md` line 387 (`--nonces`): "then again on held-out when it wins on training" becomes: then again on held-out when it becomes the best and beats the baseline on training.

- [ ] **Step 11: Run the gate and the line-length check**

Run: `make check PYTHON=.venv/bin/python`
Expected: ruff `All checks passed!`, pytest `1292 passed, 16 deselected` (1281 + 11 new), agentify `level 1: PASS`.

Run the line-length command of Task 1 Step 8. Expected: `[]`.

- [ ] **Step 12: Commit**

```bash
git status --short
git add talos/scoring.py talos/bench.py talos/c3_jobdir.py talos/c3_job.py talos/loop.py tests/test_bench.py tests/test_c3_jobdir.py tests/test_c3_job.py tests/test_c3_bench.py tests/test_loop.py docs/architecture.md docs/usage.md
git commit -m "Skip held-out scoring for a candidate that will not become the best"
```

- [ ] **Step 13: Mutation-check the tests**

Same procedure as Task 1 Step 10, after the commit, with cache prefix `t2-<row number>` and the six test files of Step 9.

| # | Mutation | Must fail |
|---|---|---|
| 1 | `holdout_decision`: skip the `not_best` branch | `test_holdout_decision_skips_a_win_that_does_not_clear_the_bar` |
| 2 | `holdout_decision`: run the win check only when `bar is None` | `test_holdout_decision_skips_a_win_that_does_not_clear_the_bar` |
| 3 | `FakeBench.evaluate`: do not pass `request.bar` | `test_fake_bench_skips_holdout_for_a_win_under_the_bar` |
| 4 | `ModalBench.evaluate`: do not pass `request.bar` | `test_modal_evaluate_skips_holdout_for_a_win_under_the_bar` |
| 5 | `payload`: never write `"bar"` | `test_the_bar_is_in_the_payload_only_when_set_and_never_in_the_hash` |
| 6 | `request_hash`: do not pop `"bar"` | `test_the_bar_is_in_the_payload_only_when_set_and_never_in_the_hash` |
| 7 | `c3_job.main`: `bar = None` | `test_a_win_under_the_bar_skips_holdout` |
| 8 | `HOLDOUT_REASONS`: no `"not_best"` | `test_a_not_best_result_reads_back_with_no_holdout` |
| 9 | `_request`: `bar=None` | `test_the_request_carries_the_bests_bar` |
| 10 | `_request`: `bar=self._best_bar()` | `test_the_request_carries_the_bests_bar` |
| 11 | `_request`: native branch keeps the bar | `test_native_validation_carries_the_bar_and_research_does_not` |
| 12 | loop: `if improved and wins:` back to `if wins:` | `test_holdout_rows_for_a_candidate_under_the_best_are_dropped` |
| 13 | `holdout_decision`: `not_best` whenever a bar is given | `test_a_win_over_the_bar_scores_holdout` |
