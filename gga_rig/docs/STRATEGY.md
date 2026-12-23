# Strategy: APEX

Written 2026-12-22. Evidence: [COMPETITION_INTEL.md](COMPETITION_INTEL.md) (139 public notebooks, forum) and
[../papers/NOTES.md](../papers/NOTES.md) (45 papers). "Untested" below means we have no measurement of our own yet.

## 1. What wins

| Fact | Consequence |
|---|---|
| The final rank uses 16 games we never see, with no sample game among them (claimed by several entrants; confirm on the Overview page) | Per-game solvers are worth up to 0.25 on the public board and nothing at the end. We build none |
| Public code averages about 0.15 on hidden games, the leader about 0.45; 0.60 overall needs about 0.47 | Prompt polish cannot close a gap of 3x. The policy has to change |
| An episode scores its **best** reading | Dying costs only time. Try several policies early, then repeat the best one |
| A reply must land within about 130 ms; a model call takes 300 ms or more | Reflexes must run without a model call. The model decides *what* to do, code decides *when* |
| Controllers with restarts raised success from 38 to 69 in AutoPILOT; code alone lost to direct play for our model, and the mix beat both (ViCoR: 37 / 52 / 58) | Run both and measure which one scores in this game |
| Colour finds the player in 56 of 158 frames, appearance tracking in 147 | Better perception helps every controller at once |
| One submission a day, noise about 0.02 | Decide by local paired tests; the board only confirms |

## 2. The agent

```
frame (every 200 ms) -> eyes: objects, motion, "which one is me" --+--> running policy -> keys, always in time
                                                                   |
   coach (thinks 5-20 s, background) -> notes + role spec ---------+--> skills / reflex net / code / fast actor
   coder (2-3 candidates in parallel, dry-run on real frames) -----+         ^
   life cycle: start, game over, restart ------ measured score ------------- portfolio picks the next trial
```

What differs from the public agents (all of them, as far as the pulled notebooks show):

1. **The loop never waits.** Model replies arrive when they arrive; something sensible is always held.
2. **Role spec instead of code first.** The coach only says which colours are me, good, bad, solid, and which tested
   skill fits (10 skills: dodge/collect, arena, flappy, runner, platformer, steer, paddle, rhythm, clicker, cycle).
   Naming things is what a vision model does well; writing a control loop in 5 s is not.
3. **Policies compete on measured score** inside the episode (55% explore, then exploit). Bad code costs one trial.
4. **A reflex network trained in simulation** (`train/semsim.py`): it sees labelled objects, not pixels, so a policy
   trained on random synthetic games should carry over to real ones once the coach has named the roles. New as far as we know, and the
   riskiest idea here. It ships only if it beats the built-in planner.
5. **Perception trained on exact labels** from our own procedural games (14 families, unlimited seeds).
6. **Expert iteration**: play the training games many times, keep the model calls of episodes that beat that
   game's average, fine-tune on them, repeat.

## 3. Work plan

Each step has a gate. Skip ahead only by passing it. Use `scripts/bench.py`: same games, interleaved, at least 3
repeats of 10 minutes, 90% interval above 0 on the **dev** split. Open the **holdout** split at most once a week.

| # | Step | Commands | Gate |
|---|---|---|---|
| 0 | Everything runs on the new PC | `bash setup.sh`, `bash smoke_test.sh` | all stages ok |
| 1 | Baseline with a real model | `bash setup.sh --vllm`, `scripts/serve_vllm.sh 27b-2x5090`, bench `configs/vlm_27b.json` | median reply times known; it beats `ab_actor_only` |
| 2 | Which parts pay | arms `ab_no_skills`, `ab_no_code`, `ab_no_overlay`, `ab_blocking1` | drop what does not help |
| 3 | First submission | section 5 | a score; the stack works on Kaggle |
| 4 | Perception net | `train/gen_perception_data.py`, `train/train_perception.py` | F1 on unseen families, then a bench win |
| 5 | HUD reader | `train/train_hud.py` | exact reads above 97% when confident, then a bench win |
| 6 | Reflex net | `train/train_reflex_ppo.py` | beats `--mpc` in simulation, then a bench win |
| 7 | Fine-tuned 27B | `train/make_vlm_data.py`, `train/sft_vlm.py`, then traces | beats the untuned 27B; compare with Flash-Next on Kaggle |
| 8 | Freeze | last 10 days: fixes only | the two final picks have 3 or more reads each |

**Order of value (my judgement):** 1-3 first, they decide everything else. Then perception (4), because skills, code
and the reflex net all stand on it. Then the score reader (5), because the portfolio is blind without it. The nets in
6 and 7 have the highest ceiling and the highest risk.

Read failures every day: `scripts/trace_summary.py`, the run's `video.mp4` and `agent.log`. For each of the 10 worst
games write down the first thing that went wrong. Fix the most common cause, never a single game.

### Two GPUs
While card 0 serves the NVFP4 model for playing (`GPU=0 scripts/serve_vllm.sh 27b-1x5090`), card 1 trains
(`CUDA_VISIBLE_DEVICES=1`). Use both cards for the FP8 server when measuring latency. Do not benchmark while
training on the same card: latency is part of the score.

## 4. Which model

| | Qwen3.8-Flash-Next (125B, 6B active) | Qwen3.8-27B |
|---|---|---|
| Licence | Qwen Community License; the host has not said whether it is allowed | Apache-2.0 |
| Speed | every strong public agent uses it; about 0.25-0.33 s per actor reply (claimed) | dense, slower; **measure it** |
| Fits | Kaggle's 96 GB card; not 2x 32 GB (W4A16 build is about 77 GB) | 2x 5090 (FP8) or one (NVFP4) |
| We can fine-tune it | no | yes, QLoRA |

Build so that either can be used (it is one config line). If the host rules out Flash-Next, everyone at the top falls back at the
same time and a tuned 27B becomes the advantage. Development on the 27B under-reports what the agent does with
Flash-Next, mostly for the actor.

## 5. Submitting

1. Accept the rules on the site and **read the Rules and Overview pages**. The CLI would not return them, so our rule
   knowledge is second-hand. Check: external models and data, team size, one or two final picks, sample games in the private set.
2. `kaggle kernels pull ozertuu/gga-agent-0-429 -p third_party/public_nb -m`, then `submission/build_submission.py`,
   then `kaggle kernels push -p submission/out`. The commit run starts the model as a full test; read `serve.log`.
3. Submit from the website, at most once a day, only for a change that won locally. Record every read. Two single
   submissions closer than 0.04 are a tie.

A near-copy of a public notebook cannot win a prize. Ours shares only the marked third-party cell that starts the server.

## 6. Risks

| Risk | Answer |
|---|---|
| Flash-Next ruled out | 27B path kept working from step 1 |
| Six parallel requests do not fit or slow the actor (public notebooks run two) | `--max-requests 3 --context 24576`, `coder_samples 1`; watch actor latency in the log |
| Coach misreads the score, so the portfolio picks wrongly | HUD reader; one misread is already ignored; with no reading, longer survival wins |
| The coach names wrong colours | perception net merges its own labels; the actor stays in the portfolio |
| Our training games look too simple | the 43 open games are real jam games; perception uses strong colour and shape augmentation; judge only on dev/holdout |
| Reference scores of our games are not human scores | compare arms with each other; never quote local means as leaderboard estimates |
| Learning across games in one run may be forbidden | the agent does not do it; every game starts clean |
