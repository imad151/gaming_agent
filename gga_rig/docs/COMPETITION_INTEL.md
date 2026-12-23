# Competition intelligence: Generalist Gaming Agent

Snapshot: 2026-12-22. Built from pulled public notebooks (`research_raw/kernels/`), discussion topics (`research_raw/topics/`) and the competition package (`data/raw/competition/`). No notebook was executed.

**How to read this.**
- `[slug cN]` is cell N (0-based, all cell types) of that notebook. `[topic N]` is a discussion topic id. `[slug]` with no cell means the notebook as a whole, or that the cell was not recorded.
- **Verified** = I read it in the competition package or in agent source code. **Host** = stated by an organiser. **Claimed** = an author's statement. Almost no pulled notebook contains saved outputs, so nearly every measured number here is *claimed*, not checked by us.
- **Analysis** = my inference.
- LB = public leaderboard. "Read" = one submission score.

**Not covered.** The competition Rules and Overview pages failed to download (`research_raw/pages/` holds only CLI errors). Rule text below is second-hand, through host posts and quotations. Read the Rules page before relying on section 1 for licensing, prizes or team limits.

---

## 1. Rules and constraints

### 1.1 Evaluation

| Item | Value | Status and source |
|---|---|---|
| Games per submission | 32, each 10 minutes of game time | Host [topic 769176]; verified in `kaggle_evaluation/gga_gateway.py` |
| Public score | Mean over 16 games: 4 sample + 12 unseen | Host [topic 769176] |
| Private score | The other 16 games, all hidden. Contains none of the sample games | Claimed consistently [skarin_gga-visual-agent-scores-repairs c9], [lucifer19_black-cat-reflex-gga-baseline-agent c18]; confirm on the Overview page |
| Per-game score | `(best - floor) / (reference - floor)`, clamped to [0, 1]. Lap-time games use `reference / value` | Verified, `gga/scoring.py` lines 56-71 |
| Clock | 20 fps. One decision per 4 frames (200 ms), at most 5 per second | Host [topic 769176] |
| Reply deadline for the next grid point | About 130 ms including transmission | Host [topic 769176]. One user computed 199/149/99 ms for a handout lag of 0/1/2 frames [topic 762744] |
| Decision limit | 90 s. Exceeding it ends that game and keeps the best score so far | Host [topic 769176]; verified in the gateway (`GGA_DECISION_LIMIT_S`) |
| Game keeps running while the agent thinks | Yes | Verified, gateway comments |
| Total budget | 8 h wall clock. 32 x (600 + 240 s slack) = 7.47 h reserved, of 7.92 h usable | Verified, gateway `TOTAL_TIMEOUT_S`, `PER_GAME_SLACK_S`, `TOTAL_RESERVE_S` |
| Server start | Must be serving within 15 min of notebook start | Claimed in all serving notebooks, e.g. comment in [ozertuu_gga-agent-0-429 c6] |
| Game order | Fixed by a salted hash; deliberately uninformative | Verified, gateway `ORDER_SALT` |
| Randomness | Page randomness is seeded per game, but input timing still varies, so runs differ | Verified, gateway comments |
| Viewport | Varies by game. Read `obs.info` width/height | Host [topic 769176] |
| Restarts | No planned restarts by the harness | Host [topic 769176] |
| Hidden games' metadata | Description and controls only: no id, title or genre | Claimed by agent authors; check `gga/protocol.py` |

`alexchilton_gga-0-410-adaptive-coach-failure-notes c0` says scores are "not capped at 1". That is wrong according to `scoring.py`.

### 1.2 Hardware, submissions and dates

| Item | Value | Source |
|---|---|---|
| GPU | RTX Pro 6000, 96 GB, internet off, notebook limit 9 h | `machine_shape: NvidiaRtxPro6000` in kernel metadata; [asteriospanoras_gga-best-public-agents-explained-in-pictures c43] |
| Submissions | **Cut to 1 per day** on 2026-12-21, effective immediately. It was 5 per day [asteriospanoras c9] | Host [topic 771151] |
| Turnaround | About 6 h after submitting | Claimed [asteriospanoras_gga-best-public-agents-explained-in-pictures] |
| Deadlines | Entry and merger 2027-02-22, final 2027-03-01 | Repo `README.md` |
| Prizes | $50,000 across the top 5 | Claimed [asteriospanoras_gga-best-public-agents-explained-in-pictures] |
| CPU agents | Submit from the RTX machine too: the same file read 0.198 on a CPU machine and 0.254 on RTX (one pair) | Claimed [dariushafshar_gga-cpu-only-0-196-public-lb-sample-games-alone c0] |
| Account problems | Persona identity checks block some people from joining; unresolved | [topic 769848] |
| Misuse | Organisers have warned about GPU misuse | [topic 768171] |

**Analysis.** From 22 December to 1 March there are about 70 submission slots. Leaderboard A/B testing of small changes is no longer possible (see 3.1).

### 1.3 Licence rules

- Winning code that you write or modify must be MIT. Unmodified serving runtimes (SGLang, vLLM) count as generally available software; document the version and how to get it. Third-party Apache-2.0 components kept clearly separate, with notices, are generally acceptable. You cannot relicense them as MIT. Host [topic 763335, on Rule B.5].
- A straight or minimally changed copy of a public notebook is **not eligible for a prize**. Host [topic 763335, on Rule C.14(a)].
- A notebook with no explicit licence stays its author's copyright. Do not copy it. Host [topic 768887].
- **Open:** whether Qwen3.8-Flash-Next weights (reported as Qwen Community License 1.0) fall under the pretrained-model carve-out. No host answer [topic 770253]. `anhadmahajan06_generalist-gaming-agent-graph-loop c1` lists the same weights as Apache-2.0, so the public sources conflict. Every strong public agent depends on this model.
- **Open:** whether an agent may learn across games within one submission run. No host answer [topic 770839].

### 1.4 Host hints about the hidden games

- "We won't reveal the list of genres because we're looking for approaches that ideally generalize beyond the games and genres included." [topic 768484]
- Every game is solvable from the information provided; audio is not needed. [topic 768484]
- All games are 2D (host: "Correct!"). [topic 765426]
- Adapting online during play is part of the challenge. The human benchmark was measured against a relatively strong baseline, and humans would score higher in the Kaggle setting. [topic 765426]
- The share of turn-based games is undisclosed. One of the four samples (blarglike) is turn-based.
- "10 genres" is repeated by participants, not confirmed in the topics I read. One user speculates that 18 screenshots on generalistgaming.org show public games [topic 765426]. Treat that as a guess.

Sample references: asteroid_capitalist 5760, blarglike 902 (floor 1), cavebots 600 (survival seconds), off_line 781.

---

## 2. Approaches

### 2.1 Leaderboard state

- 20 December, 3,137 teams: leader 0.588, gold line 0.446 (rank 16), silver 0.411 (rank 156), bronze 0.398. 132 teams sit at exactly 0.093, the starter score [haileycheng_gga-sample-games-briefs-and-the-cost-of-thinking c19].
- 22 December, 3,321 teams: leader 0.588, rank 38 at 0.439, rank 100 at 0.420 [skarin_gga-visual-agent-scores-repairs c0, c1].
- The leader is reported to be Daniel Franzen [jisngprk_gga-agent-0-429-v3-salient-loop-think c0]. He published the serving stack everybody uses and an ARC-AGI-3 solution. His agent for this competition is not public.
- phnghiapro reports a best of 0.458 and a mean of about 0.42 over 3 reads **without sample-game solvers**. The method uses a 22-game local set, a simulator, and a model-free pilot for one-button flying games, which reaches 0.97 locally where the LLM scores 0 [topic 770671]. No code is public.

**What the board says about hidden games (analysis).** If the four sample solvers score about 1.0, then hidden mean = (16 x LB - 4) / 12. The formula follows [arizalfirdaus123_gga-score-anatomy-and-qwen-stack-explained c2].

| LB | Mean over the 12 hidden games |
|---|---|
| 0.365 (true level of the best public code) | 0.153 |
| 0.429 (headline public score) | 0.239 |
| 0.588 (leader) | 0.451 |
| 0.600 (our target) | 0.467 |

If phnghiapro's 0.42 really has no solvers, its hidden-game mean may be far above the public stack's. The post does not give the per-game split.

### 2.2 Table

"Claimed LB" is the best the author advertises. Section 3.1 shows that independent reruns are usually lower. "FN" is Qwen3.8-Flash-Next W4A16 (125B MoE) with the MTP drafter on SGLang. Unless noted, actor latency is about 280-330 ms and the coach takes 5-20 s.

| Slug | Claimed LB | Key ideas | Model |
|---|---|---|---|
| ozertuu_gga-agent-0-429 | 0.429 | Fast actor, stateful thinking coach, coach-written 5 Hz controllers, turn mode, crop | FN |
| dennis6886_gga-agent-qwen-actor-and-background-coach | 0.420 | Same code as ozertuu; the agent cell differs by one line (settle cap) | FN |
| kindasomethin_gga-0-415-thinking-coach-fast-actor-turn-mode | 0.415 | Introduced turn mode and the stateful coach | FN |
| kindasomethin_gga-0-388-stateful-thinking-coach-fast-actor | 0.388 | Introduced `control(s)` | FN |
| goodpjw2008_gga-many-versions-no-clear-gain-lb-0-414 | 0.414 (best of 68) | Noise study; appearance tracker "looks" | FN |
| alexchilton_gga-0-410-adaptive-coach-failure-notes | 0.410 (own mean 0.369-0.384) | Failure notes after a loss, two-frame actor, start step | FN |
| lopure_generalist-gaming-agent-variance-0-332-0-409 | 0.409 | Template matching, projectile and dodge helpers, road and lane finder, genre hints, debug overlay | FN |
| sonnguyen10_gga-agent-v1-64k-replay-coach-faster-turns | 0.403 | Longer coach history, faster turns | FN |
| lightningv08_0-401-qwen3-8-flash-next-fixes-its-code-mid-game | 0.401 | Scout picks a mechanic; input receipts; short code-repair pass; grid tile history | FN |
| kalidenaiarys_gga-visual-cycle-memory-qwen3-8-flash-next | 0.398 | Visual cycle memory, consistent target selection | FN |
| evgendvorkin_gga-universal-64-54-79-29-5-game-local | 0.392 | Motion estimate, solver library, specialists | FN |
| ayhampar_gga-agent-coder-fast | 0.390 | Third model stream that only writes controllers | FN |
| skarin_gga-visual-agent-scores-repairs | 0.390 | ozertuu fork with coordinate audit | FN |
| flexonafft_qwen-you-have-10-minutes-gga | 0.389-0.400 | Grid navigator, lane pilot, replacement-controller trial | FN |
| yispqr_how-to-gga-ozertuu-yolb-v37-repro | 0.389 / 0.356 | Region search, debug overlay | FN |
| kagglereds34_gga-flex-state-guards-credited | 0.387 / 0.375 | State guards | FN |
| areebbb_gga-0-387-when-should-an-agent-ignore-its-coach | 0.383-0.387 | Uses the coach's action when the actor stalls; drops stale advice | FN |
| dariushafshar_gga-0-371-0-344-coach-actor-one-line-knob | 0.371 / 0.344 | One-knob tests with repeats | FN |
| lucifer19_black-cat-reflex-gga-baseline-agent | 0.366 | Replays the menu input that worked after a game over | FN |
| reymond88_gga-dual-mode-neuro-symbolic-agent-v7-0-0-363 | 0.363 (0.406 claimed in topic 766900) | Pace router pauses the actor in static games | FN |
| kozykappa_gga-lb-0-360 | 0.360 | Crop, commit window, input-attribution fix | FN |
| huikang_gga-public-solver | n/a | Scripted solvers for the four samples; used by nearly everyone | none, then Qwen4-35B-A3B |
| b05204047elias_gga-guide-0-325-lb-56-nb-synthesis-live-lab | 0.325 | Synthesis with latency telemetry | FN |
| arizalfirdaus123_gga-score-anatomy-and-qwen-stack-explained | 0.324 / 0.321 | Score anatomy | FN |
| avazaku_relay-arcade-qwen-and-visual-specialists | 0.319 | Screen programs, strafing | FN |
| dariushafshar_gga-cpu-only-0-196-public-lb-sample-games-alone | 0.196 / 0.254 | Sample solvers only | none |
| luvdwivedi (worldcontext-mechanics-exploration) | 0.136 | Persistent text world model | Gemma 26B |
| martynaplomecka starters | 0.093 / 0.056 | Host baselines | Gemma 31B / Drex |

**Different ideas with no published score:** huangyingkun v36a/b/c, v37a/b/c and v38a (direct policy, state memory, world model, prediction error, PUCT tree search over a learned world model at 5 Hz); denpugovkin (regression of the visual effect of each action); sheroleg_gga-cpu-specialists (UCB bandit rewarded by screen change); abh001 (a proposed imitation-then-RL route, nothing trained); analyticaobscura (mechanic scout); alessandroflati (GGUF on llama.cpp). Do not read a missing score as a failure.

---

## 3. What has been measured

### 3.1 Noise comes first

| Evidence | Reads | Result |
|---|---|---|
| goodpjw2008: 19 versions, 5 code bases | 68 | Mean 0.362, SD 0.019. Permutation test for any difference between versions: p = 0.64 [goodpjw2008 c1] |
| One goodpjw2008 version (B2) | 25 | Mean 0.366, SD 0.021, range 0.337-0.414 (SD computed by me) |
| **ozertuu 0.429 code on other accounts** | 13 | **Mean 0.364, SD 0.020, range 0.324-0.392** (computed by me) [ctogaurav_gga-v52-universal c15; asteriospanoras c67; goodpjw2008 c1] |
| kindasomethin 0.415 code, other reads | 4 | 0.341-0.368 |
| kindasomethin 0.388 code, 5 accounts | 10 | The author's two reads (0.374, 0.388) are the highest |
| skarin, exact same source | 3 | 0.390, 0.364, 0.348 [skarin c7] |
| reymond88, identical code | 2 | 0.406, 0.371 [topic 766900] |

- **The 0.429 claim does not reproduce.** No independent rerun of that code reached 0.40. The page itself showed 0.377, then 0.429, with no code change [alexchilton_gga-0-410 c0].
- The host's statement that rerun jitter is "typically 0.001-0.01" (quoted in [dariushafshar_gga-0-371-0-344 c2] and [abh001_gga-eda-signals-models-and-rl c10]) does not match these data.
- **Analysis.** With SD 0.020, the difference between two single reads has SD 0.028. Detecting a true gain of 0.02 with 80% power needs about 16 reads per arm. The expected best of 68 draws at this mean and SD is about 0.41, so goodpjw2008's 0.414 is what luck alone predicts.

**Trust levels used below.** *Low*: one or two LB reads, or a tiny local test. *Medium*: at least 5 reads, or a paired local test with repeats. *High*: large sample or a mechanism verified in code.

### 3.2 Leaderboard ablations

Compare each value with about 0.36-0.37, the true level of this code family.

| Change | Result | Reads | Trust | Source |
|---|---|---|---|---|
| Coach thinking 3500 tokens | 0.349 | 1 | Low | goodpjw2008 c1 |
| Thinking 1200, replan every 8 s | 0.369, 0.359 | 2 | Low | same |
| Thinking 700, every 5 s | 0.360 | 1 | Low | same |
| Turn mode off | 0.341 | 1 | Low | same |
| Coach acts on a stall | 0.351 | 1 | Low | same |
| Nudge on score stagnation | 0.364, 0.379, 0.347 | 3 | Low | same |
| Coach memory 60k tokens, 4 pairs | 0.363 | 1 | Low | same |
| Separate controller-coder stream | 0.379, 0.346 | 2 | Low | same |
| lopure core | 0.370 | 1 | Low | same |
| Controller ledger | 0.349 | 1 | Low | same |
| lightningv08 code + digit-key fix | mean 0.354 | 9 | Medium | same |
| reymond88 rebuild | mean 0.347 | 3 | Low | same |
| Lab version B18 | mean 0.371 | 7 | Medium | same |
| Appearance tracker "looks" (B19) | mean 0.382 | 2 | Low; best lead, unproven | same |
| Failure notes + two-frame actor | 0.377, 0.361 against 0.335, 0.348 | 2 v 2 | Low (+0.027) | alexchilton_gga-0-410 c0 |
| Model swap to Qwen4-35B-A3B FP8 | 0.358 (on 0.401 code), 0.352 (on 0.369 code) | 1 each | Low; no visible gain or loss | same |
| SAM2.1-tiny player tracker | mean 0.362 against 0.376 | 5 v 5 | Medium: no gain | same |
| Six add-ons to the 0.401 code: carried coach reasoning, winnable prompt, dead signature, motion arrows, turn exit on motion, 12 s lease | 0.360, 0.361, 0.341, 0.358, 0.373, 0.363 | 1 each | Low: none helps visibly | same |
| Event-driven re-plan | 0.354, 0.350 | 2 | Low | same |
| Bundle of fixes that helped locally | 0.311 | 1 | Low; a warning about local-only fixes | same |
| Always hold the fire key | 0.311 | 1 | Low | same |
| Nine small changes to the 0.350 code | 0.310-0.329; unchanged code re-read 0.325 | 1 each | Medium as a group: no effect | same |
| Settle cap 2.15 / 2.35 / 2.50 / 2.65 s | 0.372 / 0.374 / 0.386 / 0.353 | 1 each | Low: noise | dennis6886 |
| Settle 0.80 against 0.65 s | 0.420 against 0.359 | 1 pair | Low | dennis6886 |
| areebbb guard on another account | Below all four baseline reads | 2 | Low | dariushafshar_gga-0-371-0-344 |
| Specialists that raised the local score from 64.5% to 82.1% | LB mean slightly lower; versions average 0.350-0.367 | several | Medium: **local gain did not transfer** | evgendvorkin [topic 765426]; ctogaurav_gga-v52-universal c15 |
| Sample solvers only | 0.196 | 1 | Medium; idle elsewhere scores 0 | dariushafshar_gga-cpu-only c0 |
| Thinking cap 1500 | 0.374, with truncated controller code | 1 | Low | [topic 766900] |
| Gemma E4B / Lumine2 9B at 5 Hz / Lumine2 + Gemma 31B / + CPU perception | 0.027 / 0.092 / 0.114 / 0.123 | 1 each | Low individually. The spread is large | danielandresmiranda [topic 769714] |
| FN in that author's own harness | 0.098 | 1 | Low; suggests the harness matters as much as the model | [topic 769714] |

### 3.3 Local ablations

| Change | Effect | Sample | Trust | Source |
|---|---|---|---|---|
| Start step on, small Gemma | 0.604 / 0.610 against 0.365 / 0.496 | 11 jam games, 2 runs per arm | Medium | alexchilton header in kagglereds34_gga-ozertuu-0-429-repro c2 |
| Reaction delay, perfect off_line script | 0.825 at 0 s, 0.259 at 0.4 s, 0.118 at 1.25 s | One game | Medium | same |
| Planner delay | 224 / 43 / 42 points at 200 / 400 / 800 ms | One game | Low | evgendvorkin_gga-universal c112 |
| Cost of thinking | 0.1 s: 298 of 299 turns kept; 0.5 s: 100 turns/min; 1 s: 50; 3 s: 19 | Harness timing | High | haileycheng c15 |
| Strafing added to aim-and-fire | 305 / 520 to 3,095 / 2,630 points | Radius Raid, 2 matched 10-min pairs | Medium for that game | avazaku c0 |
| Coach-written "screen programs" overall | -0.0004 | 6 pairs of 90 s | Low | avazaku c0 |
| Actor latency 318 to 287 ms | 11 wins, 1 tie, 12 losses | 24 pairs | Medium: null | goodpjw2008 c1 |
| More controller time | No better | 128 v 119 pairs | Medium: null | goodpjw2008 c1 |
| Finding the player: "looks" against colour | 147/158 against 56/158 | Labelled frames | Medium | goodpjw2008 c1 |
| `s.me()` motion tracker | Never identified the player in about 22 requests | 10 jam games | Medium | goodpjw2008 c1 |
| Random opening | 5 wins, 3 ties, 4 losses | 12 | Low: null | goodpjw2008 c1 |
| GRPO + LoRA on Qwen4-35B, 40 steps | -0.024 (CI -0.112 to +0.057) | Local set | Medium: null, but very small training | alexchilton_gga-0-410 c0 |
| 4B model distilled from teacher scripts | -0.199, about 1 s slower | 20 games: 7 behind, 12 tied | Medium: negative | same |
| 2B to 35B base model | +0.23 | 10 held-out games | Medium | same |
| Best of several arms per game | +0.094, p = 0.119 | Local set | Low | same |
| Random against model, 1-minute runs | 0.550 against 0.510 | 19 games | Medium: short runs cannot rank agents | same |
| Two-frame actor | 40% slower, no gain | tiny_shop | Low | same |
| Reading the score from a crop | 54% correct, against 62% without | Local frames | Author calls it null; neither is reliable | header in kagglereds34_gga-ozertuu-0-429-repro c2 |
| Replay the known menu input after a game over | Title-screen time 47.3 to 15.0 s; games started 8.7 to 12.5; best score unchanged | 6 pairs, off_line | Medium | lucifer19 c39 |
| Paired A/B of an "improving" line of versions | -0.008 (CI -0.107 to +0.096), while the LB fell 0.130 to 0.076 | Paired local runs | Medium | danielandresmiranda [topic 769714] |
| Consistent choice of moving target | 29/48 to 45/48 hits | Synthetic | Low | kalidenaiarys c0 |
| Padding-aware coordinates | 15/42 to 42/42 clicks on target | Synthetic | High (geometry) | zacplischka_gga-why-a-valid-click-can-miss c11 |

### 3.4 What this adds up to

1. Nobody has shown a statistically reliable LB gain on top of the 0.388-family code.
2. Local gains have failed to transfer at least three times (evgendvorkin, alexchilton, danielandresmiranda). The local tests were short, few, unpaired or tuned on the same games.
3. The large effects are getting past the start screen, reaction delay, moving while firing, and knowing where the player is.

---

## 4. Best public agent: technical description

Source: `ozertuu_gga-agent-0-429` (34 cells). I compared it with `kagglereds34_gga-ozertuu-0-429-repro-credited-fork`; the cells are identical, with fork cell = original cell + 1. **Everything here was read from the source.** Latencies are claims from other notebooks. "Best" refers to the headline; its true level is about 0.365.

### 4.1 Startup (c6, c8, c10)

1. Install the harness kit. Create a Python 3.12 venv for the server, separate from the notebook's Python.
2. Unpack the prebuilt SGLang and CUDA kernel cache (`sgl-intel-prebuilt.tar*`) from `ozertuu/gga-0-397-sglang-cache-builder`.
3. Precache weights with 8 threads and launch the server in the background.
4. Warm up with 1024x640 and 1024x576 images.
5. Start the submission server by `SERVE_AT_S = 13.5 * 60` whether or not the model is ready. Scripted probes play until it answers. Relaunch a dead server up to twice.

Model ready after 372 s [areebbb c4] to 515 s [b05204047elias].

### 4.2 Server flags (c8)

`sglang serve` on port 8001, from `dfranzen/pennyroyal-v253`:

- Context 65536; max running requests **2**; memory fraction 0.94; chunked prefill 8192; max prefill 16384; CUDA graph max batch 2; page size 64.
- KV cache `fp8_e4m3`; dtype and Mamba state `bfloat16`; quantization `auto-round`; Mamba cache 16; Mamba radix `extra_buffer`; flashinfer backends; per-layer embeddings offloaded.
- `--reasoning-parser qwen3`, thinking preserved across turns, schedule `lpm`, image processing on CPU with PIL.
- Speculative decoding `NEXTN`: 3 steps, top-k 1, 4 draft tokens, `compressed-tensors` drafter, accept thresholds 1.0, hot-token map.

### 4.3 Actor (c10, c13)

- Greedy, thinking off, at most 56 tokens, stop at newline, 15 s timeout.
- One screenshot, long side 1024, JPEG quality 90, with a faint magenta 0-999 grid drawn on it.
- Prompt: brief, elapsed time, coach notes, last 4 inputs with the percentage of the screen that changed, and warnings (refused input, 3 or more frozen replies, a loop of 4 identical inputs, inputs known to do nothing on this screen).
- Output: one line in a small command language: `click`, `rclick`, `clicks X Y N`, `move`, `drag`, `scroll`, `tap KEY [N]`, `hold KEYS[+Mouse X Y] [MS]`, `wait`, `clear`, `type`, chained with `;`.
- An open-ended final hold lasts 1600 ms. A program is capped at 5000 ms.
- **Commit window:** the timed part of a program runs to its end, up to 1.5 s. Meanwhile the agent replies `skip`. A scene change above 0.22 or a refusal breaks it.
- Screen change is credited to the program that was running, not to the command just sent.

Measured: 331 ms at 768 px [b05204047elias]; about 250 ms at every image size from 512 to 1024 [alexchilton_gga-0-410 c0]. In practice each actor decision costs at least two grid points (400 ms).

### 4.4 Coach (c10, c13)

- One background request at a time. Thinking 2000 tokens plus the reply; temperature 0.6, top-p 0.95, top-k 20. If the reply is cut off or has no SCREEN field, a greedy non-thinking fallback runs.
- **Cadence:** every 15 s, or every 6 s while a controller plays. Also after at least 6 s when 3 replies were frozen, the scene changed by more than 0.22, or the inputs loop. Replies older than 75 s are dropped.
- **Context:** one conversation per game with its reasoning kept. Above 44,000 tokens it is cut to the last 3 exchanges; brief and journal go up front and older images are dropped.
- **Images:** about 8 s ago, 3 s ago and now (the last two after the first turn), plus a CHANGES image of the pixels that moved and the frame before a scene change.
- **Reply fields:** SCREEN, SCORE, LEARNED, PLAN, MODE, ACT, CODE. The journal keeps 8 replies, 400 characters per field, 4000 in total; the actor sees at most 450 characters per line.
- The prompt has a tactics list by genre, a COLOURS palette of the frame and the CONTROLLER status.
- After a scene change, late advice keeps its notes but cannot act (`coach_reply_can_act`).

Measured: about 20 s per call (n = 2) [areebbb c4]; other notes give 5-20 s.

### 4.5 Coach-written controllers (c13)

The coach writes `def control(s)`. It runs at every observation (5 Hz) with no model call and returns one command line, `''` (keep the current input) or `'DONE'`.

**API**

| Call | Meaning |
|---|---|
| `s.find((r,g,b), tol=30, min_n)` | Blobs of a colour, largest first |
| `s.moving()` | Blobs that changed since the last call |
| `s.me()` | The player, once its motion has followed the movement keys; else None |
| `s.nearest(blobs, x, y)`, `s.dist(a, b)` | Geometry |
| `s.lead(blob, 0.2)` | Predicted position; horizon at most 0.45 s, shift clamped to 100 units |
| `s.pixel`, `s.mem`, `s.t`, `s.shift`, `s.last` | Pixel, persistent dict, time, scene shift, last command |
| Blob fields | `x y w h n x0 y0 x1 y1 rgb static` (static = unchanged for 5 s) |

The view is reduced to a long side of 256 px, taking the pixel in each block that differs most from the background.

**Player tracker:** needs 10 clean observations, 3 key changes and a correlation of 0.75 after removing scene shift by phase correlation. Search radius 120 units.

**Safety**
- AST deny-list: no imports, `while`, classes, `with`, `global`, `yield`, or underscore attributes. Builtins are whitelisted.
- At most 3000 source characters, 20,000 executed lines and 120 ms per call.
- `ctl_trial` dry-runs new code on 3 frames before it may act.
- Dropped after 3 consecutive errors. Stops on a scene change above 0.22, a refused input, 8 calls without a changed pixel, 5 s without a command, or 75 s without renewal.
- An unchanged command is re-sent after 1 s. `CODE: keep` renews, `CODE: none` stops.

### 4.6 Turn mode (c13)

- Enabled when the coach writes `MODE: turns`, its ACT uses the mouse and no controller is running.
- ACT is played once. The agent waits 0.8 s, then for 3 still grid points or at most 3.0 s more, then asks the coach again. The fast actor is off.
- Control returns to the actor after 90 s without a coach reply. Motion of at least 0.8% with no input, 3 s after a move, is reported as "live".
- **Analysis:** the mouse condition excludes keyboard-only turn-based games, including roguelikes like blarglike.

### 4.7 Crop, unstick and start step

- **Crop (c13):** if the frame has a flat border (tolerance 20), crop to the game area with a 3% margin. It must remove at least 15% of the frame. Areas under 448 px are enlarged up to 3x. Turned off permanently once the border is not flat.
- **Unstick (c13):** after 6 frozen replies, every second reply is a scripted click, Enter or Space, only if the coach reads a menu. After 60 frozen replies, every eighth regardless.
- **Start step (c15-c19, from alexchilton):** the first frame with a layout within 3 s is taken as the menu. The screen still counts as a menu while 60% of that layout matches. Candidates come from the controls text (keys near "start", "play", "restart"; "any key" becomes Space) and a click grid. One is tried every 400 ms for 10 s, then every fifth step. It is active in the first 15 s or when the coach reports a menu, and it remembers what worked.
- **Restarts (c13):** a new game is detected when elapsed time falls or the description changes.
- **Sample games (c22-c28, c31):** routed to huikang's four scripted solvers.

### 4.8 Known defects to fix in a reimplementation

| Defect | Source |
|---|---|
| `tap 1` is read as a repeat count and sends nothing | goodpjw2008 c1; lucifer19 c11 |
| The start step can mistake play for the menu and hold the model off for up to 33% of decisions | goodpjw2008 c1 |
| A hit flash changes more than 22% of the screen and stops the controller | Source, `BIG_CHANGE` |
| Returning `''` for 5 s stops the controller, although the prompt recommends `''` | Source |
| Small objects vanish in the 256 px view | Source |
| Turn mode ignores keyboard-only games | Source |
| One click ended the whole program, so words were never typed into a field | alexchilton_gga-0-410 c0 (his own variant) |

---

## 5. Failure modes and gaps

### 5.1 Known failures by type of game

| Type | What goes wrong | Evidence |
|---|---|---|
| Start screens | Template click-centre fails on 2 of the 4 samples (asteroid: button is lower; cavebots: opens Credits) | haileycheng c15 |
| Opening seconds | Blind start clicks or probes cause a dead state within 20 s (protect_the_base, gravity_golf, glitch_blob, shapeblocks) | alexchilton_gga-0-410 c0: 4 of 12 games that never score |
| Dodging and aiming | No dodge or aim skill (refuel_factory, nine_lives, super_bunny, junojs) | Same: 4 of 12 |
| Shooters | Stands still while firing | avazaku c0 |
| One-button flyers | LLM scores 0; a model-free pilot reaches 0.97 | topic 770671 |
| Paddle, steering, line following | 400 ms delay loses most of the score even for a perfect policy | off_line delay test, 3.3 |
| Shop and management | Long action chains; the plan is older than the pickup; coach closes useful windows | alexchilton_gga-0-410 c0 (tiny_shop) |
| Word games | Field not cleared before typing | Same (decipherism) |
| Long builds | Progress too slow for 10 minutes | Same (master_13k_suns) |
| Turn-based with animation | A "waiting" detector mislabels 37% of real-time games | header in kagglereds34_gga-ozertuu-0-429-repro c2 |
| Game over | Time lost on title screens. Fixing it raised games started, not the best score | lucifer19 c39 |

Three more of alexchilton's 12 zero games were test-setup faults, not agent faults.

### 5.2 Gaps: what nobody has done well (analysis)

Reaching 0.6 means raising the hidden mean from about 0.15 to about 0.47. Prompt wording, thinking budgets and settle times have been searched heavily without a measurable gain.

1. **Reliable object perception for controllers.** Colour finds the player in 56 of 158 frames, and `s.me()` found it in none of about 22 requests. The appearance tracker finds 147 of 158, yet has only 2 LB reads.
2. **A prebuilt, tested skill library.** Today the coach writes code from scratch in a few seconds, under a 3000-character limit. Candidates: aim, lead, strafe, dodge, steer, one-button flight, jump timing, paddle intercept, grid search. The coach would pick a skill and bind its objects. lopure, flexonafft and lightningv08 have fragments; I found no published isolated test.
3. **Controller choice by evidence.** Replay candidates on recent frames, run short live trials, keep the best, roll back on loss. Current trials check only for errors.
4. **A policy that answers within about 130 ms.** Every public model reply misses the next grid point; only controllers and scripts make it.
5. **Safe openings.** Wait and read before clicking; never click blindly once play has begun.
6. **Training at adequate scale.** The public attempts are 40 GRPO steps and one 4B distillation. Their failure says little about a serious effort on many games with 2x RTX 5090.
7. **A trustworthy progress signal.** Score reading is right only about 54-62% of the time, which blocks bandits, rollback and online learning.
8. **Keyboard-only turn-based play**, which turn mode excludes.
9. **Trustworthy evaluation.** Use many games, full 10-minute runs, interleaved pairs, at least 3 repeats, bootstrap intervals and a held-out set ([topic 769714] recommends the same).
10. **Learning across games in one run.** Technically possible, but the rules question is unanswered [topic 770839].

**Solver work has no private value.** Sample solvers add up to 0.25 to the public score and nothing to the private one.

---

## 6. Test sets, datasets and model inputs

| Reference | Contents | Score readers | Licence |
|---|---|---|---|
| Competition package | 4 sample games | Ours in `src/ggalab/local_readers.py`; cavebots unscored | Reported as MIT [asteriospanoras c45]; repo README says not to share it with anyone who has not accepted the rules |
| `alexchilton/gga-open-jam-games-test-set` | 54 js13kGames entries plus tools | One per game. 33 have scoring calibration, 21 do not. References come from weak agents over 2 min, so do not treat them as human level | Per game: MIT, Apache-2.0, BSD, Unlicense [alexchilton_gga-open-jam-games-test-set-runner c0]. Includes a copy of off_line [topic 769714] |
| `teddybrown414/gga-practice-pack` | Used as a 14-game held-out panel by alexchilton and an 11-game set by PalakJain314159; total count not confirmed. Includes Radius Raid | Yes, but bounce_back, pulsegrid and a_dark_room score 0 for every agent: exclude them [topic 769714] | Described as open-licence; check each game |
| `evgendvorkin/gga-agent-benchmark-and-solver-library` | Trajectories, 10 solvers, benchmarks | Yes, own games | Not verified |
| `dariushafshar/gga-split-probe-results` | Submission probes that split sample and hidden scores | n/a | Not verified. **Worth downloading:** should hold a direct hidden-only score |
| `haileycheng/gga-public-leaderboard-snapshots` | LB history | n/a | Not verified |
| `asteriospanoras/gga-visual-guide-tables` | Tables behind that notebook | n/a | Not verified |

**Runtime inputs used by the public stack:** `dfranzen/pennyroyal-v253`, `dfranzen/intel-qwen3.8-flash-next-w4a16-autoround`, `dfranzen/albucino-qwen3-8-flash-next-drafter`, `carsonrodrigues/py312-portable`, `ozertuu/gga-0-397-sglang-cache-builder` (or the older `ozertuu/gga-sglang-jit-cache`). For Qwen4-35B: `huikang/qwen4-35b-a3b-fp8`, `huikang/sglang-qwen4-cu130`, `huikang/cuda-13-0-nvcc`. `huikang/gga-scripted-solvers` is reported private.

---

## 7. Reusable code and attribution

Kernel metadata does not state a licence. The entries below rest on text in notebooks. **Open each Kaggle page and confirm its licence before copying.**

| Code | Licence evidence | Useful parts |
|---|---|---|
| ozertuu_gga-agent-0-429 | Apache-2.0, stated by lightningv08 c35, damoonshahhosseini_gga-v1b c0 and kalidenaiarys | Whole stack |
| lopure variance notebook | Apache-2.0, stated by lightningv08 c35 | `template`, `projectiles`, `dodge_dir`, `lane_center`, `road_info`, debug overlay |
| goodpjw2008 (B19) | Apache-2.0, stated by damoonshahhosseini_gga-v1b c0 | "Looks" appearance tracker, digit-key fix, start-step cap |
| huikang_gga-public-solver | Apache-2.0, stated by sheroleg_gga-cpu-specialists c15 | Four sample solvers |
| nihilisticneuralnet, dennis6886 | Apache-2.0, stated by piloli_gga-privtop1 c0 | Planner/actor base |
| da-fr/arc-agi-3-solution (GitHub) | Apache-2.0, stated by goodpjw2008 c1 | Serving setup |
| kalidenaiarys_gga-0-360-upgrade-stage-2, avazaku relay | Embed the Apache-2.0 text for adapted code | Cycle memory; strafing |
| anhadmahajan06 graph loop | MIT claimed for original code, c1 | Architecture only |
| lightningv08, alexchilton, kindasomethin, kozykappa, flexonafft, areebbb, evgendvorkin, dosjannazirbayev | **No direct licence statement recorded** | Confirm first |

**Attribution chain for anything derived from the 0.429 code** (from its own credits, c0-c4): ozertuu, kindasomethin, kozykappa, lightningv08, dennis6886, dosjannazirbayev, areebbb, evgendvorkin, alexchilton (start step), huikang (solvers), nihilisticneuralnet, b05204047elias, dfranzen, and Tufa Labs (Duck harness).

**Recommended route (analysis).** Write our own agent under MIT. Keep any Apache-2.0 modules in a separate directory with their notices. Avoid a light fork: Rule C.14(a) makes it ineligible for a prize.

---

## 8. Evidence limits

- Rules and Overview pages were not available.
- Twenty notebooks that had not arrived in `research_raw/kernels/` were pulled individually and read outside the repo. Several others (including martynaplomecka starters, malyshevdanil, rishabhbafnaiiitd, roberttstevenson and most piloli variants) were not read; statements about them come from other notebooks.
- Most forks were compared by their markdown and key constants, not line by line.
- Scores come from authors' own reports. People publish good reads more often than bad ones, so single claimed scores are biased upward.
