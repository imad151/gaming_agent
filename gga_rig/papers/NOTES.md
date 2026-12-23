# Paper notes: Generalist Gaming Agent

Compiled 2026-12-22. 45 PDFs, indexed in `INDEX.csv`. "FN" = Qwen3.8-Flash-Next, "PG" = mean progress %, "SR" = success rate %.

**How these were read.** For AutoPILOT, SIGame, ViCoR, Scaling in Games and PlaySmith I read the main text (most of method and results).
For the other relevance 4-5 papers I read the abstract, the conclusion/limitations, and selected result tables or sections, not cover to cover.
Relevance 2-3 papers: abstract-level only. Recheck a number in the PDF before betting compute on it.
Almost all late-2026 items are preprints; numbers are the authors' own. Lines marked **Use** are my inference, not a paper's claim.

## 0. The benchmark itself (web, not a paper)

Source: generalistgaming.org, its FAQ, and `data/results.json` (updated 2026-11-21). The benchmark paper is "on arXiv soon"; I found no arXiv version.

- 32 games played in sequence in real time, with memory carrying over between games. The site's scale is 0 = doing nothing, 1 = the optimal score in 10 minutes, capped at 1. Human player = 0.701. (Our README line 88 says 1 = human level; that conflicts with the site.)
- Best listed agent: GPT-6.2 Astra, medium effort, 0.332. DeepSeek V4.1 Flash, high effort: 0.177. Taking the best run on every game separately gives 0.425 (my calculation).
- Per-game scores are very uneven: the best run scores above 0.5 on 8 of 32 games. The median run is below 0.05 on 18 of 32 games (my count).
- All 8 "decision models" (one forward pass, sampled action) score 0.032-0.060. The best is Jev 1.14 at 0.0595. Fast but unguided action selection does very badly here.
- Not comparable with the Kaggle public score: that averages 16 games including the 4 public samples, and these runs use the site's own harness.

## 1. Relevance 5

### 2611.28202 AutoPILOT (the paper the public notebooks cite)
- Method: each model call sends one action, an open-loop macro, or a Python controller `run(api)` that reads pixels and acts until a wake event (handoff, return, macro done, decision screen, scene change, 120 s timeout). No training.
- AFK-Bench, 120 browser games, real time, GPT-6.1 Sol: SR 68.6 vs 38.3 for VISTA; on "hostile" games 62.5 vs 16.7. GameWorld real time: 80.0 vs 42.9.
- Open models gain too, but reach less: DeepSeek-V4.1-Flash 39.2 vs 20.0, GLM-5.3-Flash 18.3 vs 3.3, Hy4-flash 32.5 vs 3.3. FN was not tested.
- Ablation: no controller 64.7 overall / 50.8 hostile; no macro 67.5; neither 45.8. Controllers that cannot read the screen still win 78 of 120 vs 83.
- Restarts matter most: on hostile games SR is 11.7 with no restart and 54.2 within 20. Higher effort helps here (Opus 5.5: 53.3 to 69.2).
- Caveat: the budget is 2000 s, not our 600 s. At 5 minutes only 30.8% of episodes were won. Metric is win/progress, not score. Code is "coming soon".

### 2611.24590 Think Offline, Act in Real Time (SIGame) - closest published setup to ours
- Method: Qwen3.8-27B writes, runs and revises a pixel program (numpy/OpenCV, optional OCR/segmentation services) over at most 8 one-minute runs and 256K output tokens. Compared with a trained real-time 2B controller (RTC-2B).
- GameWorld, 170 tasks: code 47.80 PG / 27.79 SR vs RTC-2B 30.90 / 12.65. Same 27B model on 31 hard tasks: code 32.3 vs 26.5 playing directly; the paired difference's 95% interval includes zero.
- Best of k independent runs: 47.80, 57.84, 62.44, 65.21 for k = 1..4. Four developers with peer review at the same budget: 59.82. Starting from one frame is as good as from a trajectory (32.26 vs 32.30).
- Training recipe: 2,522 js13k games filtered to 395 with a readable score; 31,626 teacher requests for SFT, then request-level GRPO. PG on 31 tasks: 5.08 base, 17.68 SFT, 21.82 RL (equal to the 27B teacher at the same 3 s setting). Episode-level GRPO showed no clear gain.
- Single-game weight tuning was poor: Stack height 1.75 to 3.25 of 30, while a hand-written RGB program finished 14 of 16 simulated games.
- **Use**: js13k pipeline as our training pool; best-of-k independent controllers rather than one long repair chain.
- Caveats: code results are the best submission per run. 256K tokens of thinking does not fit in 10 minutes on one stream, and developer thinking time is outside the 480 s game budget. The repo states no licence.

### 2611.18723 ViCoR - tested with our actor model
- Method: the main VLM writes a cheap Python *trigger* (template match, lead time) plus a one-line guide. When it fires, a no-thinking call of the same VLM sees a motion-annotated crop and acts or answers NONE. The best-scoring version is kept ("champion").
- All 34 GameWorld games, live clock, FN low effort (PG / SR): ViCoR 58.4 / 40.0; VISTA 53.4 / 35.9; plain computer-use 51.6 / 37.1; AgileThinker 42.8 / 28.2; Code-to-Control (standalone scripts) 37.1 / 21.2.
- Reasoning effort, live: VISTA *drops* from 36.6 to 26.0 PG at high effort; ViCoR *rises* from 41.9 to 48.1.
- Removing motion overlays from active-motion frames raised false dispatches to 73.9%. Champion retention: 42.0 vs 38.4 PG on unseen seeds, with large spreads.
- **Use**: a "visual veto" between trigger and key press; draw velocity vectors on the actor's frame; always keep and restore the best controller.
- Caveats: the component ablation gaps in PG are small (33.0 vs 31.3-32.0) and inside the error bars; SR and runtime differ more. No code found.

### 2610.28698 Scaling in Games (GameScaling)
- Method: 120 continued-pretraining runs, Qwen3.5 0.8B-27B, 50-1,600 h of (mostly human) gameplay, evaluated from seen to distant games.
- GameWorld (2D browser games, real time): 9B 27.7 base vs 27.8 trained; 27B 25.2 vs 24.8; 2B 16.3 vs 20.0; 0.8B 15.1 vs 22.5. The held-out-game loss gain is already reached at 50 h, then loss rises slightly.
- In 3D games gains are large (27B Minecraft 9.3 to 54.0, paused). In real time the small models beat frontier models on Minecraft and Doom.
- **Use**: do not spend our GPUs on cloning commercial-game video. The weights (Apache-2.0; 200 ms chunk of six 33 ms steps) are a possible fast policy for first-person 3D games only.

### 2611.37849 Apprentice
- Method: scripted experts reading game state generate demos, then act as step-level judges during on-policy training. Qwen3.5-4B, 9 browser games, 45 tasks.
- SR / PG: base 4.7 / 26.2; SFT 43.3 / 67.8; full 57.8 / 81.3; the strongest open VLM baseline is 39.7 SR points lower.
- Cheap, reusable ablations: predict action first, then rationale, and decode only the action: SR 43.3 vs 33.1 (reason first) vs 23.1 (action only). Token-mean loss costs 16.9 SR points. One previous step of history was best; 8 hurt.
- Caveats: trained and tested on the *same* nine games; the authors leave unseen games to future work. The game is paused every 50 ms. Used 8 H200s.

### 2612.08999 The Idea Gap - failure analysis of an FN agent
- Method: replays 35 failed ARC-AGI-3 level attempts of the strongest public open agent (FN based) and changes one thing at a time.
- In 22 of 35 the agent had the mechanics right but never found the key idea. Telling it the idea: 116 vs 90 of 157 levels cleared, full-game score 48.96 to 66.06.
- More time works: stuck-level clears go from 5 to 11 at 15 minutes to 21 at 60. Self-written ideas *lowered* clears (76 vs 90). Prompting, context handling, effort and a cross-game library gave no measurable change.
- Raising parallel streams from 10 to 12 cut tokens per game from 175k to 155k and the score from 48.96 to 42.87 (p 0.068).
- **Use**: protect coach token throughput; don't add free-text "insight" stages without an ablation. Repeat runs: per-game SD was a median of 16 points.
- Caveat: turn-based grid puzzles, not real-time games.

### 2611.35702 PlaySmith
- Method: build an Observer (VLM labels + GroundingDINO + SAM, then a YOLOv8n detector), measure action-conditioned displacement (ACD) per tracked object, write a Predictor, then plan by short rollouts.
- 8 browser arcade games, DeepSeek V4.1 Flash: normalized return 0.299 vs 0.103 for direct play; 0.293 vs 4.526 s per step. With Qwen3.8-Flash the build scores only 0.220; GPT-6.1 Sol 0.706.
- ACD is simple: compare displacement distributions across actions (Kolmogorov-Smirnov distance plus a minimum effect) to find what the player controls.
- **Use**: run a 10-20 s scripted key probe at game start and hand the coach a table "key -> which blob moves, how far, with what delay".
- Caveats: each build uses 4 training + 2 development episodes and trains a detector, on an A100; one build per model entry; 0.29 s per step misses a 200 ms grid.

## 2. Relevance 4

### 2611.30771 GameDojo
- 120 reconstructed boss fights in 20 games; coding agents wrote the games and the state-reading expert scripts (99.83% win rate), giving 600 h of data.
- Qwen3.5-4B after 240 h SFT (paused, average PG): 3.04 to 42.92. In real time every evaluated frontier model scores below Random.
- Transfer: training on 12 bosses from 2 games added 15.39 / 14.48 PG points on unseen 2D / 3D games (paused, easy). Source choice matters: Terraria-only training lost 1.05-5.10 points on other 3D games.
- **Use**: best evidence that scripted-expert data transfers across games. Research materials are for non-commercial use; check before entering a prize competition.

### 2611.11136 Script2Play
- A coding agent generates games, tasks, verifiers and state-reading experts; Qwen3.5-4B is cloned on 150.3 h (Minecraft, Roblox) with no human play.
- OpenHA average 69.6 vs 64.5 for Game-TARS MoE-mini (~22,000 h). Zero-shot on five UE5 games (paused): 0.640 vs 0.361 for GameScaling-9B.
- **Use**: diverse generated games + privileged experts beat raw hours. Caveat: 3D, instruction-following tasks; a Minecraft-only variant scored just 0.028 on UE5. Weights are public with no licence stated.

### 2612.02332 Lumine 2
- Qwen3.5-9B trained on 10,000+ h across 134 PC games. 200 ms action window, optional thought. Weights and engine Apache-2.0.
- Serving: 156 ms per 20-token action turn at 123K context on an RTX 5090 (from 745 ms unoptimized), 100 ms on one H100, via in-place KV cache edits, speculative drafting and FP8.
- **Use**: the serving engine is the main prize, showing a 9B VLM can meet a 200 ms budget with long history. RTX Pro 6000 speed is not reported. Caveat: AAA 3D training data; no browser-game results seen.

### 2604.07429 GameWorld
- 34 browser games, 170 tasks, state-based scoring, paused by default. Novice human: 55.3 SR / 64.1 PG under a 100-action cap.
- Real-time variant: Qwen3-VL-30B and 235B both reach only 32.9-34.0 PG. Adding 1-2 rounds of memory did not help the 235B model (30.0-30.6).
- **Use**: our best public validation set, since AutoPILOT, SIGame, ViCoR and GameScaling all report on it. The harness is Apache-2.0; the games repo states no licence.

### 2610.02200 VISTA
- Lossless screenshot archive the model can re-inspect and crop, plus notes; one action per call. ARC-AGI-3 public set: Opus 5.0 from 40.68 to 100.00.
- In real time it adds nothing over a plain harness (38.3 vs 38.9, measured in 2611.28202).
- **Use**: frame re-inspection for the coach only, mainly for turn-based games. The authors cannot rule out public-game contamination.

### 2611.31974 Coding4Games
- 12 coding agents write standalone programs for 15 modern games. The best program per game beats the strongest GUI agent on 13 of 15.
- Average scores: GPT-6-Astra 52.6, Qwen3.8-Flash 31.6 (4th), Qwen3.8-27B 12.5; human 97.2.
- Self-testing often fails to fix the bug it exposes. **Use**: supports the larger model as controller author. Caveat: stepped execution and 1M-50M token budgets, far above ours.

### 2603.03329 AutoHarness
- Gemini-2.5-Flash refines code from environment feedback, using tree search with Thompson sampling. Eliminates illegal moves in 145 TextArena games; the pure-code policy beats GPT-5.2-High's average reward on 16 one-player games.
- **Use**: Thompson sampling over controller variants. Caveat: offline, per-game, text state.

### 2607.14169 When a Verified World Model Still Loses
- A generated game model can pass a 100% transition-accuracy check and still lose at play, because rare decisive rules were never sampled. More example data did not make the LLM infer an omitted rule.
- **Use**: accept a controller on real score, never on replay accuracy or a dry run; state death/score rules explicitly. Caveat: board and card games.

### 2605.05138 and 2607.15439 Executable world models for ARC-AGI-3
- First paper: 58.12% mean RHAE with GPT-5.5 on 25 public games using a verified Python world model.
- The follow-up ablation: model strength and effort often matter more than the harness variant. A plain-text hypothesis beat the unverified executable model with GPT-5.5 (58.85 vs 51.16, high effort); exact replay verification ranked first but cost much more.
- **Use**: don't force a simulator; reserve it for deterministic turn-based games. Public games only.

### 2511.04898 Real-Time Reasoning Gym (AgileThinker)
- A reactive thread reads the partial reasoning of a parallel planning thread. As load rises: 0.88 to 0.50, vs 0.89 to 0.15 reactive only. As time pressure rises: 0.90 to 0.58, vs 0.92 to 0.05 planning only.
- **Use**: stream the coach's unfinished thoughts to the actor. Caveats: three text-state games, DeepSeek models, token-based clock. In ViCoR's pixel test with FN it scored *below* plain computer-use (42.8 vs 51.6).

### 2606.24470 The Latent Bridge
- Trains only a projector from a slow 8B reasoner into a frozen fast 9B model. Beats a text channel on 2 of 7 Atari games (+57%, +28%), ties on 5.
- The slow model helps only where its advice already beats fast play; on several games fast-only beats both. **Use**: per game, test "coach notes on vs off". 12 episodes per cell.

### 2611.26007 System-One RSI
- A 27B decision model outputs visual features, a rule controller acts, and a reasoning agent relabels episodes and LoRA-tunes between rounds. Snake mean 1.30 to 7.35 (20 episodes per version); one Wukong fight 0% to 66.7% wins (10 of 15).
- **Use**: the VLM as a *feature extractor* for controllers. Caveat: few episodes, known games; I did not confirm that a tuning round fits in 10 minutes.

### 2612.01153 VIMC (in-context RL with TabPFN)
- Ranks actions from frozen image features and observed returns, no gradient steps. MiniGrid 73.05% success vs 7.81% for an earlier method.
- Caveat: end-to-end time is about 3.8 hours, with a 9.9 s update at full context. Not usable as is in 10 minutes.

### 2611.12324 MechEval / WARC
- Test-time training of a world model triples a graph explorer's efficiency on unseen ARC-AGI-3 games, but only from 0.17 to 0.52 on a 0-100 scale; the criterion is learning within 100 exposures per mechanic.
- **Use**: evidence against neural world models learned inside our 10 minutes.

### 2610.07127 PlaySuite
- 5,734 itch.io/PyWeek games (Pygame, HTML5, Godot, Unity) with a video-LLM judge. Best open models reach at least partial progress in about 20% of itch.io runs. Lowest genres listed: Adventure 9.5%, Puzzle 10.0%.
- **Use**: nearest match to "jam-style" games. The dataset page still says "coming soon", with non-commercial terms. Paused clock.

### 2611.24651 Piccolo
- Vision decision models, 0.8B-27B, Apache-2.0: probabilities over listed options in one pass. Strong on decision benchmarks; games are shown as examples, and I saw no game scores.
- **Use**: a cheap yes/no gate ("game over?", "menu?", ViCoR-style veto). Not a player: see the decision-model scores in section 0.

### 2511.16719 SAM 3 and 2501.07256 EdgeTAM (perception)
- SAM 3: text-prompted detection, segmentation and tracking; 30 ms per image on an H200, near real time for about 5 objects. Custom licence, gated download.
- EdgeTAM: SAM 2-style tracking from a click or box; 150.9 FPS on an A100 with torch.compile, vs 64.8 for SAM 2-B+. Apache-2.0.
- **Use**: SAM 3 once per scene to name objects, EdgeTAM or colour blobs per frame. Neither paper's results I read cover game sprites; both compete with the LLM for the GPU. Benchmark first.

## 3. What the evidence says

**1. Model-written controllers plus restarts are the largest measured lever.** Measured: 68.6 vs 38.3 SR (2611.28202); code beats a trained controller 47.80 vs 30.90 PG (2611.24590). Inference: the public recipe has the right shape; the gains left are in how many good attempts fit into 600 s.

**2. Code alone is not enough with our model.** Measured: with FN, standalone scripts scored 37.1 PG live, below plain play at 51.6; hybrid ViCoR got 58.4 (2611.18723). This conflicts with finding 1's SIGame result, which used the 27B model, 8 revisions and best-submission scoring. Inference: keep three modes (act, macro, controller), choose per game, fall back quickly.

**3. Independent attempts beat long repair.** Measured: best of four 65.21 vs 59.82 for a cooperating team at equal budget; second run +10.04 points (2611.24590). Inference: have the coach write 2-3 *different* controllers early and pick by real score, with a bandit. This suits best-score-counts games.

**4. Keep the champion.** Measured: retained best version 42.0 vs 38.4 PG for the last version on unseen seeds, wide spread (2611.18723). A model that passes checks can still lose (2607.14169). Inference: roll back automatically whenever a revision scores lower.

**5. Think hard in the background, never in the action loop.** Measured with FN, live: high effort hurts turn-by-turn play (36.6 to 26.0) and helps when reflexes act (41.9 to 48.1) (2611.18723). Parallel streams can reduce the score (2612.08999, p 0.068). Inference: tune the actor/coach GPU split by score, not by throughput.

**6. Motion must be shown explicitly.** Measured: without motion overlays, 73.9% false dispatches on active-motion frames (2611.18723); one previous step suffices and 8 hurt (2611.37849). Inference: send the current frame with drawn velocity vectors instead of many frames.

**7. Cloning human gameplay does not transfer to 2D browser games.** Measured: GameWorld 27.7 to 27.8 at 9B, real time (2610.28698). Inference: NitroGen, Open-P2P, Lumine 2 and GameScaling are unlikely to help except in first-person 3D games.

**8. Scripted-expert and score-reward training on many small games does transfer, modestly.** Measured: +15 PG on unseen 2D games (2611.30771); 5.08 to 21.82 for a 2B model on separate games (2611.24590). Inference: if we train, use js13k-type games and generated games with state-reading experts, output action first, and weight the action tokens (2611.37849). No paper shows a small trained actor beating a strong hybrid harness, and none shows LoRA on FN helping.

**9. A larger share of failures may be missing ideas than missing facts.** Measured on puzzles: mechanics right, idea missing in 22 of 35; self-written ideas lowered clears (2612.08999). Inference: a compact, human-written genre playbook in the prompt is worth testing, although a cross-game library showed no gain there.

**10. Probe controls at the start.** Measured: displacement-per-action records improved prediction and control in PlaySmith (2611.35702); learned controllability helped Atari exploration (1811.01483). Inference: automate it in code in the first 10-20 s. The time cost in our setting is untested.

**11. Learning network weights inside the 10 minutes is not supported.** Measured: hours for VIMC (2612.01153), tiny absolute gains for WARC (2611.12324), 1.75 to 3.25 of 30 for single-game tuning (2611.24590). Inference: adapt programs and their parameters, not weights.

**12. Decision models are gates, not players.** Measured: 0.032-0.060 on this benchmark (section 0). Inference: use a small one for game-over, menu and veto checks only if it is faster than the actor.

### Suggested first experiments (inference)
1. Champion/rollback plus a bandit over 2-3 independent controllers, against the current single-controller coach.
2. Automatic key probe with an ACD table in the coach prompt.
3. Motion-annotated actor frame, against two raw frames.
4. Trigger + visual veto as a fourth execution mode.
5. Only then: action-first SFT on js13k/generated games, with whole games held out, judged on GameWorld in real time.

Run each on several seeds: published per-game spreads are large enough to hide gains of this size.

## 4. Not verified
- No arXiv paper for this benchmark, and no code release for AutoPILOT/AFK-Bench, ViCoR, PlaySmith or Apprentice, was found.
- Topic gaps: I found no paper on rewards from an OCR'd score, or on bandits over policies for best-of-episode scoring in games. Finding 3's bandit is our own extension.
- No paper measured the RTX Pro 6000, or FN at our ~130 ms deadline.
- Whether each licence is acceptable under the Kaggle rules was not checked.
