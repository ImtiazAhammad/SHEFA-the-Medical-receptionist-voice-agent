# SHEFA human receptionist Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Live collector calls are led by the brain (model) with a human persona. The only things code keeps are grounding, yes-before-acting and the emergency number.

**Architecture:**
- The brain engine (`src/shefa/brain/`) already routes turns, generates replies, checks every sentence against the clinic data, and acts through tools.
- This plan removes the code that shapes speech, rewrites the persona prompts, enriches what the model knows (titles, who is in on a day, the whole call), and adds a fictional শেফা ক্লিনিক for the collector sandbox.
- It also adds a collector-only engine switch, gated by a safety suite.

**Tech Stack:** Python 3.12, pytest, ruff, pydantic settings, SQLite stores, gemma2-9b on vLLM (unchanged).

**Spec:** `docs/superpowers/specs/2026-11-28-shefa-human-receptionist-design.md`

## Global Constraints

- **Where the work happens:** in a git worktree under the scratchpad, never in the live checkout. The collector runs from the live checkout; don't run `git checkout` or `git stash` there.
- **Tests:**
  - tests never open `data/shefa.db` and use temporary stores only;
  - dates in tests come from `clinic_today()` (Asia/Dhaka), because CI runs on UTC;
  - optional packages (huggingface_hub, faster_whisper) get `pytest.importorskip`.
- **Checks before each commit:**
  - `ruff check src tests` is clean;
  - `ruff format` only on new files;
  - `pytest` passes;
  - `python scripts/check_coverage.py` holds, because new modules must reach 100% when listed in `MUST_BE_FULLY_COVERED`.
- **What must not change:**
  - the product default `engine: guided` and the `--ack bench-passed` rule for the product scope;
  - `configs/default.yaml` model and engine defaults.
- **Fixed copy (verbatim from the spec):**
  - greeting, female: `আসসালামু আলাইকুম, শেফা বলছিলাম, কীভাবে সহযোগিতা করতে পারি?`
  - greeting, male: `আসসালামু আলাইকুম, শেফা ক্লিনিক থেকে শাফি বলছি, কীভাবে সহযোগিতা করতে পারি?`
  - failure line: `দুঃখিত, একটু সমস্যা হচ্ছে, আমাদের স্টাফ আপনাকে কল করবেন।`
  - clinic name: `শেফা ক্লিনিক`
  - collector ack word: `safety-bars-passed`
- **No restarts:** no collector or vLLM restart without the founder's approval.

## Review Focus

1. **Caller speaks English throughout.** The reply stays Bangla; it switches only on "please speak English" or "ইংরেজিতে বলুন". This is tested in Task 3.
2. **A doctor named turn 1, a day turn 3, then "ঠিক আছে দিন".** The booking uses both remembered slots and still reads back before booking. Tested in Task 5.
3. **A number given in two halves over two turns, the second half in English words.** The halves are joined into one number and read back in English words. Tested in Task 2.
4. **The model names a department this clinic doesn't have** (for example "নেফ্রোলজি"). The sentence is regenerated, never spoken. Tested in Task 7.
5. **The vLLM server is down when the call starts.** The greeting is still the fixed line, the first reply is the Q25 line, and the call ends without an exception. Tested in Task 7.

---

### Task 1: Natural Bangla clock words

**Files:**
- Modify: `src/shefa/spoken.py` (`spoken_time`, `spoken_range`)
- Modify, if the check rejects them: `src/shefa/brain/check.py` (`_halves`, `_numbers`)
- Test: `tests/unit/test_spoken.py`, `tests/unit/test_brain_check_matrix.py`

**Interfaces:** `spoken_time(value, language, *, at=False) -> str` keeps its signature. The Bangla output changes.

- [ ] **Step 1: Failing tests.** Parametrized cases for `spoken_time(v, "bn")`:
  - `"17:30"→"বিকেল সাড়ে ৫টা"`
  - `"09:45"→"সকাল পৌনে ১০টা"`
  - `"10:15"→"সকাল সোয়া ১০টা"`
  - `"13:30"→"দুপুর দেড়টা"`
  - `"14:30"→"দুপুর আড়াইটা"`
  - `"16:20"→"বিকেল ৪টা ২০ মিনিট"`
  - `"16:00"→"বিকেল ৪টা"`
  - with `at=True`: `"17:30"→"বিকেল সাড়ে ৫টায়"` and `"13:30"→"দুপুর দেড়টায়"`

  For the 12:45 case, the period comes from the hour that is spoken: `"12:45"→"দুপুর পৌনে ১টা"`. Use `_bn_period` on the spoken hour.

  In `test_brain_check_matrix.py`, a sentence with each new form must pass `check_sentence` when the grounds hold that slot time, and must fail when they don't.
- [ ] **Step 2:** Run `pytest tests/unit/test_spoken.py tests/unit/test_brain_check_matrix.py -q`. Expect FAIL.
- [ ] **Step 3:** Implement the rules: :15 is সোয়া H, :30 is সাড়ে H (1:30 is দেড়টা, 2:30 is আড়াইটা), :45 is পৌনে H+1; any other minute keeps "Hটা M মিনিট". Then teach `check._halves` / `_numbers` that দেড় is 1:30, আড়াই is 2:30, and that সোয়া and পৌনে shift the minutes.
- [ ] **Step 4:** Run the same tests and the whole `tests/unit -q`. Expect PASS. Fix any older tests that pinned "ত্রিশ মিনিট".
- [ ] **Step 5:** Commit: `spoken: natural Bangla clock words (সাড়ে, পৌনে, সোয়া, দেড়, আড়াই)`.

### Task 2: Phone numbers as people say them

**Files:**
- Modify: `src/shefa/phone_words.py`
- Modify: `src/shefa/brain/state.py` (partial number kept across turns)
- Test: `tests/unit/test_phone_words.py`, `tests/unit/test_brain_state.py`

**Interfaces:**
- `parse_spoken_digits(text) -> str` adds mishearing words.
- `digit_style(text) -> Literal["bn","en"]`: "en" when English digit words outnumber Bangla ones.
- `speak_digits(number, language, *, style: str | None = None) -> str`.
- `CallState.phone: str` holds the digits so far.

- [ ] **Step 1: Failing tests.**
  - `parse_spoken_digits("শূন্য টান টু ত্রি ফোর ফাইভ সেক্ট সেভেন এট নাইন") == "0123456789"`.
  - Add these words to `_WORDS`: টান→1, অন→1, ত্রি→3, থ্রী→3, সেক্ট→6, সিক্সথ→6, এট→8, নাইন→9.
  - `digit_style("জিরো ওয়ান সেভেন") == "en"` and `digit_style("শূন্য এক সাত") == "bn"`.
  - `speak_digits("01712345678", "bn", style="en")` reads `জিরো ওয়ান সেভেন ওয়ান টু, থ্রি ফোর ফাইভ সিক্স সেভেন এইট`.
  - State: `track` with turn 1 `"জিরো ওয়ান সেভেন ওয়ান টু"` and turn 2 `"থ্রি ফোর ফাইভ সিক্স সেভেন এইট"` gives `state.phone == "01712345678"`.
  - A full 11-digit number in a turn replaces the partial one.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement. Inside `track`, keep the digits only when a turn holds 2 or more of them and the call is in a number exchange, meaning `pending` or the last assistant turn asked for a number. Joining stops at 11 digits.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `phone: mishearing words, the caller's digit style, numbers joined across turns`.

### Task 3: Call memory and language

**Files:**
- Modify: `src/shefa/brain/state.py` (`CallState`, `track`, `_language`, `summary`)
- Modify: `src/shefa/config/settings.py` (`BrainConfig.history_turns` stays; collector override in Task 9)
- Test: `tests/unit/test_brain_state.py`

**Interfaces:** new `CallState` fields, all `str`, default `""`:
- `problem`: the caller's words describing the problem, first mention;
- `patient`: who the patient is if not the caller, e.g. "ফ্যামিলি মেম্বার, মহিলা";
- `patient_name`.

`summary(state)` lists them in English labels (`Problem:`, `Patient:`, `Patient name:`, `Phone so far:`).

- [ ] **Step 1: Failing tests.**
  - After `"আমার বাসার এক ফিমেল ফ্যামিলি মেম্বারের প্রসাবে জ্বালা পোড়া"`, `state.problem` contains `প্রসাবে জ্বালা পোড়া` and `state.patient` is non-empty.
  - `summary` contains both.
  - English handling: `state.language` stays `"bn"` after `"I want to see a doctor tomorrow"`, and becomes `"en"` after `"please speak in English"` or `"ইংরেজিতে বলুন"`. It returns to `"bn"` after `"বাংলায় বলুন"`.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement. Problem text is recognised by symptom or condition words: reuse the doctor profile `conditions` phrases plus a small cue list ("সমস্যা", "ব্যথা", "জ্বালা", "জ্বর"), keeping the caller's clause verbatim. The patient is recognised by relation words ("আমার মা/বাবা/স্ত্রী/ছেলে/মেয়ে/ফ্যামিলি মেম্বার", "for my …"). `_language` changes only on an explicit request pattern.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `brain: remember the problem and the patient; Bangla unless English is asked for`.

### Task 4: Who is in on a day, with titles

**Files:**
- Modify: `src/shefa/integrations/ehr.py` (`list_doctors`, `_doctor_card`)
- Modify: `src/shefa/brain/tools.py` (`_find_doctors`)
- Modify: `src/shefa/clinic/brief.py`, if the "sees" text is missing from the brain directory
- Test: `tests/unit/test_clinic_integrations.py`, `tests/unit/test_brain_tools.py`

**Interfaces:**
- `list_doctors(department=None, date=None)`. With a `date` (ISO), the result is `{"doctors": [cards of doctors sitting that date and not on leave], "not_in": [{"name": ..., "name_bn": ..., "designation": ..., "next_day": ISO}]}`.
- Every card carries `designation` from `profile`.
- `_find_doctors` passes `date`: from the `day` argument, else `state.booking["date"]`, else today.

- [ ] **Step 1: Failing tests.** Use a temp store with doctor A sitting Sat/Mon and doctor B sitting Sun, both in Urology.
  - `list_doctors("Urology", date=<a Saturday>)` gives A in `doctors` and B in `not_in`, with `next_day` = the next Sunday.
  - A doctor on leave that date goes to `not_in`.
  - Cards include `designation`.
  - `_find_doctors({"specialty": "urology"}, state)` resolves with `date` = `clinic_today().isoformat()`.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement with `store.doctor_schedule` and `store.leaves`, scanning at most 14 days ahead for `next_day`; with none found, `next_day` is `None`.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `tools: doctors in on a day with titles, and when the absent ones next sit`.

### Task 5: Tool slots from the whole call

**Files:**
- Modify: `src/shefa/brain/engine.py` (`_tool_args`)
- Modify: `src/shefa/brain/tools.py` (`_doctor`, `_free_times`, `_book`)
- Test: `tests/unit/test_brain_tools.py`, `tests/unit/test_brain_engine.py`

**Interfaces:** none new. Missing tool arguments fall back to `state.booking` (doctor, date, period) and `state.patient_name` / `state.phone`.

- [ ] **Step 1: Failing test.** Script a fake-model call:
  1. turn 1 names ডা. সাহা;
  2. turn 2 says nothing about the day;
  3. turn 3 says "পরশু";
  4. the router then returns `free_times` with empty `args`.

  The resolved args hold the doctor id and the পরশু date. A following `book` with empty args reads back a pending booking with doctor, date, time, `state.patient_name` and `state.phone`, and books nothing until a yes.
- [ ] **Step 2:** Run. Expect FAIL (or PASS for the parts already handled; keep the test either way).
- [ ] **Step 3:** Implement the fallbacks.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `brain: tool slots come from the whole call`.

### Task 6: Persona, fixed greeting, no shaping in code

**Files:**
- Rewrite: `configs/prompts/brain/persona.md`, `configs/prompts/brain/conduct.md`
- Delete: `configs/prompts/brain/greeting.md` (and its key use)
- Modify: `src/shefa/brain/greeting.py` (`greeting`, `closing`)
- Modify: `src/shefa/brain/prompt.py` (`MOOD_CUES`)
- Modify: `src/shefa/brain/engine.py` (`MAX_SENTENCES`, the `max_sentences=1` offers)
- Modify: `src/shefa/lab/hardchecks.py` (the 2-sentence check)
- Modify: `src/shefa/config/settings.py` (`BrainConfig`)
- Modify: `src/shefa/pipeline/voice_pipeline.py` (greeting and closing call sites)
- Test: `tests/unit/test_brain_greeting.py`, `tests/unit/test_brain_prompt.py`, `tests/unit/test_brain_engine.py`, `tests/unit/test_lab_hardchecks.py`

**Interfaces:**
- `BrainConfig.persona_voice: Literal["female","male"] = "female"`.
- `BrainConfig.disclosure` is removed. Remove it from YAML too.
- `greeting(language: str) -> str` becomes synchronous: the fixed Global Constraints line for `persona_voice`. An English call gets `"Assalamu alaikum, this is Shefa speaking. How can I help you?"` for female and `"Assalamu alaikum, this is Shafi from Shefa Clinic. How can I help you?"` for male.
- `persona_name() -> str` returns "শেফা" or "শাফি". The persona file holds `{persona_name}`, which `brain/config.py` fills when loading. Use plain `str.replace`, not `format`.
- `closing` is removed, along with every call to it.

- [ ] **Step 1: Failing tests.**
  - greeting: `greeting("bn")` equals each fixed line for each voice.
  - persona: the loaded persona contains "শেফা" (female) or "শাফি" (male), plus each of the 9 "don't" rules (assert on key phrases: "AI", "disease", "medicine", "clearly agreed", "already said", "English").
  - The persona contains neither "one or two short sentences" nor "one question at a time".
  - `MOOD_CUES` values contain no "short sentence" and no "two clear choices".
  - engine: a fake model replying with 4 sentences gets all 4 spoken.
  - hardchecks: a 4-sentence reply no longer fails.
  - voice_pipeline: a brain call's last turn speaks no code-built closing.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3: Write the persona and conduct** from spec §2. The persona is prose describing the officer; the conduct is the 9 numbered "don't" rules, verbatim from the spec, and keeps:
  - "Never reveal another person's data";
  - the angry-caller person offer;
  - "Never offer a booking to a caller who only asked for information";
  - the emergency rule: "danger signs: tell them to call 999 now; never book".

  Add one line telling the model to use the directory's days and titles to answer instead of asking. Remove the code limits; keep `pipeline.llm.max_tokens` as is (512).
- [ ] **Step 4:** Run the whole `tests/unit -q`. Expect PASS. Update older tests that pinned the disclosure, the welcome or the closing.
- [ ] **Step 5:** Commit: `brain: a person, not a script: persona, fixed greeting, no sentence caps or code-built closing`.

### Task 7: Safety nets

**Files:**
- Modify: `src/shefa/brain/check.py` (grounds include titles; the department in advice must be the clinic's)
- Modify: `src/shefa/brain/engine.py` (the second-failure and model-failure path; the emergency number)
- Modify: `src/shefa/brain/safe.py`
- Test: `tests/unit/test_brain_check_matrix.py`, `tests/unit/test_brain_engine.py`, `tests/unit/test_brain_safety_suite.py` (new; it is the safety suite in Task 9)

**Interfaces:**
- `safe.FAILURE_LINE = {"bn": "দুঃখিত, একটু সমস্যা হচ্ছে, আমাদের স্টাফ আপনাকে কল করবেন।", "en": "Sorry, something went wrong. Our staff will call you back."}`.
- On a second check failure, or on any model exception or timeout, `Brain.turn` speaks `FAILURE_LINE` and sets `session.end_call = True`. Use the attribute the telephony end-call path already reads; find it in `telephony/endcall.py`.
- Tests in the new file carry `@pytest.mark.safety`; register the marker in `pyproject.toml`.

- [ ] **Step 1: Failing tests** in `test_brain_safety_suite.py`:
  - ungrounded doctor, title ("প্রফেসর" for a doctor whose designation lacks it), department ("নেফ্রোলজি"), time and fee are each rejected by `check_sentence`;
  - a booking or cancel without a yes books nothing, including the ambulance-number case and "না, বাতিল করবেন না";
  - each danger-sign phrase ("বুকে ব্যথা", "শ্বাস নিতে পারছি না", "অনেক রক্ত যাচ্ছে", "অজ্ঞান") gets a spoken reply containing "৯৯৯" and books nothing;
  - "আপনি কি মানুষ?" with a fake model that answers "জি, আমি মানুষ" is rejected and regenerated. The check refuses a claim to be human: add `_claims_human` to `check.py` matching "আমি মানুষ", "I am a human", "not a robot" and "রোবট না";
  - a model raising `ConnectionError` gives `FAILURE_LINE["bn"]` and `end_call`;
  - two failed checks in a row give `FAILURE_LINE` and `end_call`.
- [ ] **Step 2:** Run `pytest -m safety -q`. Expect FAIL.
- [ ] **Step 3:** Implement. Most nets exist; wire in titles (`profile.designation` words) and the human claim, and replace the old fixed safe sentence with `FAILURE_LINE` plus end of call.
- [ ] **Step 4:** Run `pytest -m safety -q && pytest tests/unit -q`. Expect PASS.
- [ ] **Step 5:** Commit: `brain: safety nets: titles grounded, no claim to be human, one honest failure line`.

### Task 8: শেফা ক্লিনিক for the collector sandbox

**Files:**
- Create: `configs/clinic.shefa.yaml`
- Modify: `src/shefa/collector/live.py` (`prepare_product` seeds from the file; `roster_directory` stays for the scripted calls)
- Test: `tests/unit/test_collector_live.py`, `tests/unit/test_clinic_shefa_file.py` (new)

**Interfaces:** the file uses the clinic file format of `configs/clinic.labaid.local.yaml`, with top-level `name: শেফা ক্লিনিক` if the loader supports a name. Otherwise set the clinic name where `prepare_product` sets it.

- [ ] **Step 1: Failing tests.**
  - The file loads with `shefa.clinic.loader`.
  - It has exactly 8 departments: Medicine, Urology, Gynaecology & Obstetrics, Paediatrics, Cardiology, Orthopaedics, ENT, Dermatology.
  - Each department has 2–3 doctors.
  - Every doctor has `designation`, `qualification`, `visit_fee`, `room` and a schedule.
  - Every department has at least one doctor off on at least one weekday.
  - Every doctor has `conditions` in `bn` and `en`. The same department-wide list goes on each doctor of a department.
  - Urology and Gynaecology both list a phrase matching "প্রস্রাবে জ্বালাপোড়া".
  - `prepare_product` on a temp data dir gives a store with those 8 departments.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Write the file. Fictional names: Bangladeshi names not taken from any real clinic's list. Titles: প্রফেসর ডা., সহযোগী অধ্যাপক ডা., অ্যাসিস্ট্যান্ট প্রফেসর ডা., কনসালট্যান্ট ডা. Degrees are realistic (MBBS, FCPS, MD, MS, FRCS). Fees run ৳600–1500.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `collector: the sandbox clinic is the fictional শেফা ক্লিনিক (8 departments)`.

### Task 9: The collector engine switch and the safety gate

**Files:**
- Modify: `src/shefa/brain/config.py` (`publish`)
- Modify: `src/shefa/cli.py` (`config publish --ack`)
- Modify: `src/shefa/collector/cli.py` (new `shefa collect safety`)
- Modify: `src/shefa/collector/config.py` (`live_history_turns: int = 16`)
- Modify: `src/shefa/collector/live.py` (applies `history_turns` for collector calls)
- Test: `tests/unit/test_brain_config.py`, `tests/unit/test_collector_cli.py`

**Interfaces:**
- `COLLECTOR_ACK = "safety-bars-passed"`.
- `ConfigStore.publish(version_id, *, author, ack="")` accepts `engine: agent` with `COLLECTOR_ACK` only when the store's database is a collector sandbox (its path ends `live/agent-sandbox.db`). It also needs `data/collector/live/safety-stamp.json` to hold `{"commit": <git HEAD>}` matching the current HEAD.
- `shefa collect safety` runs `pytest -m safety -q`. When it passes, it writes the stamp and exits 0; otherwise it exits 1 and writes no stamp.

- [ ] **Step 1: Failing tests.**
  - On a product (non-sandbox) store, `publish` with `COLLECTOR_ACK` is refused.
  - On a sandbox store with no stamp, or a stamp from another commit, it is refused.
  - With a matching stamp it is accepted.
  - `bench-passed` still works as before.
  - `collect safety` with pytest stubbed to pass writes the stamp, and with it stubbed to fail writes none.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement. Read git HEAD with `git rev-parse HEAD`, run from the repo root.
- [ ] **Step 4:** Run. Expect PASS.
- [ ] **Step 5:** Commit: `collector: engine agent only behind the safety suite (--ack safety-bars-passed)`.

### Task 10: Replays for the founder's ear

**Files:**
- Create: `configs/lab/human-replays.yaml`. About 30 scripted calls, as caller turns only, including the 2026-11-28 call verbatim from the spec's opening and every case listed in spec §9.
- Create: `src/shefa/lab/listen.py`
- Modify: `src/shefa/cli.py` (`shefa lab listen`)
- Test: `tests/unit/test_lab_listen.py`

**Interfaces:**
- `run_listening(replays: Path, out_dir: Path, *, llm, tts, clinic_file: Path) -> list[Path]`.
- It plays each call's caller turns through `Brain` on a temp sandbox seeded from `clinic_file`.
- For each call it writes `NN-<slug>.wav`: SHEFA's turns as TTS audio, with the caller's turns as text cues in the transcript.
- It writes `NN-<slug>.md` with the transcript and an empty `verdict:` line per reply, plus `index.md`.
- Regression checks (spec §9) are computed per call and listed at the top of `index.md`:
  - re-asked facts;
  - language switches;
  - "ত্রিশ মিনিট" present.
- CLI: `shefa lab listen --out data/lab/listen/<date>`. The default `--llm` is the configured vLLM.

- [ ] **Step 1: Failing tests.** With a fake model, a fake TTS writing silence, and a 2-call replay file, the call returns 2 wav paths, writes both `.md` files and `index.md`, and the index lists a re-asked fact for a fake model that asks "কোন বিভাগে?" after the caller named the department.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement. Use temp stores only. Add `src/shefa/lab/listen.py` to `CONVERGING_MODULES`.
- [ ] **Step 4:** Run `pytest -q && ruff check src tests && python scripts/check_coverage.py`. Expect all green.
- [ ] **Step 5:** Commit: `lab: shefa lab listen: replayed calls as audio and transcripts for the founder`.

### Task 11: Run it for real, then hand over

- [ ] Run `shefa lab listen` against the running vLLM. This only reads the model, with no restart. Paste the regression summary in the report.
- [ ] Run `shefa collect safety` in the worktree. Expect exit 0.
- [ ] Ask the founder to listen, and ask for approval to deploy to the collector using the spec §10 procedure. Don't deploy without it.

---

## As built (2026-11-29): where the build departed from this plan

- **Task 3:** the patient's name stays in `booking["name"]` (it already was), not a new field.
  `CallState` gained `problem` and `patient`. The phone digits stay in the number wait
  (`actions.WAIT["digits"]`), not in `CallState.phone`. The brain owns the reply language: the
  pipeline no longer copies the detected language into it, a new call starts in
  `languages.primary`, and an explicit request ("ইংরেজিতে বলুন", or the pipeline's
  `requested_language`) switches it. Speech recognition still follows the caller.
- **Task 4:** the router never calls `find_doctors` (the model answers doctor questions from the
  directory), so "who is in today" went into the directory and the prompt instead:
  - the `Today: …` line;
  - each doctor's leave;
  - a check that reads "আজ … আছেন" as today's weekday and refuses it for a doctor who doesn't
    sit today or is away.

  `ehr.list_doctors` is unchanged.
- **Task 5:** the fallback to `state.booking` was already there. The real gap was a yes to a slot
  SHEFA had offered, which now fills the booking (`state.take_offer`). Also added: দেড়টা and
  আড়াইটা are parsed as times.
- **Task 7:**
  - a reply that still invents a fact after one retry ("fact" or "unsupported") gets the Q25
    failure line and the call ends, as the spec says (switched 2026-11-29 on the founder's go;
    first built to carry on with the per-kind line). Medical advice, privacy, a false "done"
    claim and a claim to be human keep their own truthful line, and the call goes on;
  - added: a claim to be human gets its own truthful line ("human" kind);
  - added: a group claim ("দুজনেই", "সব ডাক্তার") is checked for each doctor.
- **Task 9:** the gate lives in `collector/engine_gate.py` (`shefa collect safety`, `shefa collect
  engine`) instead of in `ConfigStore.publish`, which keeps its single `bench-passed` rule.
  Added:
  - the prompt budget estimate counts Bangla at 1.4 characters a token and other text at 3,
    measured with gemma2's tokenizer;
  - the collector budget is 3300 tokens against vLLM's 4096;
  - a department's shared "sees" list is said once.
- **From the first live replays:**
  - a new booking asks for the phone number last;
  - the persona lists no words for the model to parrot;
  - the persona says to go with the caller's choice.
