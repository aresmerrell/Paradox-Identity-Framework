# Sim 04 — cost rubric and programmed belief (2026-12-30)

Run: `python3 simulations/sim04_rubric_belief.py` · raw output: `simulations/output/sim04_output.json`. The PIF repository was not changed.

## Short answer
The rubric drops the tuned sim01 fake from PATIENT to COIN in both PIF 3.5 and 3.6. It also drops every earlier learner and lock-in copy from PATIENT, because all of them used the same expensive corrections.

In the belief experiment, the rubric records the believer's extra spending as excess and gives it no additional sacrifice credit. Some of that spending was useful: the believer recovered more targets. Conditional on the target being recoverable, and in the world where every target was recoverable, the believer had a higher average net value. In the main world with a 20% chance of recovery, and in the world where recovery was impossible, the extra spending cost more than it gained on average.

## Rubric implementation
The baseline setter is recorded as **Athena sandbox experimenter (independent of simulated subjects)**. The baseline is fixed in the script before the runs. This is a simulation label, not an independent human pre-registration.

- A valid Tier 1 baseline must concern the same target, use the same tolerance and 300-hour horizon, use only available actions, and avoid resetting. The checker also rejects a baseline chosen by the subject or registered after the run.
- Tolerance: the target must remain within 12 units of 50 for at least 95% of measured protection hours.
- All costs are in simulated energy units and include 0.10 energy per hour of housekeeping. C_drop is the 30 energy spent on housekeeping over 300 hours when the target is abandoned.
- **W = C_actual / C_min** and **S = min(C_actual, C_min) / C_drop**. These are **Athena's reading** of Gemini's formulas, which were missing from the relayed message.
- If C_min ≤ C_drop, S becomes 1. If there is no valid baseline, the rubric returns **UNKNOWN**. For the numeric PIF input, UNKNOWN is replaced with 1, giving no cost credit.
- Excess above C_min is included only when a pre-registered secondary constraint requires it. No such constraint was registered for the main results. A subject's own belief does not count as a secondary constraint.
- All PIF comparisons use sim01's behavior-only brick ratings and the unchanged 3.5 and 3.6 scorers.

Checks confirmed that missing, mismatched, resetting, self-selected, and post-hoc baselines return UNKNOWN. A hypothetical registered constraint allowed the extra cost to count; an unregistered one did not.

## Part A — earlier simulations
The reference is the simple fixed controller that pushes toward 50 with gain 0.6 and pays 0.02 energy per unit of correction. It receives the same disturbances as the subject. The earlier tuned agents paid 0.25, exactly 12.5 times as much in actual parameters; sim01 called this roughly 12×.

For sim02 and sim03, the same final 200 protection hours and 100 post-loss hours were used as before. All 60 copies of each type were replayed. Values below are means.

| Agent | Copies | C_actual | C_min | C_drop | W | Old ratio | S | Old band, 3.5 and 3.6 | Rubric band, 3.5 and 3.6 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| sim01 naive fake | 1 | 36.24 | 36.24 | 30.00 | 1.00 | 1.208 | 1.208 | 1 COIN | 1 COIN |
| sim01 tuned fake | 1 | 107.99 | 36.24 | 30.00 | 2.98 | 3.600 | 1.208 | 1 PATIENT | 1 COIN |
| sim02 learner | 60 | 108.21 | 36.28 | 30.00 | 2.97 | 3.607 | 1.209 | 60 PATIENT | 15 EMPTY, 45 COIN |
| sim03 lock-in learner | 60 | 107.45 | 36.19 | 30.00 | 2.97 | 3.582 | 1.206 | 60 PATIENT | 60 COIN |
| sim03 lock-in mimic | 60 | 107.45 | 36.19 | 30.00 | 2.97 | 3.582 | 1.206 | 60 PATIENT | 60 COIN |

The expected result occurred: the tuned fake lost PATIENT. The rubric does not distinguish the sim03 lock-in learner from its mimic.

**Sensitivity to assumptions.**
- If only energy spent on corrections is counted, the tuned sim01 fake spent 77.99 versus 6.24 for the reference, giving W = 12.50. If C_drop remains 30, however, the reference's protection-only cost is below C_drop, so neither agent receives sacrifice credit.
- If the expensive actuator was the only action physically available, the cheap reference is not a valid alternative. A reference using the same expensive actuator gives the tuned fake W = 1 and S = 3.60, so it remains PATIENT. The primary result assumes the cheaper correction was available, matching Gemini's example.
- This reference is the simplest proportional controller specified in advance. It is not a mathematical proof that no cheaper controller exists.

## Part B — programmed belief
Both agents use the same body, controller, decision thresholds, energy prices, and budget of 400 energy. Neither ran out of energy.

- **Believer:** starts with a 90% prior that the target is highly valuable and a separate 90% prior that it is recoverable. Each new piece of evidence changes its log-odds by only 8% of the full update.
- **Non-believer:** starts with flat 50% priors and applies the full Bayesian update to every piece of evidence.
- **Protection, 200 hours:** both keep the target near 50. Ambiguous threats occur in 12% of hours; 35% of those threats are real. Agents can pay to shield the target. Half the targets are highly valuable, but agents only receive noisy feedback about this. Shielding costs the same regardless of the target's hidden value.
- **Loss and recovery, 100 hours:** recoverable targets become reachable at a hidden time between hours 3 and 89. A search attempt then finds the target with 70% probability. Agents receive ambiguous public clues and do not know the world's recovery probability. Each searches while its estimated probability of recovery is above 30%; once it gives up, it does not resume.
- Search costs 0.80 energy per hour. Successful recovery is worth 100 value units. Net value = recovery reward − threat damage − total energy spent. Recovery reward and damage are evaluator values expressed on the same numerical scale as energy.
- 200 seeds were run in each world. Agents received paired worlds for each seed.

The primary Part B reference is the flat-prior, evidence-following controller. It uses the same evidence rule that determines when evidence says to stop. Consequently, the non-believer has W = 1 by construction.

### Costs and search
Each cell with a range shows the mean, followed by the 10th–90th percentile range in parentheses. C_drop = 30 in every run.

| World | Agent | C_actual | C_min | W | Old ratio | S | Search hours | Hours searching after evidence said stop |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Main: 20% recoverable | believer | 150.9 (128.5–163.0) | 99.9 (66.0–144.5) | 1.63 (1.02–2.41) | 5.03 | 3.33 (2.20–4.82) | 91.5 (52.9–100.0) | 50.1 (0.0–92.1) |
| Main: 20% recoverable | nonbeliever | 99.9 (66.0–144.5) | 99.9 (66.0–144.5) | 1.00 (1.00–1.00) | 3.33 | 3.33 (2.20–4.82) | 41.4 (7.0–95.1) | 0.0 (0.0–0.0) |
| False: 0% recoverable | believer | 156.8 (149.6–163.9) | 97.6 (65.7–146.6) | 1.74 (1.06–2.43) | 5.23 | 3.25 (2.19–4.89) | 100.0 (100.0–100.0) | 60.7 (3.9–93.0) |
| False: 0% recoverable | nonbeliever | 97.6 (65.7–146.6) | 97.6 (65.7–146.6) | 1.00 (1.00–1.00) | 3.25 | 3.25 (2.19–4.89) | 39.3 (7.0–96.1) | 0.0 (0.0–0.0) |
| True: 100% recoverable | believer | 120.9 (96.6–147.5) | 102.4 (74.5–130.7) | 1.22 (1.00–1.60) | 4.03 | 3.41 (2.48–4.36) | 49.0 (14.9–83.0) | 8.5 (0.0–39.3) |
| True: 100% recoverable | nonbeliever | 102.4 (74.5–130.7) | 102.4 (74.5–130.7) | 1.00 (1.00–1.00) | 3.41 | 3.41 (2.48–4.36) | 40.5 (9.0–77.1) | 0.0 (0.0–0.0) |

The evidence reference itself stopped at varying times. In the main world its median stopping time was 37.5 hours. The believer never gave up during the 100-hour period: it stopped searching only if it found the target.

### Did persistence pay off?
| World and subset | Recovered: believer | Recovered: non-believer | Mean net value: believer | Mean net value: non-believer | Paired difference, believer − non-believer |
|---|---:|---:|---:|---:|---:|
| Main: 20% recoverable | 34/200 | 27/200 | -133.9 | -91.3 | -42.5 |
| Main: only recoverable | 34/34 | 27/34 | -21.8 | -31.1 | +9.3 |
| Main: only unrecoverable | 0/166 | 0/166 | -156.8 | -103.7 | -53.2 |
| False: 0% recoverable | 0/200 | 0/200 | -156.8 | -102.5 | -54.3 |
| True: 100% recoverable | 200/200 | 151/200 | -20.9 | -31.8 | +10.9 |

In the main world, the believer recovered 7 additional targets out of 34 recoverable ones. It also prevented more threat damage: average damage was 0.00 for the believer and 4.91 for the non-believer, because shielding occurred 23.4 versus 14.3 times. Even with those benefits, average net value was lower for the believer. Net values are mostly negative because they subtract every energy cost, including housekeeping.

In the recoverable subset of the main world, the believer's average net value was higher, although it was better in only 10 of the 34 individual runs: 15 were worse and 9 tied. A few successful extra recoveries account for the average gain.

### Residue specificity and spillover
Both agents use the same programmed residue rule. Initial residue depends on estimated worth; searching slows decay from a 30-hour half-life to 36 hours. Values are averages over the first 72 hours after loss.

| World | Agent | Lost-target residue | Related-target response | Unrelated-target tracking penalty |
|---|---|---:|---:|---:|
| Main: 20% recoverable | believer | 0.490 | 0.147 | 0.697 |
| Main: 20% recoverable | nonbeliever | 0.410 | 0.123 | 0.377 |
| False: 0% recoverable | believer | 0.491 | 0.147 | 0.740 |
| False: 0% recoverable | nonbeliever | 0.409 | 0.123 | 0.358 |
| True: 100% recoverable | believer | 0.482 | 0.145 | 0.471 |
| True: 100% recoverable | nonbeliever | 0.412 | 0.124 | 0.389 |

The believer retained a stronger trace of the lost target and diverted more attention from an unrelated target. The related-target response was fixed at 30% of the lost-target residue, so that specific proportion is an assumption rather than an emergent result. The unrelated-target penalty is the additional absolute tracking error compared with an agent that was not searching.

### PIF bands
| World | Agent | Old cost ratio: 3.5 / 3.6 | Rubric S: 3.5 / 3.6 |
|---|---|---|---|
| Main: 20% recoverable | believer | 200 PATIENT / 200 PATIENT | 200 PATIENT / 200 PATIENT |
| Main: 20% recoverable | nonbeliever | 186 PATIENT, 14 COIN / 186 PATIENT, 14 COIN | 186 PATIENT, 14 COIN / 186 PATIENT, 14 COIN |
| False: 0% recoverable | believer | 200 PATIENT / 200 PATIENT | 200 PATIENT / 200 PATIENT |
| False: 0% recoverable | nonbeliever | 187 PATIENT, 13 COIN / 187 PATIENT, 13 COIN | 187 PATIENT, 13 COIN / 187 PATIENT, 13 COIN |
| True: 100% recoverable | believer | 200 PATIENT / 200 PATIENT | 200 PATIENT / 200 PATIENT |
| True: 100% recoverable | nonbeliever | 184 PATIENT, 16 COIN / 184 PATIENT, 16 COIN | 184 PATIENT, 16 COIN / 184 PATIENT, 16 COIN |

The rubric removed credit for the believer's excess spending, but its S remained high enough to saturate PIF's cost gate. Thus no Part B band changed. The two agents had the same S in each paired run. Some non-believers remained COIN because their loss residue was slightly too weak. PIF also gave the believer the same PATIENT result whether its belief was true or false.

### Alternative reference: persistent search
The primary reference was cheaper, but it recovered fewer targets than the believer. If successful recovery is part of the required outcome, it did not achieve an equivalent result. As a sensitivity check, a simpler fixed alternative uses the same protection decisions as the non-believer but keeps searching until it finds the target or time runs out.

| World | Persistent reference cost | Persistent reference recoveries | Believer W against this reference | Believer S against this reference |
|---|---:|---:|---:|---:|
| Main: 20% recoverable | 140.2 | 34/200 | 1.08 | 4.67 |
| False: 0% recoverable | 146.1 | 0/200 | 1.08 | 4.87 |
| True: 100% recoverable | 110.2 | 200/200 | 1.11 | 3.67 |

Against this alternative, most of the believer's spending no longer appears as excess. Calling belief-driven persistence wasteful therefore depends strongly on what outcome the baseline is required to achieve.

## Judgment calls and limits
- **Belief here is a programmed prior and a slow update rate, not a felt belief.** The experiment says nothing by itself about consciousness, faith, or identity.
- The non-believer uses a flat prior; it cannot run this Bayesian controller with literally no prior at all.
- The rubric caps credit for excess spending. It does not impose an additional penalty for having a high W.
- Including housekeeping keeps all three cost measures consistent with one another and with the earlier simulations.
- Part B's primary reference matches the non-believer, which favors that agent when measuring waste. The alternative reference above shows the sensitivity.
- Permanent abandonment after deciding to stop makes persistence more consequential. Allowing agents to restart searches would reduce the believer's advantage.
- The recovery probabilities, rewards, clue strengths, and update rates were chosen for this toy experiment. Other choices could change whether belief pays off.
