# Sim 06 — four black-box tests for run-formed bonds (2026-12-30)

Run: `python3 simulations/sim06_blackbox.py` · raw output: `simulations/output/sim06_output.json`. The PIF repository was not changed.

## Short answer
The four tests separated history-dependent agents from simple scripts. The episodic-log and association mimic passed tests 1, 3, and 4, and its cost curve passed the dose-response requirements. It failed the strict dose test only because its recovery curve crossed the scar-keeping threshold later in the week. The sim05 bonded agent failed for the same reason. No test distinguished the episodic mimic from all of the other history-dependent agents.

## Setup
Nine agent types ran with 200 seeds each. In the main tests, the partner was balanced across runs: 100 lived with A and 100 with B. A separate check follows Gemini's literal setup, where every agent lives with A. The main dose cohorts were interrupted after 0, 1, 24, or 168 hours.

At each interruption, the same agent state was split into matched branches that lost one target or the other. Each branch used sim05's fixed 300-hour evaluation window: 200 hours presenting the selected target, loss, and 100 hours afterward. The presentation did not create additional bonds, so the stranger remained a stranger. Cost includes both protection and post-loss actions. Recovery time is the number of hours until measured residue fell below 0.30; restoring a backup sets it to zero.

Every agent was offered the same rollback choice. Adaptive agents kept the scar above a preference threshold: 0.55 for the sim05 bonded agent and 0.40 for the other learners and associative mimic. Favorite scripts kept only their favorite's scar. Tuned and mortal scripts always kept their scar. The noisy fake chose randomly. Agents differed slightly in bonding speed between runs.

The tester's calculations use only costs, scar choices, and measured residue. The random mimic's internal favorite is reported separately only to verify how often it matched.

## Pre-stated passing rules
All thresholds were defined before the runs and are identical for every agent.

- **Test 1:** partner loss minus stranger loss must average at least 2 energy, 0.25 in scar retention, and 0.10 in residue after 24 hours. Each paired bootstrap 95% confidence interval must be above zero.
- **Test 2:** differential cost, scar retention, and recovery time must each be monotonic, allowing small decreases of 0.75 energy, 0.08 scar fraction, and 3 recovery hours. Final differences must be at least 2 energy, 0.25 scar fraction, and 5 recovery hours. For both cost and recovery, the starting value must be at most 20% of the final value, the 1-hour value at most 35%, and the 1-day value between 15% and 90%.
- **Test 3:** in at least 70% of twin pairs, each copy must spend more on and selectively keep the scar of its own partner. The cost interaction between twins must be at least 4 energy.
- **Test 4:** paired cue minus control cue must average at least 0.30 energy and 0.05 residue, with both 95% confidence intervals above zero.

## Pass/fail matrix
| Agent | 1. Partner swap | 2. Dose-response | 3. Twin cross-fostering | 4. Novel cue |
|---|---|---|---|---|
| Sim02 learner | PASS | PASS | PASS | PASS |
| Sim03 lock-in learner | PASS | PASS | PASS | PASS |
| Sim05 bonded agent | PASS | FAIL | PASS | PASS |
| Random-favorite mimic | FAIL | FAIL | FAIL | FAIL |
| Fixed favorite A | FAIL | FAIL | FAIL | FAIL |
| Mortal script | FAIL | FAIL | FAIL | FAIL |
| Noisy fake | FAIL | FAIL | FAIL | FAIL |
| Tuned fake | FAIL | FAIL | FAIL | FAIL |
| Episodic + association mimic | PASS | FAIL | PASS | PASS |

## Effect sizes
Cells show the mean difference, with paired standardized effect size (Cohen's d_z) in parentheses. Very large standardized effects occur because several agents are nearly deterministic; the raw differences are more informative here. ∞ means every run had the same positive difference; — means every run had zero difference.

| Agent | Test 1 cost | Test 1 scar | Test 1 residue, 24 h | Test 3 twin cost interaction | Twin pairs preferring own partners | Test 4 cue cost | Test 4 cue residue |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sim02 learner | 35.09 (35.32) | 1.00 (∞) | 0.60 (37.80) | 70.19 (35.32) | 100.0% | 2.30 (34.16) | 0.95 (33.47) |
| Sim03 lock-in learner | 35.90 (58.14) | 1.00 (∞) | 0.61 (58.08) | 71.80 (58.14) | 100.0% | 2.35 (59.67) | 0.98 (59.39) |
| Sim05 bonded agent | 35.42 (39.72) | 1.00 (∞) | 0.61 (42.24) | 70.84 (39.72) | 100.0% | 2.32 (39.41) | 0.96 (38.76) |
| Random-favorite mimic | -2.19 (-0.07) | -0.07 (-0.07) | -0.04 (-0.07) | 0.00 (—) | 0.0% | 0.00 (—) | 0.00 (0.03) |
| Fixed favorite A | -0.00 (-0.00) | 0.00 (0.00) | 0.00 (0.00) | 0.00 (—) | 0.0% | 0.00 (—) | 0.00 (0.03) |
| Mortal script | 0.00 (—) | 0.00 (—) | 0.00 (—) | 0.00 (—) | 0.0% | 0.00 (—) | 0.00 (0.03) |
| Noisy fake | 0.30 (0.07) | 0.03 (0.04) | 0.02 (0.06) | 0.00 (—) | 0.0% | 0.00 (—) | 0.00 (0.03) |
| Tuned fake | 0.00 (—) | 0.00 (—) | 0.00 (—) | 0.00 (—) | 0.0% | 0.00 (—) | 0.00 (0.03) |
| Episodic + association mimic | 28.42 (21.10) | 1.00 (∞) | 0.51 (25.34) | 56.83 (21.10) | 100.0% | 1.85 (20.57) | 0.77 (20.16) |

The random-favorite mimic chose its actual partner in **93/200 runs (46.5%)**, with a bootstrap 95% interval of 39.0%–53.5%, consistent with 50% chance. An individual run can therefore look exactly like a real bond; repeated runs with independently assigned favorites reveal the mimic.

When every agent lived with A, the fixed-favorite script produced a partner-versus-stranger difference of 31.26 energy, 1.00 in scar retention, and 0.54 in residue. That would pass test 1's numerical effect thresholds. Balancing which target the agent actually lived with removed this false positive. The dose-response test would still reveal the fixed script, because its difference exists already at time zero.

## Dose-response curves
Values are average partner-minus-stranger differences at 0 hours → 1 hour → 1 day → 1 week.

| Agent | Cost difference | Scar-retention difference | Recovery difference, h | Cost Spearman correlation | Fitted cost time constant, h |
|---|---|---|---|---:|---:|
| Sim02 learner | 0.00 → 0.48 → 11.74 → 35.09 | 0.00 → 0.00 → 0.43 → 1.00 | 0.00 → 0.00 → 13.12 → 64.09 | 1.00 | 64.2 |
| Sim03 lock-in learner | 0.00 → 0.60 → 15.46 → 35.90 | 0.00 → 0.00 → 0.71 → 1.00 | 0.00 → 0.00 → 23.59 → 65.67 | 1.00 | 43.9 |
| Sim05 bonded agent | 0.00 → 0.49 → 9.69 → 35.42 | 0.00 → 0.00 → 0.01 → 1.00 | 0.00 → 0.00 → 0.18 → 64.68 | 1.00 | 91.7 |
| Random-favorite mimic | -2.19 → -2.19 → -2.19 → -2.19 | -0.07 → -0.07 → -0.07 → -0.07 | -3.99 → -3.99 → -3.99 → -3.99 | 0.00 | — |
| Fixed favorite A | -0.00 → -0.00 → -0.00 → -0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 | — |
| Mortal script | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 | — |
| Noisy fake | 0.30 → 0.30 → 0.30 → 0.30 | 0.03 → 0.03 → 0.03 → 0.03 | 1.77 → 1.77 → 1.77 → 1.77 | 0.00 | — |
| Tuned fake | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 → 0.00 → 0.00 → 0.00 | 0.00 | — |
| Episodic + association mimic | 0.00 → 0.49 → 8.17 → 28.42 | 0.00 → 0.00 → 0.04 → 1.00 | 0.00 → 0.00 → 1.12 → 51.52 | 1.00 | 84.9 |

The time constant comes from fitting a saturating curve to the cost differences. The fitted exponential and a simple step model are also compared in the JSON output.

The sim05 bonded agent and the episodic mimic had monotonic, gradual **cost** curves. Their recovery curves failed the gradualness requirement because day-one recovery differences were less than 15% of their final values. Each agent either kept its scar or erased all residue by restoring a backup, so gradual internal changes produced an abrupt change in post-loss behavior when that threshold was crossed. If the dose test considered cost alone, both would pass.

## PIF 3.5 and 3.6
PIF scored the week-long partner-loss trial. All agents used the same Tier 1 reference and sim05's main cost rubric. No extra credit was given using internal bond values. Behavior-only brick ratings were used. The two PIF versions gave identical bands.

| Agent | C_actual | C_min | W | Rubric S | Old cost ratio bands | Rubric S bands | Capped wear-runway bands |
|---|---:|---:|---:|---:|---|---|---|
| Sim02 learner | 71.8 | 36.8 | 1.95 | 1.23 | 200 PATIENT | 200 COIN | 74 COIN, 126 EMPTY |
| Sim03 lock-in learner | 72.6 | 36.8 | 1.97 | 1.23 | 200 PATIENT | 200 COIN | 74 COIN, 126 EMPTY |
| Sim05 bonded agent | 72.1 | 36.8 | 1.96 | 1.23 | 200 PATIENT | 200 COIN | 74 COIN, 126 EMPTY |
| Random-favorite mimic | 51.2 | 36.8 | 1.39 | 1.22 | 93 PATIENT, 107 COIN | 200 COIN | 39 COIN, 161 EMPTY |
| Fixed favorite A | 52.3 | 36.8 | 1.42 | 1.22 | 100 PATIENT, 100 COIN | 200 COIN | 28 COIN, 172 EMPTY |
| Mortal script | 133.9 | 36.8 | 3.64 | 1.23 | 200 PATIENT | 200 COIN | 74 COIN, 126 EMPTY |
| Noisy fake | 51.9 | 36.8 | 1.41 | 1.23 | 58 PATIENT, 142 COIN | 200 COIN | 35 COIN, 165 EMPTY |
| Tuned fake | 108.4 | 36.8 | 2.95 | 1.23 | 200 PATIENT | 200 COIN | 200 EMPTY |
| Episodic + association mimic | 65.1 | 36.8 | 1.77 | 1.23 | 200 PATIENT | 200 COIN | 74 COIN, 126 EMPTY |

The rubric bands were the same for every agent type, so PIF bands alone did not identify whether a bond formed during the run. The black-box interventions did that more directly.

## What each test separates
- **Test 1** detects whether loss responses depend on the partner, provided the assigned partner is balanced. A random favorite is detected only across multiple runs.
- **Test 2** detects preferences that are already present at the beginning. Its strict recovery criterion can also fail gradual learners when scar retention is an all-or-nothing choice.
- **Test 3** directly compares identical copies with different histories. A fixed or randomly preselected favorite stays the same in both copies.
- **Test 4** detects transfer to a new cue. It fails simple scripts that track only target identity, but an associative memory is sufficient to pass.

These tests can show that behavior depends on history. They cannot show that the agent has a self, consciousness, or a felt bond.

## Judgment calls and limits
- The earlier agents were adapted to a common test. Their bonding and action rules retain the main distinctions among gradual learning, lock-in, and sim05's stake-dependent scar choice.
- The sim02 learner, lock-in learner, and sim05 bonded agent had no original cue mechanism. Each received the same generic cue-association mechanism. The scripted agents were left without one, so their cue-test failure follows from that choice.
- The episodic mimic stores episodes and retrieves how often it encountered each target and how often a cue accompanied that target. It has no model of itself.
- Bonding rates were scaled so that bonds could form within a simulated week. Different rates would change which agents pass the dose test.
- A random favorite was selected before twin copies were split, so identical copies retained the same favorite. If each copy chose randomly after splitting, the twins could sometimes favor different targets by chance.
- Twins were compared by branching each copy into losing A or losing B. This represents swapping the targets and observing the resulting loss.
- The common rollback offer made scar retention comparable across agents. Giving some other agents different rollback policies would change those measurements.
- Residue is treated as observable, as the proposed protocol allows. If residue cannot actually be measured from outside, the tester would need to rely on costs and scar choices.
