# Run to Budget Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Talos run no longer stops at the first held-out pass. It runs until a budget dimension runs out and ships the best confirmed candidate, ranked on training. `--stop-on-win` restores the old stop.

**Architecture:** `JobSpec.stop_on_win` (frozen with the job) and `JobState.confirmed_best` (a second `Candidate` slot, next to `best`). `Loop._confirm` fills the slot when a pass clears the confirmed candidate's training delta (`scoring.clears`), and only ends the run when `stop_on_win` is set. At budget exhaustion the status is `won` if the slot is filled. The package, submission hint, report and inspect output read the shipped candidate (`confirmed_best or best`) through one helper.

**Tech Stack:** Python 3.11, pytest, ruff, agentify (`make check`).

**Spec:** `docs/ai/specs/2026-12-07-run-to-budget-design.md`

## Global Constraints

- Branch from **`origin/main`** (the local checkout's `fix-worst-track-best` is 76 commits behind and already merged). Work in a git worktree: other sessions switch branches in the shared checkout.
- Exit codes keep their meaning: `talos run` returns 0 when the final status is `won`, 1 otherwise.
- `WIN_STOP_REASON = "beat baseline on training and held-out nonces"`. This is the exact string used today, so old `won` jobs still match it.
- Old `job.json` without `stop_on_win` loads as `False`. Old `state.json` without `confirmed_best` loads as `None`.
- Event kind `confirmed` for a pass that does not end the run. Event kind `won` only when the run ends on the pass (`--stop-on-win`).
- Hypothesis/node outcome stays `"won"` for every confirmed iteration (existing `_mark_won`).
- Which pass is shipped (user decision 2026-12-07): a pass replaces `confirmed_best` only if `confirmed_best is None` or `scoring.clears(d["mean_rel_delta"], d["worst_rel_delta"], Bar.of(confirmed_best.delta), self.rule)` with `d = cand.delta`. Do not use `improves` (it accepts any baseline-beater) and do not rank on held-out.
- `--stop-on-win` is CLI-only (no config key). It is refused together with `--resume` (exit 2), because the setting is fixed when the job starts.
- `talos demo` keeps `stop_on_win=True`: its script ends on a win.
- JSON output: adding `confirmed_best` is additive. `schema_version` stays 1 (`docs/json-output.md` line 11 bumps only on removed/renamed/changed-meaning keys).
- Tests: every new test carries a `# mutation:` comment naming the change it catches, as in the existing suite.
- Never weaken an existing assertion to make it pass. A test that is about the first-pass stop gets `stop_on_win=True` / `--stop-on-win`.

## Review Focus

1. **Resuming a `won` job that ran out of budget.** It must continue with `--add-*` and print the add-budget hint without one. A job stopped by `--stop-on-win` must stay non-resumable. (Task 4 tests both.)
2. **A cancelled or failed run that already has a confirmed candidate.** The package ships the confirmed candidate and the hint says "code to submit", but the status stays `cancelled`/`failed` with exit 1. (Task 3 and Task 4 tests.)
3. **A later candidate improves on training but fails held-out after a pass.** The package README must name the later iteration and still ship the confirmed one, and `best/` must keep the later one for research. (Task 2 and Task 3 tests.)
4. **An old `won` job (state from before this change, no `confirmed_best`).** It packages exactly as before and stays non-resumable. (Task 1 test for loading; Task 4 resume test uses the old stop reason.)
5. **A tree search (template start, anneal, or several chains) where the shipped candidate is no longer `state.best`.** `evidence_draft`'s `_best_path` must walk from the shipped iteration. This works because `Node.best` is set when a node is created and never cleared (`loop.py::_add_node`). (Task 3 test.)

---

### Task 0: Worktree and baseline measurement

**Files:** none changed except the spec, which is committed here.

- [ ] **Step 1: Create the worktree from a fresh main**

```bash
cd /home/fibonadithya/TIG/Talos
git fetch origin
git worktree add ../Talos-run-to-budget -b run-to-budget origin/main
cp docs/ai/specs/2026-12-07-run-to-budget-design.md ../Talos-run-to-budget/docs/ai/specs/
cp docs/ai/plans/2026-12-07-run-to-budget.md ../Talos-run-to-budget/docs/ai/plans/
```

- [ ] **Step 2: Commit the spec and plan in the worktree**

```bash
cd /home/fibonadithya/TIG/Talos-run-to-budget
git status --short
git add docs/ai/specs/2026-12-07-run-to-budget-design.md docs/ai/plans/2026-12-07-run-to-budget.md
git commit -m "docs: run-to-budget design and plan"
```

- [ ] **Step 3: Confirm the worktree's code is the code under test**

The shared venv's editable install points at the main checkout. `python -m` puts the current directory first on `sys.path`, so running from the worktree imports the worktree's `talos`.
Run (from the worktree): `/home/fibonadithya/TIG/Talos/.venv/bin/python -c "import talos; print(talos.__file__)"`
Expected: a path under `/home/fibonadithya/TIG/Talos-run-to-budget/talos/`. If it prints the main checkout's path, stop and report.

- [ ] **Step 4: Measure the starting test count**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -m "not live" -p no:cacheprovider > /tmp/claude-1000/s/634239589162/scratchpad/baseline-tests.log 2>&1; tail -3 /tmp/claude-1000/s/634239589162/scratchpad/baseline-tests.log`
Expected: all pass. Record the count: it is the "before" number for the final report. (On the stale checkout it was 1143 passed in 42 s, which does not count as a measurement of main.)

---

### Task 1: State fields and helpers

**Files:**
- Modify: `talos/state.py` (`JobSpec`, `JobState`, module constants)
- Test: `tests/test_state.py`

**Interfaces:**
- Produces:
  - `WIN_STOP_REASON: str = "beat baseline on training and held-out nonces"`
  - `JobSpec.stop_on_win: bool = False` (last field, after `anneal`)
  - `JobState.confirmed_best: Candidate | None = None`, serialized under key `"confirmed_best"` like `best`
  - `def shipped(state: JobState) -> Candidate | None`: `state.confirmed_best or state.best`
  - `def stopped_on_win(state: JobState) -> bool`: `state.status == "won" and state.stop_reason == WIN_STOP_REASON`

- [ ] **Step 1: Write the failing tests**

```python
def test_spec_stop_on_win_defaults_false_and_round_trips():
    # mutation: defaulting to True, or dropping the field from to_dict, changes old jobs' stop
    d = spec().to_dict()               # tests/test_state.py::spec
    d.pop("stop_on_win")
    assert JobSpec.from_dict(d).stop_on_win is False
    on = replace(spec(), stop_on_win=True)
    assert JobSpec.from_dict(on.to_dict()).stop_on_win is True

def test_confirmed_best_round_trips_and_old_state_loads_none():
    # mutation: not serializing confirmed_best loses the confirmed candidate on resume
    st = JobState.fresh(Spend(started_at=0.0))
    st.confirmed_best = Candidate(4, {"mod.rs": "x"}, "a", [], {"mean_rel_delta": 0.01}, {"title": "t"})
    back = JobState.from_dict(json.loads(json.dumps(st.to_dict())))
    assert back.confirmed_best.iteration == 4 and back.confirmed_best.files == {"mod.rs": "x"}
    old = st.to_dict(); old.pop("confirmed_best")
    assert JobState.from_dict(old).confirmed_best is None

def test_shipped_prefers_the_confirmed_candidate():
    # mutation: returning best first ships an unconfirmed later candidate
    st = JobState.fresh(Spend(started_at=0.0))
    st.best = Candidate(2, {}, "", [], {}, {})
    assert shipped(st).iteration == 2
    st.confirmed_best = Candidate(1, {}, "", [], {}, {})
    assert shipped(st).iteration == 1
    st.best = None
    assert shipped(st).iteration == 1

@pytest.mark.parametrize("status,reason,expected", [
    ("won", WIN_STOP_REASON, True), ("won", "iterations", False),
    ("exhausted", WIN_STOP_REASON, False), ("won", None, False)])
def test_stopped_on_win(status, reason, expected):
    # mutation: checking status alone makes a budget-ended won job non-resumable
    st = JobState.fresh(Spend(started_at=0.0))
    st.status, st.stop_reason = status, reason
    assert stopped_on_win(st) is expected
```


- [ ] **Step 2: Run them, confirm they fail**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_state.py`
Expected: FAIL (ImportError on `shipped` / `stopped_on_win` / `WIN_STOP_REASON`).

- [ ] **Step 3: Implement the fields and helpers in `talos/state.py`**

Add `"confirmed_best"` to `to_dict` / `from_dict` next to `"best"`, using `d.get("confirmed_best")`.

- [ ] **Step 4: Run them, confirm they pass; run the whole file**

Run: same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add talos/state.py tests/test_state.py
git commit -m "state: stop_on_win on the job, confirmed_best on the state"
```

---

### Task 2: Loop keeps researching after a pass

**Files:**
- Modify: `talos/loop.py` (`_confirm`, `run`)
- Modify: `tests/test_loop.py` (helper `spec()`, the existing first-pass test, new tests)
- Modify: `docs/architecture.md` (flowchart around lines 33–52, and the sentence at line 138 if it still holds)

**Interfaces:**
- Consumes: `WIN_STOP_REASON`, `JobSpec.stop_on_win`, `JobState.confirmed_best` (Task 1)
- Produces: on a pass that clears the confirmed candidate (rule in Global Constraints), `state.confirmed_best` = that `Candidate` (with `holdout` set) and `runs/<job>/confirmed/` = its files, written with the existing `Loop._write_files`. Every pass appends to `state.confirmed`. Event `confirmed` (payload `holdout=<bundle delta dict>`, same as `won`, plus `shipped=<confirmed_best.iteration>` after the pass and `replaced=<bool>`, whether this pass became the confirmed candidate) when the run continues. At `BudgetExhausted`: `status = "won" if state.confirmed_best else "exhausted"` and `stop_reason = e.dimension`.

- [ ] **Step 1: Keep the existing suite on the opt-in path**

In `tests/test_loop.py::spec`, add a keyword `stop_on_win=True` and pass it to `JobSpec`. Existing tests were written for the first-pass stop, so they keep testing it. New tests pass `spec_kw={"stop_on_win": False}` to `make`.

- [ ] **Step 2: Write the failing tests**

```python
def _holdout_only_k(good, below=()):
    """Training: 100 + k - 1, or 99 (under the baseline) for k in `below`. Held-out: beats
    the baseline only when k is in `good`."""
    def scores(challenge, files, ns):
        k = int(re.search(r"let k = (\d+);", files["mod.rs"]).group(1))
        if ns.start >= 1_000_000:
            return [100 + (4 if k in good else 0) for _ in ns.nonces()]
        return [99 if k in below else 100 + k - 1 for _ in ns.nonces()]
    return scores

RUN_ON = {"stop_on_win": False}
THREE = Budget(usd=None, hours=None, iterations=3, compute_usd=None)

def test_a_pass_keeps_researching_until_the_budget_runs_out(tmp_path):
    # Iteration 3 (k=6, scored under the baseline) is no win and below the best: best stays #2.
    # (Any baseline-beating candidate becomes best via scoring.improves and is confirmed.)
    # mutation: leaving status "won" on a pass stops at iteration 1 (spend.iterations == 1)
    # mutation: setting confirmed_best on a false positive makes it iteration 2
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(7, frm=5),
                                          hyp("c"), edit(6, frm=7)],
                               _holdout_only_k({5}, below={6}), budget=THREE, spec_kw=RUN_ON)
    st = loop.run()
    assert st.status == "won" and st.stop_reason == "iterations"
    assert st.spend.iterations == 3
    assert st.confirmed == [1] and st.false_positives == [2]
    assert st.best.iteration == 2 and st.confirmed_best.iteration == 1
    assert st.confirmed_best.holdout is not None
    assert "let k = 5;" in (store.run_dir / "confirmed" / "mod.rs").read_text()
    assert "let k = 7;" in (store.run_dir / "best" / "mod.rs").read_text()
    kinds = [(e["kind"], e.get("iteration")) for e in map(json.loads,
             (tmp_path / "timeline.jsonl").read_text().splitlines())]
    # mutation: emitting "won" for a pass that does not end the run
    assert ("confirmed", 1) in kinds and not any(k == "won" for k, _ in kinds)

def test_a_later_pass_replaces_the_confirmed_candidate(tmp_path):
    # mutation: only filling confirmed_best when it is empty keeps iteration 1
    two = Budget(usd=None, hours=None, iterations=2, compute_usd=None)
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(7, frm=5)],
                               budget=two, spec_kw=RUN_ON)
    st = loop.run()
    assert st.status == "won" and st.confirmed == [1, 2]
    assert st.confirmed_best.iteration == 2
    assert "let k = 7;" in (store.run_dir / "confirmed" / "mod.rs").read_text()

def test_budget_out_without_a_pass_is_exhausted(tmp_path):
    # mutation: setting "won" at budget end without checking confirmed_best
    two = Budget(usd=None, hours=None, iterations=2, compute_usd=None)
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(7, frm=5)],
                               _holdout_only_k(set()), budget=two, spec_kw=RUN_ON)
    st = loop.run()
    assert st.status == "exhausted" and st.stop_reason == "iterations"
    assert st.confirmed_best is None and st.confirmed == []
    assert not (store.run_dir / "confirmed").exists()

def test_a_weaker_later_pass_does_not_replace_the_confirmed_candidate(tmp_path):
    # k=3 after k=7 beats the baseline, so scoring.improves makes it best and it confirms,
    # but its training delta (+2%) does not clear the confirmed +6%.
    # mutation: replacing on every pass (most recent) ships #2
    two = Budget(usd=None, hours=None, iterations=2, compute_usd=None)
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(7), hyp("b"), edit(3, frm=7)],
                               budget=two, spec_kw=RUN_ON)
    st = loop.run()
    assert st.confirmed == [1, 2] and st.best.iteration == 2
    assert st.confirmed_best.iteration == 1
    assert "let k = 7;" in (store.run_dir / "confirmed" / "mod.rs").read_text()
    rows = [e for e in map(json.loads, (tmp_path / "timeline.jsonl").read_text().splitlines())
            if e["kind"] == "confirmed"]
    # mutation: reporting replaced=True for a pass that was kept out of the package
    assert [(e["shipped"], e["replaced"]) for e in rows] == [(1, True), (1, False)]

def test_a_pass_with_a_higher_mean_but_a_worse_track_does_not_replace(tmp_path):
    # k=5: both tracks +4%. k=9: t +12%, u +1%, mean +6.5% but worst +1% < +4% (tolerance 0).
    # mutation: comparing means only (issue #32) ships #2
    def scores(challenge, files, ns):
        k = int(re.search(r"let k = (\d+);", files["mod.rs"]).group(1))
        if k == 9:
            return [112 if ns.track == "t" else 101 for _ in ns.nonces()]
        return [100 + k - 1 for _ in ns.nonces()]
    two = Budget(usd=None, hours=None, iterations=2, compute_usd=None)
    loop, fp, fb, store = make(tmp_path, [hyp("a"), edit(5), hyp("b"), edit(9, frm=5)],
                               scores, budget=two, two_tracks=True, spec_kw=RUN_ON)
    st = loop.run()
    assert st.confirmed == [1, 2] and st.confirmed_best.iteration == 1
```

Also add to the existing `test_win_requires_training_then_holdout_beat` (stop_on_win defaults to True there):

```python
    # mutation: ignoring stop_on_win keeps researching past the first pass
    assert st.spend.iterations == 1 and st.stop_reason == WIN_STOP_REASON
    assert st.confirmed_best.iteration == 1
```

If a FakeProvider script runs short because recall/distill prompts fire inside a 3-iteration window, extend the script or set `thresholds=` as the neighboring tests do. Do not change the assertions.

- [ ] **Step 3: Run them, confirm the new ones fail**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_loop.py -k "keeps_researching or replaces_the_confirmed or without_a_pass or weaker_later_pass or worse_track or win_requires_training"`
Expected: the five new tests FAIL. `test_win_requires_training_then_holdout_beat` FAILS on `confirmed_best`.

- [ ] **Step 4: Implement in `talos/loop.py`**

In `_confirm`'s `if won:` branch: append to `confirmed` and call `_mark_won`. Then, if the pass clears `confirmed_best` (Global Constraints rule; `Bar` and `clears` are already imported in `loop.py`), set `confirmed_best` and write `confirmed/`. Then, if `self.spec.stop_on_win`, keep today's lines (status `won`, `stop_reason = WIN_STOP_REASON`, event `won`). Otherwise set status `researching` and emit event `confirmed` with `holdout=holdout_delta`. Keep the single `self._save()` at the end. In `run()`'s `except BudgetExhausted` handler, choose `won`/`exhausted` from `confirmed_best`. Replace the literal stop-reason string with `WIN_STOP_REASON`.

- [ ] **Step 5: Run the whole loop file, then the whole suite**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -m "not live" -p no:cacheprovider > /tmp/claude-1000/s/634239589162/scratchpad/t2.log 2>&1; tail -15 /tmp/claude-1000/s/634239589162/scratchpad/t2.log`
Expected: all pass. A failure outside `test_loop.py` that comes from the new default (a test that builds its own `JobSpec` and expects the first-pass stop) gets `stop_on_win=True`, not a weaker assertion. List each such test in the commit message.

- [ ] **Step 6: Update `docs/architecture.md`**

Flowchart: a confirmed candidate goes to "keep as confirmed candidate", then back to research. It goes to "Status: won" only with `--stop-on-win`. Budget exhaustion goes to `won` if a candidate was confirmed, else `exhausted`. Re-read the sentence at line 138 and change it only if it is now false.

- [ ] **Step 7: Commit**

```bash
git add talos/loop.py tests/test_loop.py docs/architecture.md   # plus any test files fixed in Step 5
git commit -m "Keep researching after a held-out pass unless --stop-on-win"
```

---

### Task 3: Package ships the confirmed candidate

**Files:**
- Modify: `talos/package.py` (`build_package`, `_readme`)
- Test: `tests/test_package.py`

**Interfaces:**
- Consumes: `shipped(state)` and `JobState.confirmed_best` (Task 1)
- Produces: `build_package(spec, state, store)` writes the shipped candidate's submission, diff, scores, evidence and README. Mechanism: at the top of `build_package`, `view = dataclasses.replace(state, best=shipped(state))`. Pass `view` to every helper that describes the submission (`write_submission`, `_diff`, `scores_sections`, `evidence_draft`, `_readme`, `_won_training`). Pass the real `state` to the report (`_write_report_safely`) and to `lineage.*`, because those show the research tree. `_readme(spec, view, ...)` takes one more keyword, `later_best: Candidate | None`. It is the real `state.best` when that differs from the shipped iteration, else None.

- [ ] **Step 1: Write the failing tests**

Build on the file's `make(tmp_path, status=...)`: its candidate is iteration 3 with held-out rows.

```python
def _with_later_unconfirmed_best(st):
    later = replace(st.best, iteration=5, files={"mod.rs": "fn a() {}\nlet k = 12;\n"},
                    delta={"mean_rel_delta": 0.2}, holdout=None)
    st.confirmed_best, st.best = st.best, later
    st.confirmed, st.false_positives = [3], [5]
    return st

def test_package_ships_the_confirmed_candidate_not_a_later_best(tmp_path):
    # mutation: writing state.best's files ships iteration 5, which failed held-out
    spec, st, store = make(tmp_path)
    st = _with_later_unconfirmed_best(st)
    pkg = build_package(spec, st, store)
    sub = (pkg / "submission" / "mod.rs").read_text()
    assert "let k = 9;" in sub and "let k = 12;" not in sub
    assert "let k = 9;" in (pkg / "diff_vs_baseline.patch").read_text()
    readme = (pkg / "README.md").read_text()
    # mutation: the confirmed check reading state.best calls the shipped code a false positive
    assert "beat the baseline on both the training and the held-out" in readme
    # mutation: dropping the later-best line hides that research moved on (#5)
    assert "#5" in readme and "best/" in readme

def test_package_without_confirmed_best_is_unchanged(tmp_path):
    # mutation: shipping confirmed_best unconditionally crashes or empties an old job's package
    spec, st, store = make(tmp_path)          # confirmed_best None, as in an old state.json
    pkg = build_package(spec, st, store)
    assert "let k = 9;" in (pkg / "submission" / "mod.rs").read_text()
    # mutation: computing later_best as state.best without comparing iterations prints the
    # "research went on" line naming the shipped candidate itself (#3)
    assert "Research went on" not in (pkg / "README.md").read_text()

def test_cancelled_run_with_a_confirmed_candidate_ships_it(tmp_path):
    # mutation: gating the confirmed slot on status == "won"
    spec, st, store = make(tmp_path, status="cancelled")
    st = _with_later_unconfirmed_best(st)
    pkg = build_package(spec, st, store)
    assert "let k = 9;" in (pkg / "submission" / "mod.rs").read_text()
```

For Review Focus item 5, add a tree test modeled on `test_lineage_files_show_the_best_path_and_families`. Use nodes `1 (best=True, parent ROOT)`, `2 (best=True, parent 1)`, `3 (best=True, parent 2)`, with `spec = replace(spec, search="anneal")`, `st.confirmed_best` at iteration 2 and `st.best` at iteration 3, and hypotheses for all three iterations with distinct titles. Call `build_package` and read `pkg / "evidence_draft.md"`, not `evidence_draft` directly: the mutation lives in `build_package`. Assert it lists node 1's and node 2's titles and not node 3's. Mutation: `build_package` passing the real `state` to `evidence_draft` lists node 3.

- [ ] **Step 2: Run them, confirm they fail**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_package.py`
Expected: the new tests FAIL. The unchanged-package test may already pass. That is fine, because it guards the fallback.

- [ ] **Step 3: Implement in `talos/package.py`**

Copy for the later-best line in `_readme` (one paragraph, after the confirmed/false-positive paragraph):
`Research went on after this candidate was confirmed: iteration #{later.iteration} scored {later.delta['mean_rel_delta']:+.3%} on training but was not confirmed on the held-out nonces. Its code is in best/ in the run directory; this package holds the confirmed candidate.`

- [ ] **Step 4: Run the package tests, then the whole suite**

Run: the Task 2 Step 5 command, writing to `t3.log`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add talos/package.py tests/test_package.py
git commit -m "package: ship the most recent confirmed candidate"
```

---

### Task 4: CLI flag, resume, hint and event line

**Files:**
- Modify: `talos/cli.py`: argparser (budget group), `_cmd_run` (refuse with `--resume`), the `cmd_run` `JobSpec(...)` construction, the demo's `JobSpec(...)` (`stop_on_win=True`), `_job_summary` (one line), the event-text function (`kind == "confirmed"`), `execute_job`'s resume block, the end-of-run summary, `_print_submission_hint`
- Modify: `docs/usage.md`, `talos/data/agent_guide.md`, `README.md` (only if the sample output changes)
- Test: `tests/test_cli.py`, `tests/test_guide.py` if it pins guide text

**Interfaces:**
- Consumes: `JobSpec.stop_on_win`, `shipped`, `stopped_on_win`, `WIN_STOP_REASON` (Task 1); the loop behavior (Task 2)
- Produces:
  - `--stop-on-win` (store_true) → `JobSpec.stop_on_win`
  - `--stop-on-win` with `--resume`: stderr `--stop-on-win is fixed when a job starts; it cannot be changed on --resume`, exit 2
  - `_job_summary(..., stop_on_win: bool)` prints `stop:      at the first candidate confirmed on held-out` or `stop:      when the budget runs out`, aligned with the existing summary lines
  - Event text for `confirmed`: `confirmed: {_holdout_text(data)}`, plus `; package keeps #{data['shipped']}` when `data.get("replaced") is False`. `on_event` receives `data` without the iteration (`loop.py::_event`), which is why the payload carries `replaced`. Test: `cli._event_line("confirmed", {"holdout": {"mean_rel_delta": 0.01, "worst_rel_delta": 0.0}, "shipped": 1, "replaced": False}, 200)` ends with `; package keeps #1`, and with `replaced=True` it does not contain `package keeps` (mutation: dropping the suffix, or testing `not data.get("replaced")` so an old event without the key shows it).
  - Resume: `stopped_on_win(state)` → refuse as today (`already won; nothing to resume`, exit 1). A `won` job not stopped on a win is treated exactly like `exhausted`: refused without `--add-*`, with the `ADD_FLAGS[stop_reason]` hint. With `--add-*` it resumes, and `"won"` joins the `stopped` tuple, so the clock shift and the reset to `researching` apply.
  - End-of-run summary: after `Best delta vs baseline`, when `shipped(final)` is not `final.best`, print `Confirmed candidate: #{n} {delta:+.3%} (shipped in the package)`.
  - `_print_submission_hint(state, pkg)`: the "code to submit" message when `shipped(state)` is not None and `shipped(state).iteration in state.confirmed`; otherwise today's caveat. No longer keyed on status.

- [ ] **Step 1: Write the failing tests**

```python
def test_fake_run_uses_the_whole_budget_by_default(tmp_path, monkeypatch, capsys):
    # mutation: the CLI defaulting stop_on_win to True ends at iteration 1
    monkeypatch.chdir(tmp_path); fake_config(tmp_path)
    assert fake_run(monkeypatch) == 0          # --budget-iterations 5; every fake edit passes
    run_dir = next((tmp_path / "runs").glob("*/job.json")).parent
    st = json.loads((run_dir / "state.json").read_text())
    assert st["status"] == "won" and st["stop_reason"] == "iterations"
    assert st["spend"]["iterations"] == 5 and st["confirmed_best"]["iteration"] == 5
    assert "confirmed: held-out" in capsys.readouterr().out

def test_stop_on_win_flag_stops_at_the_first_pass(tmp_path, monkeypatch):
    # mutation: not wiring the flag into JobSpec
    monkeypatch.chdir(tmp_path); fake_config(tmp_path)
    assert fake_run(monkeypatch, extra=["--stop-on-win"]) == 0
    run_dir = next((tmp_path / "runs").glob("*/job.json")).parent
    assert json.loads((run_dir / "job.json").read_text())["stop_on_win"] is True
    st = json.loads((run_dir / "state.json").read_text())
    assert st["spend"]["iterations"] == 1 and st["stop_reason"] == WIN_STOP_REASON

def test_stop_on_win_is_refused_with_resume(tmp_path, monkeypatch, capsys):
    # mutation: accepting it silently suggests the resumed job changed its stop rule
    monkeypatch.chdir(tmp_path); fake_config(tmp_path)
    assert cli.main(["run", "--resume", "x", "--stop-on-win"]) == 2
    assert "--stop-on-win is fixed when a job starts" in capsys.readouterr().err

def test_won_job_that_ran_out_of_budget_continues_with_add(tmp_path, monkeypatch, capsys):
    # mutation: keeping "won" terminal for resume refuses the extension
    monkeypatch.chdir(tmp_path); fake_config(tmp_path)
    assert fake_run(monkeypatch) == 0
    run_dir = next((tmp_path / "runs").glob("*/job.json")).parent
    capsys.readouterr()
    assert cli.main(["run", "--resume", run_dir.name]) == 1
    out = capsys.readouterr().out
    assert "already won; nothing to resume" in out and "--add-iterations" in out
    assert cli.main(["run", "--resume", run_dir.name, "--add-iterations", "2"]) == 0
    st = json.loads((run_dir / "state.json").read_text())
    assert st["spend"]["iterations"] == 7 and st["status"] == "won"
    assert st["budget_extensions"][0]["previous_status"] == "won"
```

Update existing tests:
- `test_resume_of_finished_job_and_of_missing_job`: run it with `extra=["--stop-on-win"]` so it still covers the non-resumable win. Add `assert "--add-iterations" not in out` (mutation: offering an extension for a job stopped on a win).
- `test_unconfirmed_candidate_gets_a_caveat_not_the_submit_hint`: the `SimpleNamespace` now needs `best`, `confirmed_best=None` and `confirmed=[]`. Add a case: `status="cancelled"`, with `confirmed_best` at iteration 1 and `confirmed=[1]`, prints the "code to submit" line (mutation: keying the hint on status).
- `test_fake_run_end_to_end_wins_and_packages` and any other test that asserts the first-pass stop: add `--stop-on-win` to the argv, or keep the test on the default if its assertions hold for a 5-iteration run. Decide per test by what it is about, and never by loosening an assertion.

- [ ] **Step 2: Run them, confirm they fail**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_cli.py`
Expected: the new tests FAIL (unknown argument `--stop-on-win`, iterations == 1, and so on).

- [ ] **Step 3: Implement in `talos/cli.py`**

Help text for the flag: `stop at the first candidate confirmed on held-out nonces instead of using the whole budget`.

- [ ] **Step 4: Update the docs**

- `docs/usage.md`: the flag (next to the budget flags); line 156, which becomes "a `won` job stopped by `--stop-on-win` cannot be continued; one that ran out of budget continues with `--add-*`"; line 163 (the package holds the most recent confirmed candidate); line 439 (exit codes unchanged; say `won` means at least one candidate was confirmed); the sample log at line 89 (`#1 confirmed: ...` for a default run).
- `talos/data/agent_guide.md`: lines 131, 159, 174, 188, 196, which carry the same meaning changes. If `tests/test_guide.py` pins any changed sentence, update the pin to the new wording.
- `README.md` line 94: leave it if the sample run still ends `Status: won (...)`, and update the reason text if the sample is a default run.
- Before committing, run `grep -rn -w "won" docs talos/data README.md`. Each hit must be either still true or updated.

- [ ] **Step 5: Run the whole suite and `make check`**

Run: `make check PYTHON=/home/fibonadithya/TIG/Talos/.venv/bin/python > /tmp/claude-1000/s/634239589162/scratchpad/t4.log 2>&1; tail -20 /tmp/claude-1000/s/634239589162/scratchpad/t4.log`
Expected: ruff clean, all tests pass, agentify check passes.

- [ ] **Step 6: Commit**

```bash
git add talos/cli.py tests/test_cli.py docs/usage.md talos/data/agent_guide.md   # plus README.md / tests/test_guide.py if changed
git commit -m "cli: --stop-on-win; a won job that ran out of budget can be continued"
```

---

### Task 5: Report and inspect show the confirmed candidate

**Files:**
- Modify: `talos/report.py` (`holdout_points`, the summary block that builds `best_text`/`held`)
- Modify: `talos/inspect_run.py` (`job_detail`, the text renderer that prints `best:`)
- Modify: `docs/json-output.md`
- Test: `tests/test_report.py`, `tests/test_inspect_run.py`

**Interfaces:**
- Consumes: `JobState.confirmed_best` (Task 1); event kind `confirmed` (Task 2)
- Produces:
  - `holdout_points(timeline)` accepts kinds `won`, `confirmed`, `false_positive`
  - `job_detail(run, now)["confirmed_best"]`: `None` when unset, else `{"iteration": int, "title": str, "mean_rel_delta": float | None, "holdout_mean_rel_delta": float | None}`
  - Text view: after the `best:` line, when `confirmed_best` is set and its iteration differs from best's: `confirmed: #{n} {training pct} training, held-out {pct}: {title}`
  - Report summary: when `confirmed_best` is set and differs from `best`, one more row, `Confirmed candidate (shipped): #{n} (held-out {pct})`, next to the existing best row

- [ ] **Step 1: Write the failing tests**

```python
def test_holdout_points_include_confirmed_events():
    # mutation: leaving "confirmed" out drops every mid-run pass from the chart
    rows = [{"kind": "confirmed", "iteration": 3, "holdout": {"mean_rel_delta": 0.01}},
            {"kind": "false_positive", "iteration": 5, "holdout": {"mean_rel_delta": -0.02}}]
    assert holdout_points(rows) == {3: 0.01, 5: -0.02}
```

In `tests/test_inspect_run.py`, use that file's existing Run/state builder:
- `test_job_detail_reports_the_confirmed_candidate`: `confirmed_best` at iteration 2 and `best` at iteration 4, with a timeline `confirmed` event for 2. Assert `d["confirmed_best"] == {"iteration": 2, "title": ..., "mean_rel_delta": ..., "holdout_mean_rel_delta": 0.01}`, and that the text render contains `confirmed: #2`. Mutation: reading `state.best` for the field.
- `test_job_detail_confirmed_best_is_none_when_unset`: assert `d["confirmed_best"] is None`, and that `"confirmed: #"` is absent from the text. Mutation: emitting the key only when set breaks the JSON contract.

In `tests/test_report.py`: `spec, st, store = make_run(tmp_path, _scored(3))` (`tests/run_fixture.py`), set `st.best`/`st.confirmed_best` as below, then `_render(spec, st, store)`. A state with `confirmed_best` at iteration 2 and `best` at iteration 3 renders `Confirmed candidate (shipped): #2`. With `confirmed_best` unset, that text is absent.

- [ ] **Step 2: Run them, confirm they fail**

Run: `PYTHONDONTWRITEBYTECODE=1 /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_report.py tests/test_inspect_run.py`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

Update `holdout_points`'s docstring together with the kinds tuple.

- [ ] **Step 4: Update `docs/json-output.md`**

Add a `confirmed_best` row to the job-detail table (type `object or null`, with the four keys), add `confirmed` to the event-kind examples at line 96, and say `won` is reached at budget end when a candidate was confirmed, or at the first pass with `--stop-on-win`.

- [ ] **Step 5: Run `make check`**

Run: the Task 4 Step 5 command, writing to `t5.log`. Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add talos/report.py talos/inspect_run.py tests/test_report.py tests/test_inspect_run.py docs/json-output.md
git commit -m "report, inspect: show the confirmed candidate beside the current best"
```

---

### Task 6: Mutation check and hand-off

- [ ] **Step 1: Mutation-check the new tests**

For each mutation named in a new test's comment, apply it by hand, run that test with an isolated bytecode cache, confirm it FAILS, then restore with `git checkout -- <file>`:
`PYTHONPYCACHEPREFIX=$(mktemp -d) /home/fibonadithya/TIG/Talos/.venv/bin/python -m pytest -q -p no:cacheprovider <test id>`
Record a table, `| test | mutation | result |`. Any mutation that survives means a test that guards nothing: fix the test and re-run.

- [ ] **Step 2: Final full run**

Run: `make check PYTHON=/home/fibonadithya/TIG/Talos/.venv/bin/python > /tmp/claude-1000/s/634239589162/scratchpad/final.log 2>&1; tail -5 /tmp/claude-1000/s/634239589162/scratchpad/final.log`
Expected: clean. Report the test count against the Task 0 count.

- [ ] **Step 3: Stop before pushing**

Pushing and opening a PR need the user's go-ahead. Report the branch, the commit list (`git log --oneline origin/main..HEAD`), the test-count delta and the mutation table.
