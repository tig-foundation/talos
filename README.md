# Talos

> **AI agents:** this README is written for people. Follow the
> [agent guide](https://github.com/FibonAdithya/talos/blob/main/talos/data/agent_guide.md)
> instead; it covers installing, spending rules, and starting, watching and stopping a job.
> Once Talos is installed, `talos guide` prints it.
>
> To have a coding agent run Talos for you, tell it: "Run `talos guide` and follow it."

Single-user autoresearch for [TIG](https://tig.foundation). You pick a TIG challenge and
describe what to explore. An LLM then repeatedly edits the current top mainnet algorithm for
that challenge, and Talos compiles and scores each candidate with TIG's own `tig-runtime` and
`tig-verifier`, on your own Modal or C3 account or in Docker on your own machine. When the job
stops, Talos writes the best candidate to a local package that is ready to submit.

Talos never submits to TIG for you. LLM-authored code runs only inside a container, except in
opt-in [agentic codex](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#agentic-mode)
mode. On the `local` backend that container runs on your machine with networking off,
capabilities dropped, and CPU and memory limits.

## How it works

`talos run` measures the current top-adoption mainnet algorithm once as the baseline. Then,
until the budget runs out, it asks the LLM for an edit, compiles it on the compute backend,
and scores it on training nonces. A candidate that becomes the new best and beats the baseline
on training is scored again on held-out nonces, and wins only if it still beats the baseline
there. With `--stop-on-win` the job stops at the first win instead of running to the end of
its budget. Baseline and candidates run on the same nonces, fuel and hardware class, and the
LLM never sees the `rand_hash` that seeds the nonces. The package holds the candidate that
won, or the best candidate if none did.

[docs/architecture.md](https://github.com/FibonAdithya/talos/blob/main/docs/architecture.md)
has the full flowchart and the guards.

## Install

You need Linux, macOS or Windows and [uv](https://docs.astral.sh/uv/). You do not need Rust or
CUDA locally, because compiling and scoring happen on the compute backend.

```bash
uv tool install --python 3.12 'talos-tig[modal,anthropic]'
talos --version
```

The extras are `modal` (the Modal backend) and `anthropic` (the `anthropic` provider). The
`c3` and `local` backends and the other providers need none. Name every extra you use in one
command, because reinstalling with a shorter list removes the extras you leave out. A command
that needs a missing extra stops and prints the install command.

To install the current `main` instead of the latest release:

```bash
uv tool install --python 3.12 'talos-tig[modal,anthropic] @ git+https://github.com/FibonAdithya/talos'
```

`pip install 'talos-tig[modal,anthropic]'` in a virtual environment with Python 3.10 or newer
should also work. On Windows, see
[docs/windows.md](https://github.com/FibonAdithya/talos/blob/main/docs/windows.md).

### Workspace

Talos keeps `talos.config.json`, `.talos/secrets.json` and `runs/` in one workspace
directory. That is the directory given by `talos --workspace DIR <command>` or
`TALOS_WORKSPACE`, else the nearest directory at or above the current one that holds
`talos.config.json`, else `~/.talos/workspace`. `talos setup` prints `Workspace: <path>`. In a
clone of this repo, `talos --workspace . setup` keeps everything in the clone. See
[Workspace](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#workspace).

### Upgrading

Upgrade with `uv tool upgrade talos-tig`, which should keep the extras you installed. If you use Modal, run
`talos deploy` afterwards: each new version needs a redeploy, and until then `talos run`
pauses before spending and `talos doctor` fails. If a command still reports a missing extra,
reinstall naming every extra you use, as under Install.

## Try it with no accounts

`talos demo` runs a scripted job end to end with no config file, no network, no credentials
and no spend. It uses the real research loop with a scripted LLM and an in-process stand-in
for the compute backend.

```bash
talos demo
```

It takes a few seconds (`--delay 0` removes the pause after each line) and prints the same
event stream a real run does: a compile failure and its fix, two iterations with no gain, a
false positive (a candidate that wins on training and loses on the held-out nonces) and a
win. It ends with:

```
Status: won (beat baseline on training and held-out nonces)
Best delta vs baseline: +4.000%
LLM spend: $0.00   Compute spend (estimated): $0.00
Package: .../runs/demo-<timestamp>-knapsack/package
You can find the code to submit at .../runs/demo-<timestamp>-knapsack/package/submission, fill out the template README.md to make it ready to submit to The Innovation Game!
```

followed by a guide to the files in the package. The demo writes to
`runs/demo-<timestamp>-<challenge>/` in the workspace; delete that folder if you do not want
`talos status` to list it.

## Pick a compute backend

| Backend | What you need before setup | Time and cost per iteration |
|---|---|---|
| `modal` (default) | A [Modal](https://modal.com) account (the free tier works) and an API token from modal.com/settings/tokens. | Billed by container seconds, with no fixed per-job overhead. |
| `c3` | Credit on a [C3](https://cthree.cloud) account (`c3 topup`), and either a C3 API key (`c3 apikey create`) or the `c3` CLI logged in with `c3 login`. The CLI must be recent: C3 refuses an old one and names the minimum, which was 0.34.16 in December 2026. Check yours with `c3 version`. | About 12 minutes of fixed overhead before the first nonce is scored, plus the nonces. One knapsack baseline on 4 nonces cost about £0.02. |
| `local` | Docker running on this machine. The first run per challenge pulls a 13 GB image. GPU challenges need the NVIDIA container toolkit and have not been tested on this backend yet. | Free. About 3 minutes for one knapsack build and 4 nonces on a 16-core machine. The first run per challenge also takes about 90 seconds of setup after the image is pulled. |

Timings and details per backend are in
[docs/compute-backends.md](https://github.com/FibonAdithya/talos/blob/main/docs/compute-backends.md).

## Pick an LLM provider

| Provider | Credential | Environment variable used if `.talos/secrets.json` has no key | Default model |
|---|---|---|---|
| `anthropic` | API key | `ANTHROPIC_API_KEY` | `claude-opus-5` |
| `openai` | API key | `OPENAI_API_KEY` | `gpt-5` |
| `google` | API key | `GEMINI_API_KEY` | `gemini-2.5-pro` |
| `openrouter` | API key | `OPENROUTER_API_KEY` | `anthropic/claude-opus-5` |
| `custom` | API key and base URL of an OpenAI-compatible endpoint | `TALOS_CUSTOM_API_KEY` | none |
| `claude-cli` | A logged-in `claude` CLI on `PATH` | none | `claude-opus-5` |
| `codex-cli` | A logged-in `codex` CLI on `PATH` | none | the first model `codex debug models` lists |

Only the CLI providers support
[agentic mode](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#agentic-mode).
They bill through your CLI subscription rather than per API call, so `talos run` asks them for
an iteration budget instead of a dollar budget.

## Set up and check

```bash
talos setup
talos doctor
```

`talos setup` asks for the backend, provider, model and credentials, and checks each one (on
Modal it also deploys the benchmark app to your account). Only then does it write
`talos.config.json` and `.talos/secrets.json` in the workspace. Run it again to change
provider, model or backend. Every prompt and check is listed under
[`talos setup`](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#talos-setup).

`talos doctor` spends no compute, but it makes one small LLM test call. It checks the config,
the LLM credential, the backend, mainnet and the dev images, and says what to fix for each
failure. Then run `talos doctor --full` once: it compiles and scores one real mainnet
algorithm on your backend, after showing the estimated cost and asking `Spend this?` (default
no). For knapsack on C3 it costs about £0.02 and takes about 12 minutes. See
[`talos doctor`](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#talos-doctor).

## Your first real run

```bash
talos run --challenge knapsack \
  --direction "Try a tighter upper bound in the branch-and-bound pruning" \
  --budget-usd 20 --budget-hours 4 --budget-compute-usd 10 --yes
```

`talos run` with no flags asks for each answer instead. It prints a job summary before it
spends anything. Press `Ctrl-C` once to stop: Talos packages the confirmed candidate if there
is one, else the best candidate so far, and `talos run --resume <job_id>` continues the job
later. `talos status` lists your jobs.

Most jobs end `exhausted`, which means a budget ran out and no candidate beat the baseline on
both training and held-out nonces. The package of an `exhausted` job is not a candidate to
submit, and `talos run --resume <job_id> --add-iterations N` (or another `--add-*` flag)
continues it with more budget. A job that confirmed a candidate ends `won`.

When the job stops, open `runs/<job_id>/package/report.html` in a browser to see how the
search went (see
[Where results land](https://github.com/FibonAdithya/talos#where-results-land)). Watching,
stopping, resuming and submitting are covered in
[Running a job](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#running-a-job).

## Challenges

"Tested" means at least one Talos job got past its baseline on some backend. `talos run`
warns before it starts a job on a challenge that is not tested.

| Challenge | Hardware | Status |
|---|---|---|
| `knapsack` | CPU | tested |
| `energy_arbitrage` | CPU | tested |
| `job_scheduling` | CPU | tested |
| `hypergraph` | GPU | tested |
| `satisfiability` | CPU | untested |
| `vehicle_routing` | CPU | untested |
| `vector_search` | GPU | untested |
| `neuralnet_optimizer` | GPU | untested |

## Where results land

Each job writes to `runs/<job_id>/` in the workspace. When it stops, `runs/<job_id>/package/`
holds the hand-back package:

- The `submission` folder: the code to submit. You submit it yourself.
- `README.md`: the submission steps.
- `scores.md`: per-nonce scores.
- `hypotheses.md`: every attempt and its outcome.
- `report.html`: the search on one page.

`report.html` plots every iteration's training score against the baseline, with a line from
each candidate to the candidate it was edited from. Selecting a candidate shows its diff
against that parent. Below the plot are the best candidate's per-track scores against the
baseline, its diff and the hypothesis log. The file loads nothing from the network, and
`talos report <job_id>` writes it again from the run directory. The full layout is in
[Where results land](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md#where-results-land).

## Documentation

- [docs/usage.md](https://github.com/FibonAdithya/talos/blob/main/docs/usage.md): every command and flag, agentic mode, results and budget.
- [docs/troubleshooting.md](https://github.com/FibonAdithya/talos/blob/main/docs/troubleshooting.md): known failures, by the message Talos prints.
- [docs/windows.md](https://github.com/FibonAdithya/talos/blob/main/docs/windows.md): installing and running on Windows.
- [docs/maintainers.md](https://github.com/FibonAdithya/talos/blob/main/docs/maintainers.md): development, live smoke tests, dev image upgrades.
- [docs/architecture.md](https://github.com/FibonAdithya/talos/blob/main/docs/architecture.md): the research loop, its guards and the agentic sandbox.
- [docs/compute-backends.md](https://github.com/FibonAdithya/talos/blob/main/docs/compute-backends.md): how Modal, C3 and local Docker are used, with timings.
- [docs/json-output.md](https://github.com/FibonAdithya/talos/blob/main/docs/json-output.md): the JSON schema of `talos status --json` and `talos show --json`.

## Licence

GPLv3 (see `LICENSE`). `talos/search_replace.py` is taken from
[tig-foundation/prometheus-swarm](https://github.com/tig-foundation/prometheus-swarm)
(its file scripts/search_replace.py), also GPLv3. The sandbox settings in `talos/agentic.py`
follow the design of Prometheus's `_build_sandbox_settings` without copying its code.
