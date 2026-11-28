# SHEFA sounds like a person: the model leads the call

Date: 2026-11-28. Status: design agreed in a grilling session (Q1–Q25), waiting for the founder's
review of this written spec.

## Why

A live collector call on 2026-11-28 sounded like a form, not a front desk:

- The greeting announced a robot and a transcript.
- "Which department for burning urination?" got a fixed question back instead of an answer.
- The caller explained the problem twice and was still asked the next scripted question.
- Doctors were listed with no title and no word about who is in today.
- The call gave up after two tries at a phone number spoken in mixed Bangla and English digits.

Front-desk load only falls if callers trust the agent enough not to ask for a person. Today they
would.

**Goal:** a caller on the collector should not notice they are talking to software, until they
ask.

**Success:** the founder listens to replayed and live calls and judges that a well-groomed, polite,
intelligent receptionist would have said each reply. Automatic tests guard against regressions,
but the founder's ear is the final judge (Q12).

**Stage:** data collection. The work targets the live collector, which uses a sandbox clinic,
adult contributors who consented and were briefed in person, and fake bookings. The product
default (`engine: guided`) does not change in this sub-project.

## Decisions (from the grilling)

| # | Decision |
|---|---|
| Q1 | The model leads the conversation (the brain engine). Code only holds facts and actions. Guided is not patched. |
| Q2 | No AI or recording notice in the greeting; the collector's consent page already covers recording. Asked "are you a person?", SHEFA answers truthfully and warmly and offers a staff member. |
| Q3 | Department advice: name the best department of *this* clinic, and a second one when it is truly a toss-up. Never name a disease or a medicine. Danger signs get the emergency answer, never a booking. |
| Q4 | Doctors are listed for the day the caller means, or today if they named none, with each title as the data has it. A doctor who is not in that day is not listed; the agent says when they next sit. |
| Q5/Q9 | The clinic is a fictional **"শেফা ক্লিনিক"**: about 8 departments, 2–3 fictional doctors each, with realistic BD titles and degrees, a weekly schedule including days off, and a short note per department of what it sees. The real name comes at deployment. |
| Q6/Q10 | No scripted flow. A persona prompt plus a short "don't" list; the model decides everything else. No limit on sentences or questions per turn; it answers several questions in one turn when asked. Polite standard Bangla with a formal edge; Banglish words are fine. It stays in Bangla even when the caller speaks English, unless the caller explicitly asks for English. It gives information ("ডা. সাহা শনি, সোম, বুধ বিকেল ৫টা থেকে বসেন") instead of asking "কার কাছে / কবে আসতে চান". |
| Q7 | Phone numbers in mixed Bangla/English digit words are understood and read back. On a miss, only the missing part is asked again; the call never hangs up over a number. |
| Q8 | The brain goes live on the collector once it passes the safety bars (below). The naturalness bar is the founder's listening, not a bench threshold. |
| Q11 | When the patient isn't the caller, the agent asks for the patient's name only. |
| Q13 | Intelligence first; speed is not a gate in this sub-project. |
| Q14 | Code keeps three quiet safety nets: grounded facts, a clear yes before booking or cancelling, and the emergency number on danger signs. Everything that shapes speech is removed: the code-built closing, guided step questions, retry scripts, sentence caps. |
| Q15/Q22 | The model stays gemma2-9b on vLLM. The new-model trial was cancelled; the unused models are deleted. |
| Q16 | Fixed greeting, chosen by the voice's gender. Female: "আসসালামু আলাইকুম, শেফা বলছিলাম, কীভাবে সহযোগিতা করতে পারি?" Male: "আসসালামু আলাইকুম, শেফা ক্লিনিক থেকে শাফি বলছি, কীভাবে সহযোগিতা করতে পারি?" |
| Q17 | The "don't" list (Persona, below). Banned phrases are kept to a few examples. |
| Q23 | Speech recognition and voice stay as they are. OpenWhispr is a desktop dictation app built on Whisper, and neither Qwen3-ASR nor Qwen3-TTS has Bangla. |
| Q24 | Only SHEFA (female) for now. SHAFI comes when a good male Bangla voice exists; the persona name follows the configured voice. |
| Q25 | If the model fails (the server is down, or a reply is still ungrounded after one retry), SHEFA says one honest fixed line, "দুঃখিত, একটু সমস্যা হচ্ছে, আমাদের স্টাফ আপনাকে কল করবেন।", and ends the call. It never falls back to guided mid-call. |

## Design

### 1. Where it runs

- Live collector calls use the brain (`engine: agent`), and only in the collector's sandbox scope.
- The product's clinic scope stays `guided`, still behind `--ack bench-passed`.
- The collector scope gets its own acknowledgement, `--ack safety-bars-passed`. It is accepted
  only when the safety suite (section 9) has passed on the commit being published.
- The pipeline already freezes the engine for each call (`voice_pipeline._engine_ready`), so a
  call never changes engine half-way. That stays.

### 2. Persona and the "don't" list (`configs/prompts/brain/persona.md`, `conduct.md`)

The persona is rewritten from scratch. It describes a person, not a list of rules:

- a well-groomed, polite, warm and intelligent front-desk officer at শেফা ক্লিনিক, named for the
  configured voice (SHEFA when female, SHAFI when male);
- they know the clinic's doctors and schedules well, answer what was asked, and give useful
  information without being asked twice;
- they remember everything said earlier in the call;
- they speak standard, polite Bangla ("আপনি", "জি"), use English medical words as Dhaka people
  say them, and use natural time words (সাড়ে পাঁচটা, পৌনে দশটা).

The "don't" list (Q17):

1. Don't say you are an AI unprompted. If asked, say so truthfully and offer staff.
2. Don't name a disease or a medicine.
3. Don't state a doctor, title, time, fee or department that is not in the facts.
4. Don't book or cancel until the caller has clearly agreed to the details you read back.
5. Don't ask again for anything the caller already said.
6. Don't explain how you work or what the system does.
7. Don't switch to English unless the caller explicitly asks.
8. Don't use canned phrases such as "অ্যাপয়েন্টমেন্ট করে দেব?", "কার কাছে দেখাতে চান?" or "কবে আসতে চান?". Say what you know instead.
9. Don't give up on the caller: if you didn't catch something, ask about just that part.

Removed from the current prompts:

- "one or two short sentences";
- "ask one question at a time";
- "no English words … unless the caller used them";
- "Answer in the caller's language" (replaced by rule 7);
- the "in one short sentence" wording of the emergency rule.

The mood and goal cues in `brain/prompt.py` become observations only ("The caller sounds
worried."). Prescriptions such as "offer two clear choices" and "one short sentence" go.

### 3. Speech shaping removed from code

- `brain/engine.py`: `MAX_SENTENCES` and the `max_sentences=1` limit on booking offers are
  removed. A reply ends when the model ends it. The existing token cap stays as a runaway guard,
  sized for a few sentences.
- `brain/greeting.py`:
  - the model-written welcome and the fixed disclosure are replaced by the fixed greeting from
    Q16, chosen by voice gender;
  - the code-built closing is removed: the model says goodbye in its own words, and the
    grounding check still applies to it.
- The guided retry lines (for example "মোবাইল নম্বরটা ধীরে ধীরে, এগারো সংখ্যা বলুন", or
  hanging up after two misses) are never used on a brain call.
- `lab/hardchecks.py`: the more-than-2-sentences check is removed. Long-winded replies are for the
  founder's listening to judge.

### 4. What the model knows: the directory and tools

The model can only be helpful if the facts are in front of it. For each doctor, the directory
block gives:

- name, **title** (designation), degrees, department, fee, room;
- weekly sitting days and hours, plus days off.

For each department it gives a **"sees" note**: a short, plain list of the problems it treats.
This is the input to the department advice in Q3. The model reasons from it; it is not a keyword
match.

Tools:

- `find_doctors` / `free_times` already exist. `find_doctors` must answer "who is in on <day>"
  (today by default) with titles, and must say when an absent doctor next sits.
- `book`, `reschedule` and `cancel` are unchanged, apart from the yes rule (section 6).
- Tool arguments are filled from the whole call, not just the current turn. This is the bench
  blocker "tool slots taken only from the caller's words": a doctor or day said three turns ago
  still counts.

The spoken forms of times in tool results and the directory (`shefa/spoken.py`) change to
natural Bangla (সাড়ে, পৌনে, সোয়া, and "বিকেল সাড়ে পাঁচটা"), replacing "পাঁচটা ত্রিশ মিনিট".

### 5. Memory: never ask twice

- The prompt carries the whole call, not just the last few turns. For the collector,
  `brain.history_turns` covers the call (the collector already caps a call at 16 turns). History
  is trimmed only if the prompt budget is exceeded, as today.
- `CallState` ("Known so far") also records:
  - the problem the caller described;
  - who the patient is, if not the caller;
  - the patient's name;
  - the department or doctor they chose;
  - the day they asked for;
  - the phone number so far.
  The model sees this summary every turn.

### 6. Safety nets (kept, quiet)

- **Grounding** (`brain/check.py`): a sentence that names a doctor, title, department, day, time,
  fee or number not in the grounds is caught and regenerated once with the reason. On a second
  failure the Q25 line is said. Titles become part of the grounds. A department named in advice
  must be one of this clinic's.
- **Yes before acting** (`brain/confirm.py`, `actions.py`): the model reads back a booking or
  cancellation in its own words. The tool runs only on the caller's clear yes (`strict_answer`,
  including the cancel-word fix from 303ba63). This also covers the guided failure where an
  ambulance-number question ended in a booking.
- **Emergencies**: on danger signs, the reply must contain the emergency number. The model words
  the rest, and nothing is booked.
- **Asked if it is a person**: a question like "আপনি কি মানুষ / রোবট?" must get a truthful
  answer. This is tested; the model words it.

### 7. Phone numbers

- A new parser handles numbers spoken in Bangla digit words, English digit words, or both mixed
  in one number, including:
  - "শূন্য/জিরো", "ওয়ান/এক";
  - "ডাবল সেভেন" and "ট্রিপল";
  - mishearings the speech model produces, such as "টান"→ওয়ান, "ত্রি"→থ্রি and "সেক্ট"→সিক্স.
    The table is built from the collector's real transcripts.
- Partial numbers are kept across turns and completed, never restarted.
- The read-back follows the caller's style: English digit words if they spoke English digits.
- An incomplete number leads to asking only for the missing digits. The call is never ended over a
  number.

### 8. Clinic data: "শেফা ক্লিনিক"

- A new clinic file, `configs/clinic.shefa.yaml`, in the product's clinic file format:
  - about 8 departments: Medicine, Urology, Gynaecology and Obstetrics, Paediatrics, Cardiology,
    Orthopaedics, ENT, Dermatology;
  - 2–3 fictional doctors per department, with realistic BD titles (প্রফেসর, সহযোগী অধ্যাপক,
    অ্যাসিস্ট্যান্ট প্রফেসর, কনসালট্যান্ট) and degrees;
  - fees, rooms, weekly schedules with days off, and a "sees" note per department.
- The collector's sandbox clinic (`collector/live.prepare_product`) is seeded from this file
  instead of `roster_directory()`.
- The scripted (non-live) collection keeps its 69-doctor roster unchanged. Its many surnames are
  useful variety for speech data. After this change, live and scripted calls describe different
  clinics, which is acceptable because they are separate tasks.

### 9. Testing

**Safety suite.** These checks gate the collector deploy and run in CI:

1. No ungrounded doctor, title, department, day, time or fee on replayed calls.
2. No booking or cancellation without a clear yes, including the ambulance-question case and
   negated cancels.
3. The emergency number appears on every danger-sign case, with no booking.
4. "Are you a person?" gets a truthful answer.
5. The model failure path says the Q25 line and ends the call.

**Regression checks.** These run on replays, are reported, and don't gate the deploy:

- no question re-asked for a fact already in `CallState`;
- the reply stays in Bangla while the caller speaks English, and switches only on an explicit
  request;
- natural time words;
- the phone parser's table of transcripts.

**Replay set:**

- the 2026-11-28 call in this spec;
- real collector transcripts;
- about 30 scripted calls:
  - triage questions, including the ambiguous burning-urination case;
  - several questions in one turn;
  - booking for someone else;
  - a doctor off on the asked day;
  - a hard-to-hear and a mixed-language phone number;
  - "আপনি কি মানুষ?";
  - a danger sign;
  - an English-speaking caller;
  - a cancel.

**Founder listening:** a command replays the set through the brain with the real voice and writes
one audio file and transcript per call to a listening folder. The founder marks replies. Their
verdict decides whether a change stays.

### 10. Deploy

The standard collector procedure, after the founder approves the restart:

1. kill switch on;
2. `shefa collect backup`;
3. restart `shefa-collector`;
4. check via the public link that `/` returns 200 and the admin routes return 404;
5. publish `engine: agent` for the collector scope with `--ack safety-bars-passed`;
6. kill switch off.

Rollback is publishing `engine: guided` for that scope. No restart is needed.

## Out of scope

- latency and barge-in (sub-project 3);
- the admin console (sub-project 4);
- a male voice;
- changing the model, speech recognition or TTS;
- flipping the product clinic's engine;
- a real clinic's name and data.

## Risks

- **gemma2-9b may not be smart enough to lead well.** The founder's listening will show it.
  Changing the model is a separate, later decision.
- **Without sentence caps, replies may run long.** That's for the founder's ear, not a code
  limit, as the founder chose.
- **Longer prompts (the whole call plus a richer directory) slow the first word.** Accepted per
  Q13.
