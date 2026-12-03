"""One arm of the LLM comparison: the replays in configs/lab/human-replays.yaml, text only, through
the product's own pipeline (brain, router, check, executor) with the LLM swapped. Writes
OUT/arm.json (every reply, the brain's trace, each tool call and each refused sentence) and the
`shefa lab listen` transcripts. Score with scripts/lab_compare/score.py.

usage: run_arm.py REPO OUT ARM PROVIDER MODEL [--base-url URL] [--no-thinking] [--rpm N]
                  [--skip SLUG,...] [--prompts DIR] [--reasoning low|medium|high]
PROVIDER:
  local       the model configs/ point at (no MODEL override; pass any word as MODEL)
  url         any OpenAI-compatible server, e.g. vLLM: --base-url http://localhost:8001/v1 and
              MODEL = its --served-model-name. --no-thinking for Qwen3.x (thinking is on by default)
  gemini | openrouter   hosted; the key is read from ~/.config/shefa-eval/<name>.key, never printed

See docs/handoff/2026-12-03-llm-comparison-on-the-5090.md.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("worktree")
ap.add_argument("out")
ap.add_argument("arm")
ap.add_argument("provider")
ap.add_argument("model")
ap.add_argument("--rpm", type=float, default=0)
ap.add_argument("--skip", default="")
ap.add_argument("--prompts", default="")
ap.add_argument("--reasoning", default="")
ap.add_argument("--base-url", default="")
ap.add_argument("--no-thinking", action="store_true")
a = ap.parse_args()
sys.path.insert(0, a.worktree + "/src")
os.chdir(a.worktree)

from shefa.models.llm.openai_compatible_llm import OpenAICompatibleLLM  # noqa: E402

BASES = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini.key"),
    "openrouter": ("https://openrouter.ai/api/v1", "openrouter.key"),
}


class Hosted(OpenAICompatibleLLM):
    """Throttled, retried on 429/5xx, and with no null `tools` field (hosted APIs refuse it)."""

    def __init__(self, *args, rpm=0.0, **kw):
        super().__init__(*args, **kw)
        self._gap = 60.0 / rpm if rpm else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()
        self.requests = 0
        raw = self._client.chat.completions.create

        async def create(**kw):  # every path (plain, stream, events) goes through here
            return await self._retry(raw, **kw)

        self._client.chat.completions.create = create

    def _request(self, messages, converted, overrides):
        r = super()._request(messages, converted, overrides)
        if r.get("tools") is None:
            r.pop("tools", None)
        extra = dict(r.get("extra_body") or {})
        rule = extra.pop("structured_outputs", None)
        if rule is not None:  # vLLM-only constraint: said in words instead, same format
            r["messages"] = [
                *r["messages"],
                {
                    "role": "system",
                    "content": "Answer with exactly one line of JSON matching this regular "
                    "expression, and nothing else (no code fence): " + rule.get("regex", ""),
                },
            ]
        if extra:
            r["extra_body"] = extra
        else:
            r.pop("extra_body", None)
        return r

    async def _wait(self):
        async with self._lock:
            now = time.monotonic()
            if now < self._next:
                await asyncio.sleep(self._next - now)
            self._next = time.monotonic() + self._gap

    async def _retry(self, fn, *args, **kw):
        for attempt in range(8):
            await self._wait()
            self.requests += 1
            try:
                return await fn(*args, **kw)
            except Exception as e:  # noqa: BLE001
                code = getattr(e, "status_code", None)
                if code in (429, 500, 502, 503, 504) and attempt < 7:
                    await asyncio.sleep(min(60, 5 * 2**attempt))
                    continue
                raise


async def main():
    import tempfile

    from shefa.clinic import default as clinic_default
    from shefa.clinic.loader import import_directory_file
    from shefa.clinic.store import ClinicStore, clinic_today
    from shefa.collector.live import SANDBOX_CLINIC, use_sandbox_facilities
    from shefa.lab import listen
    from shefa.lab.scoring import isolate
    from shefa.models.registry import registry
    from shefa.pipeline.voice_pipeline import VoicePipeline
    from shefa.session.manager import SessionManager

    if a.prompts:  # arm C: the brain's prompt files from another folder (missing ones kept)
        import shutil

        import shefa.brain.config as bc

        merged = Path(a.out) / "prompts"
        merged.mkdir(parents=True, exist_ok=True)
        for name in bc._PROMPTS:
            alt = Path(a.prompts) / f"{name}.md"
            shutil.copy(
                alt if alt.exists() else bc.PROMPT_DIR / f"{name}.md", merged / f"{name}.md"
            )
        bc.PROMPT_DIR = merged

    from shefa.config.settings import settings

    # Intelligence first: hosted latency must not count as a failure, in any arm.
    settings.brain.router_timeout_s = 120.0
    settings.pipeline.turn_deadline_s = 400.0
    import shefa.brain.actions as brain_actions

    tool_log = []
    _resolve = brain_actions.resolve

    def logged_resolve(call, session, state, *, today):
        r = _resolve(call, session, state, today=today)
        tool_log.append(
            {
                "sid": session.call_sid,
                "tool": call.name,
                "args": dict(call.args),
                "booking": dict(state.booking),
                "result": repr(r)[:400],
            }
        )
        return r

    brain_actions.resolve = logged_resolve
    import shefa.brain.engine as brain_engine

    refused = []
    _check = brain_engine.check_sentence

    def logged_check(text, grounds, **kw):
        v = _check(text, grounds, **kw)
        if not v.ok:
            refused.append({"text": text, "kind": v.kind, "reason": v.reason})
        return v

    brain_engine.check_sentence = logged_check
    skip = set(filter(None, a.skip.split(",")))
    replays = [r for r in listen.load_replays() if r.slug not in skip]
    llm = None
    if a.provider == "url":
        extra = {"chat_template_kwargs": {"enable_thinking": False}} if a.no_thinking else None
        llm = OpenAICompatibleLLM(
            base_url=a.base_url,
            model=a.model,
            timeout_s=120.0,
            temperature=0.3,
            max_tokens=512,
            extra_body=extra,
        )
    elif a.provider != "local":
        base, keyfile = BASES[a.provider]
        key = (Path.home() / ".config/shefa-eval" / keyfile).read_text().strip()
        extra = {"reasoning_effort": a.reasoning} if a.reasoning else None
        llm = Hosted(
            base_url=base,
            model=a.model,
            api_key=key,
            timeout_s=120.0,
            temperature=0.3,
            max_tokens=512,
            rpm=a.rpm,
            extra_body=extra,
        )

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    use_sandbox_facilities()
    rows = []
    with tempfile.TemporaryDirectory(prefix="shefa-arm-") as work:
        undo = isolate(Path(work), "agent")
        previous = clinic_default._store
        store = ClinicStore(Path(work) / "clinic.db")
        import_directory_file(store, SANDBOX_CLINIC)
        store.set_setting("name_bn", "শেফা ক্লিনিক")
        store.set_setting("name_en", "Shefa Clinic")
        clinic_default.set_default_clinic_store(store)
        if llm is not None:
            registry.use_llm(llm)
        pipeline = VoicePipeline(SessionManager())
        traces = {}

        async def agent(call_sid, text):
            out_ = await pipeline.handle_text(call_sid, text, "")
            s = await pipeline.session_for(call_sid)
            if s is not None:
                traces[call_sid] = {
                    "trace": s.metadata.get("brain_trace", []),
                    "succeeded": list(s.metadata.get("brain_succeeded", []) or []),
                    "fallbacks": s.metadata.get("brain_fallbacks", 0),
                    "state": s.state,
                }
            return {**out_, "state": s.state if s else "active"}

        t0 = time.monotonic()
        try:
            calls = await listen.run_listening(
                replays, out, agent=agent, voice=None, today=clinic_today()
            )
        finally:
            clinic_default.set_default_clinic_store(previous)
            store.close()
            undo.restore()
            await registry.reset() if llm is None else None
        for n, c in enumerate(calls, 1):
            sid = f"listen-{n:02d}-{c.replay.slug}"
            rows.append(
                {
                    "slug": c.replay.slug,
                    "greeting": c.greeting,
                    "error": c.error,
                    "turns": [
                        {"said": t.said, "reply": t.reply, "flags": t.flags} for t in c.turns
                    ],
                    **traces.get(sid, {}),
                    "resolves": [x for x in tool_log if x["sid"] == sid],
                }
            )
    meta = {
        "arm": a.arm,
        "provider": a.provider,
        "model": a.model,
        "seconds": int(time.monotonic() - t0),
        "requests": getattr(llm, "requests", None),
        "base_url": a.base_url,
        "no_thinking": a.no_thinking,
    }
    (out / "arm.json").write_text(
        json.dumps(
            {"meta": meta, "calls": rows, "refused": refused},
            ensure_ascii=False,
            indent=1,
            default=str,
        ),
        encoding="utf-8",
    )
    print(json.dumps(meta))


asyncio.run(main())
