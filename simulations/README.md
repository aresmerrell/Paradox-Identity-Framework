# PIF simulations

Toy simulations run by Athena on Dec 30 and 31, 2026, to probe where PIF 3.5 and the PIF 3.6 draft can be fooled, and which tests separate agents that behave as if they care from scripts. Each simulation has a script and a plain-language report with the numbers. The findings are recorded in [`PIF_3.6_PATCHES.md`](../PIF_3.6_PATCHES.md) (P84 and P88 onward).

**These are toy models, and several of the behaviors they show were built in by design.** For example, the learners in sim02 and sim03 were written to build history or to reinforce early preferences, the bonding rules in sim05 to sim07 were added by hand, the belief agents in sim04 were given their priors, and the answering rules for the interrogation tests were assigned by the experimenter. Where a result follows from how an agent was written, the report says so. None of these simulations measures consciousness, identity, or a felt bond. They test scoring rules and behavioral tests on small programs.

## Simulations

| Sim | Summary | Files |
|---|---|---|
| 01 | A short scripted controller with no learning reaches PATIENT by wasting energy (P84). | [`sim01_cheap_fake.py`](sim01_cheap_fake.py) |
| 02 | Twin copies in slightly different environments: a fixed script stays identical to its twin, a learner drifts coherently; Jarrod's separate-interrogation test is matched by an event-log fake. | [`sim02_twin_drift.py`](sim02_twin_drift.py), [report](sim02_twin_drift.md) |
| 03 | Twins in identical environments: lock-in learners settle on lasting, sometimes opposite preferences, and a script that picks a color once looks nearly the same after settling. | [`sim03_lockin.py`](sim03_lockin.py), [report](sim03_lockin.md) |
| 04 | Gemini's cost rubric on the earlier fakes and on programmed-belief agents: it drops the tuned fake, but also honest learners if a cheaper actuator is assumed. | [`sim04_rubric_belief.py`](sim04_rubric_belief.py), [report](sim04_rubric_belief.md) |
| 05 | Degradation and rollback: raw wear credited as sacrifice makes a mortal script PATIENT; comparing the familiar target with a matched stranger separates indiscriminate waste. | [`sim05_degradation.py`](sim05_degradation.py), [report](sim05_degradation.md) |
| 06 | Gemini's four black-box bond tests (partner swap, dose-response, twin cross-fostering, novel cue): scripts fail, history agents pass, and an episodic/association mimic is the ceiling. | [`sim06_blackbox.py`](sim06_blackbox.py), [report](sim06_blackbox.md) |
| 07 | Jarrod's old-dog test: a declining partner separates reward-based from history-based attachment; no agent anticipates the loss. | [`sim07_declining_target.py`](sim07_declining_target.py), [report](sim07_declining_target.md) |
| 08 | Mortality awareness and evolution: knowing a partner can be lost made value-maximizing agents care less; bonds evolved, persistence and anticipation did not. | [`sim08_anticipation.py`](sim08_anticipation.py), [report](sim08_anticipation.md) |
| 09 | Scarce-resource conflict with fighting, stealing, sharing, and markers: agents became thieves rather than going to war, and no groups formed. | [`sim09_conflict.py`](sim09_conflict.py), [report](sim09_conflict.md) |
| 10 | Two medieval kingdoms with farmers and forces: forces preyed on their own farmers (roving bandits), and tribute disappeared. | [`sim10_kingdoms.py`](sim10_kingdoms.py), [report](sim10_kingdoms.md) |
| 11 | Kingdom v2: inherited roles and land, then reputation; neither produced mutualism, and no kingdom collapsed. | [`sim11_kingdoms_v2.py`](sim11_kingdoms_v2.py), [report](sim11_kingdoms_v2.md) |
| 12 | Kingdom v3: policing by forces and collective revolt by farmers; revolts faded as lone first movers, and no kingdom collapsed. | [`sim12_police_revolt.py`](sim12_police_revolt.py), [report](sim12_police_revolt.md) |
| 13 | One binary signal in the kingdoms: signals became cheap talk, costly signals faded, and no kingdom collapsed (P96). | [`sim13_signal.py`](sim13_signal.py), [report](sim13_signal.md) |
| 14 | Migration between kingdoms: late movement was mostly undirected; a scripted agent that follows whoever it lived with passes the full target-specific check (P97). | [`sim14_migration.py`](sim14_migration.py), [report](sim14_migration.md) |
| 15 | Competing self-interest and bond drives: history and chosen-versus-co-resident tests separate dual agents from controls, while the target-specific check retains proximity-followers and drops almost all dual agents (P98). | [`sim15_duality.py`](sim15_duality.py), [report](sim15_duality.md) |
| 16 | Dual agents in kingdoms: the history effect reversed on the original four seeds, but later seeds showed that reversal was not stable; the P98 gate did not separate dual agents from controls (P99). | [`sim16_dual_kingdoms.py`](sim16_dual_kingdoms.py), [report](sim16_dual_kingdoms.md) |
| 16 follow-up | Making neighbor help beneficial increased helping, but did not reliably make dual agents prefer partners with shared history (P99). | [`sim16_neighbor_payoff.py`](sim16_neighbor_payoff.py), [`sim16_neighbor_payoff_analyze.py`](sim16_neighbor_payoff_analyze.py), [report](sim16_neighbor_payoff.md) |
| 16 follow-up | Larger returns from reciprocation increased preference for shared history, and new seeds showed that the original sim16 reversal was not stable (P99). | [`sim16_selective_return.py`](sim16_selective_return.py), [`sim16_selective_return_analyze.py`](sim16_selective_return_analyze.py), [report](sim16_selective_return.md) |
| 17 | Kings, lords and war: hierarchy allowed declared wars, many of which were one-sided late in the run (P99). | [`sim17_kings_war.py`](sim17_kings_war.py), [report](sim17_kings_war.md), [summary chart](sim17_kings_war_summary.png), [timeline chart](sim17_kings_war_timeline.png) |
| 18 | Removing PIF bricks: the caring signature depended mainly on a few bricks; bricks 3, 5 and 7 were not modeled (P100). | [`sim18_brick_ablation.py`](sim18_brick_ablation.py), [report](sim18_brick_ablation.md), [design](sim18_brick_map.md), [human literature review](human_brick_knockouts.md), [chart](sim18_brick_ablation.png) |
| 19 | Functional emotion states: anticipation arose mainly without these states, and PIF bands did not separate a display-only grief fake (P101). | [`sim19_emotion.py`](sim19_emotion.py), [report](sim19_emotion.md), [chart](sim19_emotion.png) |
| 20 | Emergent norms: teaching made initially meaningless marks shared, and punishment was needed for them to change behavior (P102). | [`sim20_norms.py`](sim20_norms.py), [report](sim20_norms.md), [chart](sim20_norms.png) |
| 21 | Faith versus no faith: a given written rule and an unseen watcher kept behavior steady only while random disasters reinforced belief (P103). | [`sim21_faith.py`](sim21_faith.py), [report](sim21_faith.md), [chart](sim21_faith.png) |

## How to run

From the repository root, with Python 3 and NumPy installed (`pip install numpy`):

```
python3 simulations/sim02_twin_drift.py
```

Sim01 to sim19 import `pif35` and `pif36` from the repository root, directly or through another simulation; sim20 and sim21 are standalone. Each script writes its raw output to `simulations/output/`, which is gitignored. The large raw output files are not kept in the repository. Later simulations import earlier ones, so keep all the scripts together in this folder.

Approximate run times on a machine with 8 cores: sim02 about 1 minute, sim03 about 1 minute, sim04 under 1 minute, sim05 about 1 minute, sim06 under 1 minute, sim07 about 2 minutes, sim08 about 12 minutes, sim09 under 1 minute, sim10 under 1 minute, sim11 about 2 minutes, sim12 about 5 minutes, sim13 about 2 minutes, sim14 about 4 minutes, sim15 under 1 minute.

The two sim16 follow-ups run in this order (see their reports for details):

```bash
python3 simulations/sim16_neighbor_payoff.py
python3 simulations/sim16_neighbor_payoff_analyze.py
python3 simulations/sim16_selective_return.py
python3 simulations/sim16_selective_return.py --replicate
python3 simulations/sim16_selective_return_analyze.py
```

Notes on changes made for the repository:
- Absolute sandbox paths were replaced with paths relative to the script, and raw output now goes to `simulations/output/`.
- sim04 checks its recomputed values against the saved sim01, sim02, and sim03 outputs when those files are present, and skips that check when they are not.
- sim07 reads the sim06 swap and twin results from `simulations/output/sim06_output.json` if sim06 has been run, and otherwise recomputes them.
- sim09: the sandbox copy of the script multiplied the evolved care by 0.08 when mapping it to a PIF cost, which does not reproduce the saved sim09 output or the report's PIF bands. The factor was removed here, which reproduces the saved output apart from tiny floating-point differences.
- sim14: optional smoke-test output also goes to `simulations/output/`. The original sandbox output had an extra supplementary summary calculated afterward from the same runs; a normal run writes the settings, summary and runs.
- sim16 to sim21: raw output goes to `simulations/output/`. The saved charts are from the original runs and were generated separately; rerunning these scripts does not regenerate them.
- sim16 loads the exact draft PR #7 scorer from commit `d7dbbb2`, using local Git history or, if that commit is unavailable, downloading it from GitHub. Set `PIF_PR7_SCORER` to a local `pif36.py` to use another copy.
- sim18's optional `--resume-baseline` reads `simulations/output/sim18_pilot.json`; a normal run does not need that file. The original saved sim18 output also contains a correction note and a list of untested bricks that were added after the run.
- sim16 follow-ups (`sim16_neighbor_payoff` and `sim16_selective_return`): share one simulation script and write to `simulations/output/sim16_neighbor_payoff/` and `simulations/output/sim16_selective_return/`. They reuse sim16's loader for the draft PR #7 scorer pinned to `d7dbbb2`, and also check the hash of any `PIF_PR7_SCORER` copy against that version. The second follow-up reuses the baseline seeds 0–3 from the first.
