# Handoff: is the LLM the problem? Run the comparison on the office RTX 5090

Written 2026-12-03 on the home PC (RTX 4060 Ti 16 GB) for a Claude session on the office PC
(RTX 5090 32 GB). Branch: `feat/human-receptionist`. Read this whole file before doing anything.

## The job, in one paragraph

The founder is unhappy with how SHEFA's calls go and asked: **is the LLM (gemma2-9b) the failure
point, or is it our prompt and code?** Answer it with numbers. If the model is confirmed as the
gap, the next step is preparing an LLM fine-tune, **not before**. On the home card only
gemma2-9b fit, and no paid API is allowed, so there is still no strong-model arm. The 5090 is
for that arm: the same 26 replays through the same code, with gemma2-9b against bigger local
models, three runs each.

## Where things stand

- **Branch:** `feat/human-receptionist`, about 30 commits on `main`, ending
  "replays: two closing yeses on five booking scripts…". It is not deployed: the founder must
  listen first (`shefa lab listen`).
- **What it is:** the model leads the call (the brain: `src/shefa/brain/`):
  - the router (an LLM call) picks a tool;
  - arguments come from the call state (`brain/state.py`);
  - `brain/tools.py` resolves the call and `brain/actions.py` runs it;
  - the model phrases the reply;
  - `brain/check.py` checks every sentence against the directory and tool results.
  - The spec is `docs/superpowers/specs/2026-11-28-shefa-human-receptionist-design.md`, and the
    plan, with an "As built" section, is `docs/superpowers/plans/2026-11-28-shefa-human-receptionist.md`.
- **Code fixes so far:**
  - booking offers free times by department, or by tied departments, or across all doctors on
    "anyone", starting from the earliest day;
  - the caller's pick, or a yes to SHEFA's line, takes a listed slot;
  - parser fixes: একটা, names, surnames, টাকা/টিকা, the দিন go-ahead, ছটা;
  - false positives in the check were fixed;
  - a volunteered phone number is kept;
  - the router can't cancel or reschedule mid-booking.
  - `test_a_whole_booking_with_ideal_replies_books_in_the_clinic` books end to end on the real
    store, so **with good model replies the code path books**.
- **gemma2-9b, 26 replays, final code, 3 runs:** 12/25 (48%), 12/26 (46%) and 7/26 (27%) bad
  calls. **0 of 6 bookings** in every run. The variance is high, so one run proves nothing.
- **What the traces blame:**
  - gemma: it states times without offering one as a question, ignores "offer just the first",
    says আজ for tomorrow, puts doctors in the wrong department, uses informal তুমি, and gives an
    unasked AI disclosure;
  - the router (also gemma): it takes SHEFA's words as the caller's.
- **The baseline is not measured yet.** The pre-fix code (commit `c427440`) was never measured
  cleanly with the updated scripts: those runs died when another GPU process started.
- **Not confirmed yet:** that a stronger model fixes it. That is this job.

## Setup on the office PC

```bash
git fetch origin && git switch feat/human-receptionist    # or a worktree: see "Rules"
uv sync                                                   # the app's .venv
uv venv .venv-vllm --python 3.12 && VIRTUAL_ENV=.venv-vllm UV_HTTP_TIMEOUT=900 uv pip install vllm
nvidia-smi                                                # see what else is on the card first
```

- The 5090 is Blackwell (sm_120), so it needs a recent vLLM and PyTorch build with CUDA 12.8 or
  newer. If the wheel refuses the card, upgrade vLLM before debugging anything else.
- `configs/local.yaml` is per machine and never committed. The comparison script does not need
  it, because it points the pipeline at a server URL directly.
- The knowledge base looks for an embedding model and falls back to word search when it is
  missing (the home runs used word search). Either way is fine, as long as **every arm runs with
  the same setting**.

## Serving a model (one at a time on the card)

Every arm uses vLLM's OpenAI server, so the router keeps vLLM's structured output exactly as in
production. `VLLM_USE_FLASHINFER_SAMPLER=0` matches what production measured
(`shefa.cli.vllm_environment`).

```bash
# Arm A, the baseline: production's model and template
VLLM_USE_FLASHINFER_SAMPLER=0 .venv-vllm/bin/python -m vllm.entrypoints.openai.api_server \
  --model hugging-quants/gemma-2-9b-it-AWQ-INT4 --served-model-name shefa-llm --port 8001 \
  --chat-template configs/chat_templates/gemma2.jinja --max-model-len 4096 \
  --gpu-memory-utilization 0.85 --enable-prefix-caching
# Then a candidate, e.g. Qwen 3.8 27B in 4-bit (thinking is on by default: run_arm --no-thinking)
VLLM_USE_FLASHINFER_SAMPLER=0 .venv-vllm/bin/python -m vllm.entrypoints.openai.api_server \
  --model <a Qwen3.8-27B AWQ/INT4 repo> --served-model-name shefa-llm --port 8001 \
  --max-model-len 8192 --gpu-memory-utilization 0.90 --enable-prefix-caching
```

**Candidates** (verify each on Hugging Face first, because none of these were run yet):

- **Qwen 3.8 27B.** The only open sizes are 27B dense (vision-language) and 2.4T. A 4-bit build
  is about 15–17 GB, so it fits 32 GB with room for the cache. Community AWQ-INT4 repos exist but
  are unchecked. FP8 (about 27 GB of weights) is likely too tight.
- **The largest Gemma 4 that fits.** Gemma 4 12B (QAT q4) and E4B are known. Check whether a
  bigger Gemma 4 exists and fits in 4-bit.
- **Optional:** `qwen3:14b` led an older 26-case ranking but was never run on the full set
  (`docs/research/2026-11-25-local-model-bakeoff.md`).

Gemma-family models refuse a system message: give them `--chat-template
configs/chat_templates/gemma2.jinja`, or the template that model needs. Qwen takes system messages
as is.

## Running and scoring

```bash
.venv/bin/python scripts/lab_compare/run_arm.py "$PWD" runs/A1 A1 url shefa-llm \
    --base-url http://localhost:8001/v1                         # repeat as A2, A3
.venv/bin/python scripts/lab_compare/run_arm.py "$PWD" runs/Q1 Q1 url shefa-llm \
    --base-url http://localhost:8001/v1 --no-thinking           # Qwen 3.x arms
.venv/bin/python scripts/lab_compare/score.py runs/A1 runs/Q1   # same calls, side by side
```

- **What `run_arm.py` does:** it replays `configs/lab/human-replays.yaml` (26 calls, text only)
  through `VoicePipeline.handle_text`, the same path live calls take, against a throwaway copy
  of the fictional শেফা ক্লিনিক. It never opens `data/shefa.db`.
- **What it writes:** `OUT/arm.json`, which holds every reply, the brain's trace, every tool call
  with its result, and every sentence the check refused, plus the listen transcripts `NN-slug.md`.
- **How long it takes:** about 15–25 minutes per arm on the 4060 Ti.
- **What `score.py` reports:** bad calls (any of: the failure line, a stock phrase, a re-ask,
  English on a Bangla call, informal speech, an unasked AI disclosure, a loop, a missed booking,
  no 999 on an emergency, medicine advice), sentences the check refused, and bookings done out
  of 6. A call broken in any arm is left out of every arm. This is a screen, not a verdict: only
  the founder's listening is final.
- **A fair run:**
  - the same commit for every arm;
  - nothing else on the GPU;
  - three runs per arm;
  - report each run's numbers, not just the best.

### What counts as an answer

- **The model gap is confirmed** if a candidate's worst run beats gemma2-9b's best run on bad
  calls, **and** it completes bookings (gemma: 0/6). Then:
  - read the candidate's failures: what's left is our code;
  - write up a fine-tune plan (`docs/fine-tuning-plan.md` has the earlier one; train on transcripts
    from the strong model's good calls);
  - tell the founder the numbers and whether switching to the bigger model is the cheaper answer.
- **If the strong model also books 0/6 or stays near 30–45% bad,** the problem is still the
  system. Read its traces (`arm.json` → `trace`, `resolves`, `refused`) to find where it breaks,
  fix that with a test first, and rerun.
- **Optional extra:** rerun the pre-fix code `c427440` with gemma, in a worktree with the current
  `configs/lab/human-replays.yaml` copied in, to measure how much the code fixes alone moved.

## Rules the founder set (follow them on this machine too)

- **Never** read or print `.env`, credentials or `configs/local.yaml`. No paid API keys, ever.
- **Never push** without the founder's say-so. Commit locally. No sudo.
- Never `pkill -f`: kill by pid or port.
- Don't change the model or engine defaults in `configs/default.yaml` without asking.
- **Never** open the stores outside tests, and never write `data/shefa.db`.
- If this office PC runs a live SHEFA (collector or vLLM), don't start, stop or restart it
  without asking. Check `nvidia-smi` before using the GPU, and ask before stopping anything you
  didn't start.
- If this checkout is the one a live service runs from, don't `git checkout` or `stash` in it:
  use a worktree (`git worktree add ../wt-human feat/human-receptionist`).
- Run `ruff format` only on new files, never on whole old ones.
- Honest numbers: report every run and say what was skipped.
- **Style:** the founder wants one recommendation, then action. Work through the whole list
  without stopping to ask about small choices.
- `tests/unit/test_clinic_loader.py::test_reimport_restates_schedule_and_keeps_appointments`
  fails at some times of day. It did before this branch too. Don't chase it.

## Also on this branch

- `brand/logo/`: logo concepts. The founder is choosing among the Front-desk A variants (the
  letter A as a receptionist wearing a headset, "Apex" recommended). Rebuild them with
  `uv run --no-project --with fonttools python brand/logo/build4.py`. They are not part of this
  job.
