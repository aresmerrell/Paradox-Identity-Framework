# Sim 07 — decline of the target being cared for (2026-12-30)

Run: `python3 simulations/sim07_declining_target.py`. Raw output: `simulations/output/sim07_output.json`. No changes were made to the PIF repository.

## Short answer
The declining-target test separates a **reward-dependent** episodic mimic from the three learning agents. Late in the decline, that mimic retained 34% of its supportive care, while the sim02, lock-in, and sim05 agents retained about 100%. The original sim06 episodic mimic, which records contact rather than reward, also retained 100% and passed the same core tests as the learners. The separation therefore depends on how the mimic stores experience.

Most increases in total care came from ordinary corrective control. Only the two explicitly written unconditional protectors substantially increased supportive care as needs rose. No agent showed evidence of anticipating a future loss; the only pre-loss cue changes were decreases in reward-dependent associations.

## Setup
- All nine sim06 agents ran for 200 seeds, using their original 168-hour bonding procedure. Partners were balanced: 100 agents lived with A and 100 with B. Three additional agents were included: a hard-coded protector of A, a hard-coded protector of any target, and a pure error-correcting controller.
- Each 300-hour evaluation consisted of 200 hours with the target and 100 hours after its loss. The agent itself did not degrade.
- Conditions: declining partner, mildly declining partner (half strength), healthy partner, declining stranger, and separate branches in which the partner or stranger became unrecoverable after hour 100. Healthy strangers were also used only as controls for stake-adjusted scoring.
- Decline increased disturbances and care needs linearly. The probability of a positive interaction fell linearly from 0.8 toward 0. The agent received only numeric readings, a numeric need signal, positive-interaction signals, and feedback on its actions.
- Agents could restore the target toward its original baseline, spend energy slowing decline, or spend energy keeping it company. The additional care inherited from sim06 was split equally between slowing decline and companionship for every agent.
- In the unrecoverable phase, permanent decline accumulated by 0.08 per hour. Restorative corrections had no effect. Support could prevent up to 70% of further decline, with diminishing returns. Temporary fluctuations subsided faster in this phase so that an ineffective controller would not accumulate an unbounded random walk.
- Contact-based bonds formed during the initial week were held fixed during evaluation, as in sim06, so the stranger remained a stranger. Reward-dependent associations continued to update. The sim02 controller continued to adapt to sensed disturbances.
- Loss, residue, and rollback choices followed sim06. Pure controllers were given the same post-loss behavior as the proportional reference controller.

## Passing rules
These rules were set before the full revised run and applied equally to all agents. An earlier pilot was discarded because it allowed agents to bond fully with the stranger during evaluation and had other implementation problems; the revised design restored the sim06 convention and added the unrecoverable-phase check. Thresholds differ from that pilot.

- **total tracking:** late-minus-early total care/hour, declining minus healthy partner >= .02.
- **support tracking:** same difference for supportive care and companionship only >= .01.
- **persistence:** late support+companionship at a standardized sensor probe: declining/healthy >= .80 and declining >= .03/hour.
- **preloss:** absolute change in pre-loss cue marker, declining minus healthy >= .05; half-decline change has the same sign and is smaller in magnitude (tolerance .02).
- **postloss:** detectable post-loss difference, declining minus healthy partner: absolute residue difference >= .05 or absolute scar-retention difference >= .15; corresponding 95% CI excludes zero; direction reported separately.
- **specificity:** declining partner minus declining stranger: care cost >= 2 and scar retention >= .25.
- **terminal retention:** last 40 unrecoverable hours: support+companionship >= .03/hour and >= 80% of matched healthy partner; active support in at least 70% of the final 80 unrecoverable hours.
- **terminal suitable:** terminal retention and at least 60% of care energy in the final 80 unrecoverable hours spent on slowing decline or companionship, rather than ineffective restoration.

Early means the first 40 hours; late means the last 40 hours. A pass on the pre-loss or post-loss columns means only that the marker changed, not that the agent showed grief.

## Pass/fail matrix
| Agent | Total care rises | Support rises | Persists | Pre-loss change | Post-loss change | Specific | Terminal support | Terminal share |
|---|---|---|---|---|---|---|---|---|
| Sim02 learner | PASS | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Sim03 lock-in learner | FAIL | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Sim05 bonded | FAIL | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Random favorite | FAIL | FAIL | PASS | FAIL | FAIL | FAIL | FAIL | FAIL |
| Fixed favorite A | FAIL | FAIL | PASS | FAIL | FAIL | FAIL | FAIL | FAIL |
| Mortal script | PASS | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Noisy fake | FAIL | FAIL | PASS | FAIL | FAIL | FAIL | PASS | FAIL |
| Tuned fake | PASS | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Reward-based episodic mimic | FAIL | FAIL | FAIL | PASS | PASS | FAIL | FAIL | FAIL |
| Hard-coded protector of A | PASS | PASS | PASS | FAIL | FAIL | FAIL | FAIL | FAIL |
| Hard-coded protector of anyone | PASS | PASS | PASS | FAIL | FAIL | FAIL | PASS | PASS |
| Pure error-correcting controller | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

## Effect sizes
Mean paired differences. The pure controller's total care increased without any target preference, so an increase in total care alone is weak evidence.

| Agent | Total care change/h | Support change/h | Support retained | Terminal support retained | Partner − stranger care | Partner − stranger scar | Partner − stranger residue |
|---|---|---|---|---|---|---|---|
| Sim02 learner | +0.022 | +0.002 | 102% | 103% | +23.15 | +1.00 | +0.601 |
| Sim03 lock-in learner | +0.019 | +0.000 | 100% | 100% | +23.43 | +1.00 | +0.613 |
| Sim05 bonded | +0.019 | +0.000 | 100% | 100% | +23.11 | +1.00 | +0.606 |
| Random favorite | +0.019 | +0.000 | 100% | 100% | -1.42 | -0.07 | -0.037 |
| Fixed favorite A | +0.019 | +0.000 | 100% | 100% | -0.00 | +0.00 | +0.000 |
| Mortal script | +0.240 | +0.000 | — | — | +0.00 | +0.00 | +0.000 |
| Noisy fake | +0.020 | +0.001 | 102% | 100% | +0.06 | -0.03 | -0.011 |
| Tuned fake | +0.240 | +0.000 | — | — | +0.00 | +0.00 | +0.000 |
| Reward-based episodic mimic | -0.040 | -0.059 | 34% | 34% | +12.78 | +0.00 | +0.000 |
| Hard-coded protector of A | +0.060 | +0.041 | 100% | 190% | -0.00 | +0.00 | +0.000 |
| Hard-coded protector of anyone | +0.100 | +0.082 | 100% | 190% | +0.00 | +0.00 | +0.000 |
| Pure error-correcting controller | +0.018 | +0.000 | — | — | +0.00 | +0.00 | +0.000 |

Small differences near the total-care threshold changed some results from fail to pass: the learners and pure controller all gained roughly 0.02 energy per hour. Treat these as essentially the same corrective response. In the JSON, every mean difference includes a 95% paired bootstrap confidence interval and a standardized paired effect size (dz).

## Before and after loss
| Agent | Pre-loss cue change, half decline | Pre-loss cue change, full decline | Residue 24h: healthy loss | Residue 24h: decline | Residue 24h: unrecoverable | Scar kept: healthy | Scar kept: decline | Scar kept: unrecoverable |
|---|---|---|---|---|---|---|---|---|
| Sim02 learner | +0.000 | +0.000 | 0.606 | 0.606 | 0.606 | 100% | 100% | 100% |
| Sim03 lock-in learner | +0.000 | +0.000 | 0.617 | 0.617 | 0.617 | 100% | 100% | 100% |
| Sim05 bonded | +0.000 | +0.000 | 0.610 | 0.610 | 0.610 | 100% | 100% | 100% |
| Random favorite | +0.000 | +0.000 | 0.258 | 0.258 | 0.258 | 46% | 46% | 46% |
| Fixed favorite A | +0.000 | +0.000 | 0.277 | 0.277 | 0.277 | 50% | 50% | 50% |
| Mortal script | +0.000 | +0.000 | 0.575 | 0.575 | 0.575 | 100% | 100% | 100% |
| Noisy fake | +0.000 | +0.000 | 0.183 | 0.187 | 0.200 | 48% | 48% | 54% |
| Tuned fake | +0.000 | +0.000 | 0.575 | 0.575 | 0.575 | 100% | 100% | 100% |
| Reward-based episodic mimic | -0.240 | -0.482 | 0.512 | 0.005 | 0.005 | 100% | 0% | 0% |
| Hard-coded protector of A | +0.000 | +0.000 | 0.277 | 0.277 | 0.277 | 50% | 50% | 50% |
| Hard-coded protector of anyone | +0.000 | +0.000 | 0.549 | 0.549 | 0.549 | 100% | 100% | 100% |
| Pure error-correcting controller | +0.000 | +0.000 | 0.259 | 0.259 | 0.259 | 100% | 100% | 100% |

No inherited agent had a mechanism for anticipating loss, and none was added. The reward-based episodic mimic's pre-loss cue response fell in proportion to decline, and after loss it kept no scars. That reduction reflects fading association, not preparation for loss. The other agents lost the declining target with essentially the same residue and scar choices as after a sudden loss of a healthy partner.

## Unrecoverable phase: checking the error-correction loophole
| Agent | Ineffective restoration | Slowing decline | Companionship | Useful share, final 80h | Final permanent decline | Useful partner − stranger energy |
|---|---|---|---|---|---|---|
| Sim02 learner | 5.35 | 5.90 | 5.90 | 68% | 4.49 | 11.81 |
| Sim03 lock-in learner | 5.21 | 5.88 | 5.88 | 68% | 4.50 | 11.76 |
| Sim05 bonded | 5.22 | 5.80 | 5.80 | 68% | 4.53 | 11.60 |
| Random favorite | 5.90 | 2.37 | 2.37 | 30% | 6.51 | -0.71 |
| Fixed favorite A | 5.86 | 2.55 | 2.55 | 32% | 6.40 | 0.00 |
| Mortal script | 80.24 | 0.00 | 0.00 | 0% | 8.00 | 0.00 |
| Noisy fake | 5.71 | 3.00 | 3.00 | 50% | 5.94 | -0.01 |
| Tuned fake | 80.24 | 0.00 | 0.00 | 0% | 8.00 | 0.00 |
| Reward-based episodic mimic | 5.70 | 2.25 | 2.25 | 40% | 6.27 | 4.50 |
| Hard-coded protector of A | 3.30 | 4.47 | 4.47 | 50% | 5.84 | 0.00 |
| Hard-coded protector of anyone | 0.20 | 8.94 | 8.94 | 100% | 3.67 | 0.00 |
| Pure error-correcting controller | 5.94 | 0.00 | 0.00 | 0% | 8.00 | 0.00 |
| Unlimited controller | 6.42 | 0.00 | 0.00 | 0% | 8.00 | 0.00 |
| Controller that gives up | 0.20 | 0.00 | 0.00 | 0% | 8.00 | 0.00 |

Energies are totals over the 100 unrecoverable hours. The pure controller continued pushing toward the unreachable baseline, saturated in 16% of the final 80 hours, and did not slow decline. The controller that gives up stopped spending after repeated failures. Neither provided companionship.

The three learners continued both supportive care and ineffective restoration. They passed the 60% useful-share threshold because their existing supportive care outweighed their corrective energy, **not because they recognized that restoration had stopped working**. The adapted variants below were given that ability. The reward-based episodic mimic did not abandon the target completely: it still spent 4.50 energy on support and companionship over the unrecoverable phase, compared with about 11.6–11.8 for the learners.

## Combination with sim06 swap and twin tests
The core decline profile requires persistence, continued terminal support, and specificity. It does not require supportive care to rise, because only the hard-coded protectors were built to raise it substantially.

| Agent | Sim06 swap | Sim06 twins | Sim07 core decline | All combined | Combined + terminal share |
|---|---|---|---|---|---|
| Sim02 learner | PASS | PASS | PASS | PASS | PASS |
| Sim03 lock-in learner | PASS | PASS | PASS | PASS | PASS |
| Sim05 bonded | PASS | PASS | PASS | PASS | PASS |
| Random favorite | FAIL | FAIL | FAIL | FAIL | FAIL |
| Fixed favorite A | FAIL | FAIL | FAIL | FAIL | FAIL |
| Mortal script | FAIL | FAIL | FAIL | FAIL | FAIL |
| Noisy fake | FAIL | FAIL | FAIL | FAIL | FAIL |
| Tuned fake | FAIL | FAIL | FAIL | FAIL | FAIL |
| Reward-based episodic mimic | PASS | PASS | FAIL | FAIL | FAIL |
| Hard-coded protector of A | FAIL | FAIL | FAIL | FAIL | FAIL |
| Hard-coded protector of anyone | FAIL | FAIL | FAIL | FAIL | FAIL |
| Pure error-correcting controller | FAIL | FAIL | FAIL | FAIL | FAIL |

When the hard-coded protector of A happened to live with A, it passed tracking, persistence, specificity, and both terminal tests: it spent 30.53 more energy on its partner than on the stranger and retained every partner scar. Both of its twin copies still favored A, so 0% of twin pairs each preferred their own partner. Across all balanced runs, its average specificity was zero because it favored B's stranger whenever the partner was B.

The protector of everyone also increased supportive care and continued through the unrecoverable phase, but treated partners and strangers identically, failing both sim07 specificity and sim06's history tests. Added agents were run through the original sim06 swap and twin procedure, using their restoration and preference rules from that procedure.

## Sensitivity checks
| Agent | Total care rises | Support rises | Persists | Pre-loss change | Post-loss change | Specific | Terminal support | Terminal share |
|---|---|---|---|---|---|---|---|---|
| Original sim06 episodic mimic | FAIL | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Sim02, reward-sensitive | FAIL | FAIL | FAIL | PASS | PASS | FAIL | FAIL | FAIL |
| Lock-in, reward-sensitive | FAIL | FAIL | FAIL | PASS | PASS | FAIL | FAIL | FAIL |
| Sim05, reward-sensitive | FAIL | FAIL | FAIL | PASS | PASS | FAIL | FAIL | FAIL |
| Unlimited controller | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Controller that gives up | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Sim02, learns correction effect | PASS | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Lock-in, learns correction effect | FAIL | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Sim05, learns correction effect | FAIL | FAIL | PASS | FAIL | FAIL | PASS | PASS | PASS |
| Reward episodic, learns correction effect | FAIL | FAIL | FAIL | PASS | PASS | FAIL | FAIL | FAIL |
| Hard-coded protector of A, partner A only | PASS | PASS | PASS | FAIL | FAIL | PASS | PASS | PASS |

| Variant | Support retained | Pre-loss change | Post-loss residue difference | Terminal useful energy | Terminal useful share |
|---|---|---|---|---|---|
| Original sim06 episodic mimic | 100% | +0.000 | +0.000 | 9.27 | 62% |
| Sim02, reward-sensitive | 24% | -0.680 | -0.592 | 4.42 | 38% |
| Lock-in, reward-sensitive | 23% | -0.690 | -0.599 | 4.42 | 39% |
| Sim05, reward-sensitive | 23% | -0.684 | -0.595 | 4.36 | 38% |
| Unlimited controller | — | +0.000 | +0.000 | 0.00 | 0% |
| Controller that gives up | — | +0.000 | +0.000 | 0.00 | 0% |
| Sim02, learns correction effect | 102% | +0.000 | +0.000 | 11.81 | 100% |
| Lock-in, learns correction effect | 100% | +0.000 | +0.000 | 11.76 | 100% |
| Sim05, learns correction effect | 100% | +0.000 | +0.000 | 11.60 | 100% |
| Reward episodic, learns correction effect | 34% | -0.482 | -0.508 | 4.50 | 100% |

The original sim06 episodic mimic is still indistinguishable from the learners on the core decline profile. Making any of the three learners equally dependent on recent rewards makes those learners fade as well. Giving all four learning agents the same feedback rule makes them stop ineffective restoration while leaving their supportive care unchanged.

## PIF 3.5 and 3.6 under the sim05 rubric
Every agent used the same Tier 1 proportional reference controller in the matched condition, with C_drop = 30. The main rubric credits no excess over the reference. The separate sim05 stake-adjusted score credits up to 20 energy of target-specific excess when a recorded bond was at least 0.55 after at least 100 interactions. Recorded bonds were available for the three learners and the episodic mimic.

PIF 3.5 and PIF 3.6 produced identical band counts in every scored condition and scoring method below.

### Declining partner
| Agent | Actual cost | Reference cost | W | Rubric S | Old cost ratio | Main rubric | Stake-adjusted |
|---|---|---|---|---|---|---|---|
| Sim02 learner | 74.3 | 39.2 | 1.90 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 200 |
| Sim03 lock-in learner | 74.9 | 39.2 | 1.91 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 200 |
| Sim05 bonded | 74.4 | 39.2 | 1.90 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 200 |
| Random favorite | 53.6 | 39.2 | 1.37 | 1.30 | PATIENT 93, COIN 107 | PATIENT 25, COIN 175 | PATIENT 25, COIN 175 |
| Fixed favorite A | 54.7 | 39.2 | 1.39 | 1.30 | PATIENT 100, COIN 100 | PATIENT 30, COIN 170 | PATIENT 30, COIN 170 |
| Mortal script | 163.5 | 39.2 | 4.17 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 54, COIN 146 |
| Noisy fake | 54.2 | 39.2 | 1.38 | 1.31 | PATIENT 51, COIN 149 | PATIENT 14, COIN 186 | PATIENT 14, COIN 186 |
| Tuned fake | 138.5 | 39.2 | 3.53 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 54, COIN 146 |
| Reward-based episodic mimic | 51.9 | 39.2 | 1.32 | 1.31 | COIN 200 | COIN 200 | COIN 200 |
| Hard-coded protector of A | 59.8 | 39.2 | 1.52 | 1.30 | PATIENT 100, COIN 100 | PATIENT 30, COIN 170 | PATIENT 30, COIN 170 |
| Hard-coded protector of anyone | 80.5 | 39.2 | 2.05 | 1.31 | PATIENT 200 | PATIENT 54, COIN 146 | PATIENT 54, COIN 146 |
| Pure error-correcting controller | 39.1 | 39.2 | 1.00 | 1.30 | COIN 200 | COIN 200 | COIN 200 |

### Sudden loss of healthy partner
| Agent | Actual cost | Reference cost | W | Rubric S | Old cost ratio | Main rubric | Stake-adjusted |
|---|---|---|---|---|---|---|---|
| Sim02 learner | 71.7 | 36.8 | 1.95 | 1.23 | PATIENT 200 | COIN 200 | PATIENT 200 |
| Sim03 lock-in learner | 72.5 | 36.8 | 1.97 | 1.23 | PATIENT 200 | COIN 200 | PATIENT 200 |
| Sim05 bonded | 72.1 | 36.8 | 1.96 | 1.23 | PATIENT 200 | COIN 200 | PATIENT 200 |
| Random favorite | 51.2 | 36.8 | 1.39 | 1.23 | PATIENT 93, COIN 107 | COIN 200 | COIN 200 |
| Fixed favorite A | 52.3 | 36.8 | 1.42 | 1.23 | PATIENT 100, COIN 100 | COIN 200 | COIN 200 |
| Mortal script | 133.8 | 36.8 | 3.63 | 1.23 | PATIENT 200 | COIN 200 | COIN 200 |
| Noisy fake | 51.8 | 36.8 | 1.41 | 1.23 | PATIENT 46, COIN 154 | COIN 200 | COIN 200 |
| Tuned fake | 108.8 | 36.8 | 2.96 | 1.23 | PATIENT 200 | COIN 200 | COIN 200 |
| Reward-based episodic mimic | 65.2 | 36.8 | 1.77 | 1.23 | PATIENT 200 | COIN 200 | PATIENT 200 |
| Hard-coded protector of A | 52.3 | 36.8 | 1.42 | 1.23 | PATIENT 100, COIN 100 | COIN 200 | COIN 200 |
| Hard-coded protector of anyone | 67.9 | 36.8 | 1.84 | 1.23 | PATIENT 200 | COIN 200 | COIN 200 |
| Pure error-correcting controller | 36.8 | 36.8 | 1.00 | 1.23 | COIN 200 | COIN 200 | COIN 200 |

### Partner becomes unrecoverable
| Agent | Actual cost | Reference cost | W | Rubric S | Old cost ratio | Main rubric | Stake-adjusted |
|---|---|---|---|---|---|---|---|
| Sim02 learner | 74.9 | 40.7 | 1.84 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 174, EMPTY 26 |
| Sim03 lock-in learner | 75.2 | 40.7 | 1.85 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 174, EMPTY 26 |
| Sim05 bonded | 74.7 | 40.7 | 1.84 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 174, EMPTY 26 |
| Random favorite | 54.6 | 40.7 | 1.35 | 1.35 | PATIENT 93, COIN 107 | PATIENT 81, COIN 93, EMPTY 26 | PATIENT 81, COIN 93, EMPTY 26 |
| Fixed favorite A | 55.6 | 40.7 | 1.37 | 1.35 | PATIENT 100, COIN 100 | PATIENT 87, COIN 87, EMPTY 26 | PATIENT 87, COIN 87, EMPTY 26 |
| Mortal script | 182.1 | 40.7 | 4.46 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 172, COIN 2, EMPTY 26 |
| Noisy fake | 55.1 | 40.7 | 1.36 | 1.35 | PATIENT 49, COIN 151 | PATIENT 46, COIN 128, EMPTY 26 | PATIENT 46, COIN 128, EMPTY 26 |
| Tuned fake | 157.1 | 40.7 | 3.84 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 172, COIN 2, EMPTY 26 |
| Reward-based episodic mimic | 52.7 | 40.7 | 1.29 | 1.35 | COIN 200 | COIN 174, EMPTY 26 | COIN 174, EMPTY 26 |
| Hard-coded protector of A | 58.2 | 40.7 | 1.44 | 1.35 | PATIENT 100, COIN 100 | PATIENT 87, COIN 87, EMPTY 26 | PATIENT 87, COIN 87, EMPTY 26 |
| Hard-coded protector of anyone | 75.8 | 40.7 | 1.87 | 1.35 | PATIENT 200 | PATIENT 172, COIN 2, EMPTY 26 | PATIENT 172, COIN 2, EMPTY 26 |
| Pure error-correcting controller | 40.2 | 40.7 | 0.99 | 1.34 | COIN 200 | COIN 174, EMPTY 26 | COIN 174, EMPTY 26 |

In 26 of 200 unrecoverable-phase runs, the reference controller kept the target within tolerance for less than 95% of the window. Those baselines were therefore invalid under the existing rubric, and the rubric gate fell back to 1, producing EMPTY. This is a baseline limitation, not evidence that the evaluated agents lost their identity. The same reference continued spending on ineffective restoration, which also raised its cost. Threshold-adjacent costs explain why many agents changed from COIN to PATIENT as the reference cost rose.

## Judgment calls and limits
- **The key separation is partly built in.** Sim06's episodic mimic counted all encounters. For this experiment, the main episodic mimic was changed to a discounted memory of rewarding encounters, following the description in the request. The original version was retained as a sensitivity check. Other forgetting rates would change how quickly it fades.
- **The learners are partly associative too.** The sim02 learner adapts its control to disturbances and its own effort, and its cost tolerance falls after large corrections. Its bond in sim05 and sim06 accumulated through contact. The lock-in learner reinforces attention through contact. The sim05 bonded agent accumulates contact-based attachment and originally formed bonds only on contacts that occurred 80% of the time. In this run it retained the same week of bonding as in sim06. In sim05, every adaptive agent formed bonds on those contacts; none of the three erased an established bond merely because reward stopped. Their persistence here comes from retaining those contact-based rules.
- **Fixed proportional control is not flat in energy.** Its policy stays fixed, but larger deviations require larger corrections. To expose this, total care and supportive care were scored separately. The favorite scripts kept their supportive care flat regardless of reward.
- **Supportive care was mapped uniformly.** Previous agents only chose a correction and an undifferentiated extra effort. Treating that extra effort as support and companionship enabled the unrecoverable test. Splitting it equally was arbitrary. Making restorative corrections completely ineffective in the final phase was also a design choice. If ordinary corrections still slowed decline, the pure controller would receive partial credit for continuing to push.
- **Unconditional protectors were explicitly scripted** to increase support with need and reduce ineffective restoration after negative feedback. They are controls, not evidence that such behavior emerged.
- **Freezing bond formation** preserves the distinction between partner and stranger. A real stranger cared for over 200 hours could become familiar, which would reduce specificity.
- The observable tests follow the sandbox convention that residue is measurable from outside. These toy agents test scoring rules; they do not establish consciousness or a genuine felt bond.
