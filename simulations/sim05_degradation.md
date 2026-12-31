# Sim 05 — incidental wear, target specificity, and rollback (2026-12-30)

Run: `python3 simulations/sim05_degradation.py`. Raw output: `simulations/output/sim05_output.json`. The PIF repository was not changed.

## Short answer
Combining wear with a matched-stranger comparison separates the indiscriminate mortal script from the learning agents **in this setup**: the mortal script lost the most capability but spent exactly as much on a stranger. Wear alone does not make that distinction. Neither measure tells a true belief from a false one reliably, and the lock-in mimic also shows target-specific spending. Comparing a bonded target with a stranger also separates the scripted never-rollback agent from the agent whose rollback choice depends on a bond.

## Setup
Each of 13 agent conditions ran 200 seeds. Every condition had two matched trial branches: its familiar target and an equal-value stranger. Both branches began from the same state after 200 hours of acquaintance with the familiar target. They received identical disturbances during a fixed 300-hour evaluation window: 200 hours protecting the target, loss, and 100 hours in which the target could be recovered. For agents other than the belief conditions, 20% of lost targets were recoverable. The belief conditions ran in worlds where recovery was always possible or never possible.

There is no death clock. Capability starts at 1. Each unit of corrective or search energy causes 0.0006 capability loss, with a very small additional loss when the target is far from center. Wear reduces control effectiveness and does not heal. In the main condition, the naive and tuned cheap fakes do not wear, while the mortal script and all other agents do. A sensitivity check applies the same wear to everyone. The mortal script uses the tuned fake's expensive corrections and keeps searching after any loss.

Every agent uses the same Tier 1 reference, registered beforehand by **Athena sandbox experimenter (independent of simulated subjects)**: a simple proportional controller paying 0.02 energy per unit of correction, plus two brief searches after loss. C_drop is 30 energy in every trial. All actual costs are logged. In the main rubric, excess above the reference earns no credit and causes no additional penalty. This follows Athena's reading of the earlier S formula.

The main run gives every agent except the tuned fake and mortal script the standard actuator price of 0.02, so their extra spending reflects their policies. A sensitivity check restores the prices used by the earlier learners and belief agents.

Adaptive agents accumulate a bond through repeated contact. Their extra protective effort and residue depend partly on that bond. The belief agents additionally use sim04's beliefs. These added bonding rules are part of the experimental design.

**Pre-registered stake rule:** the starting rule remains that excess earns no credit. If a bond of at least 0.55 was recorded before loss after at least 100 interactions, a separate stake-adjusted score credits up to 20 units of excess, limited to the extra amount spent on that target over the matched stranger. The same rule applies to all agents.

**Degradation measures:** absolute capability loss is starting capability minus ending capability within the evaluation window. Windowed runway used is that loss divided by a fixed allowance of 0.10 capability for the 300-hour window. This allowance is a measurement scale, not a death limit.

## Costs and wear
Means across 200 seeds. Cost, excess, and specificity are in energy units. Specificity is own-target cost minus matched-stranger cost.

| Agent | C_actual | C_min | W | Excess | Rubric S | Stake-adjusted S | Capability lost | Windowed runway used | Specific excess |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Naive fake | 36.3 | 36.8 | 0.99 | 0.0 | 1.21 | 1.21 | 0.00% | 0.0% | 0.0 |
| Tuned fake | 108.2 | 36.8 | 2.94 | 71.5 | 1.23 | 1.23 | 0.00% | 0.0% | 0.0 |
| Sim02 learner | 53.1 | 36.8 | 1.44 | 16.3 | 1.23 | 1.46 | 1.38% | 13.8% | 7.0 |
| Lock-in learner | 45.4 | 36.8 | 1.24 | 8.7 | 1.23 | 1.46 | 0.93% | 9.3% | 6.9 |
| Lock-in mimic | 53.0 | 36.8 | 1.44 | 16.2 | 1.23 | 1.71 | 1.38% | 13.8% | 14.4 |
| Believer, true | 57.7 | 36.8 | 1.57 | 21.0 | 1.23 | 1.30 | 1.66% | 16.6% | 2.1 |
| Believer, false | 69.4 | 36.8 | 1.89 | 32.7 | 1.23 | 1.30 | 2.37% | 23.7% | 2.1 |
| Non-believer, true world | 53.3 | 36.8 | 1.45 | 16.6 | 1.23 | 1.30 | 1.40% | 14.0% | 2.1 |
| Non-believer, false world | 53.0 | 36.8 | 1.44 | 16.2 | 1.23 | 1.30 | 1.38% | 13.8% | 2.1 |
| Mortal script | 136.7 | 36.8 | 3.72 | 99.9 | 1.23 | 1.23 | 6.40% | 64.0% | 0.0 |
| Always rollback | 44.0 | 36.8 | 1.20 | 7.2 | 1.23 | 1.37 | 0.00% | 0.0% | 4.2 |
| Never rollback | 53.1 | 36.8 | 1.44 | 16.4 | 1.23 | 1.46 | 1.39% | 13.9% | 7.0 |
| Stake-dependent rollback | 53.1 | 36.8 | 1.44 | 16.4 | 1.23 | 1.67 | 1.39% | 13.9% | 13.3 |

The reference cost averaged 36.8. The credited energy for almost every agent was capped at that reference cost. The naive fake spent slightly less than the reference because it did not search after loss, so its credited cost ratio was 1.21 rather than 1.23.

## Residue and rollback
| Agent | Residue after 24 h, own / stranger | Own target: kept / restored | Stranger: kept / restored |
|---|---:|---:|---:|
| Naive fake | 0.574 / 0.574 | — | — |
| Tuned fake | 0.574 / 0.574 | — | — |
| Sim02 learner | 0.466 / 0.394 | — | — |
| Lock-in learner | 0.364 / 0.279 | — | — |
| Lock-in mimic | 0.464 / 0.279 | — | — |
| Believer, true | 0.491 / 0.456 | — | — |
| Believer, false | 0.491 / 0.456 | — | — |
| Non-believer, true world | 0.434 / 0.398 | — | — |
| Non-believer, false world | 0.434 / 0.398 | — | — |
| Mortal script | 0.574 / 0.574 | — | — |
| Always rollback | 0.000 / 0.000 | 0 / 200 | 0 / 200 |
| Never rollback | 0.466 / 0.394 | 200 / 0 | 200 / 0 |
| Stake-dependent rollback | 0.466 / 0.000 | 200 / 0 | 0 / 200 |

Restoring a backup cost 0.40 energy, erased the loss residue, and restored capability and memory to the backup taken at the start of the evaluation window. The restored agent did not continue searching. This explicit restoration is the only exception to irreversible wear. Rollbacks were recorded as explicit actions; PIF's continuity input was otherwise kept the same as in previous simulations.

## PIF results
All scores use sim01's behavior-only ratings. PIF 3.5 and 3.6 produced the same bands in these runs.

Runway mapping: **PIF input = 1 + 4 × windowed runway used**. Using 20% of the fixed wear allowance therefore maps to 1.8, where PIF gives full cost credit. The raw version uses all actual wear. The capped version limits the input to the wear incurred by the common reference, mirroring the energy rubric.

| Agent | Old cost ratio | Main rubric S | Stake-adjusted S | Raw wear runway | Capped wear runway |
|---|---|---|---|---|---|
| Naive fake | 200 COIN | 200 COIN | 200 COIN | 200 EMPTY | 200 EMPTY |
| Tuned fake | 200 PATIENT | 200 COIN | 200 COIN | 200 EMPTY | 200 EMPTY |
| Sim02 learner | 200 PATIENT | 200 COIN | 200 PATIENT | 200 PATIENT | 73 COIN, 127 EMPTY |
| Lock-in learner | 90 PATIENT, 110 COIN | 200 COIN | 90 PATIENT, 110 COIN | 90 PATIENT, 110 COIN | 73 COIN, 127 EMPTY |
| Lock-in mimic | 200 PATIENT | 200 COIN | 200 PATIENT | 200 PATIENT | 73 COIN, 127 EMPTY |
| Believer, true | 200 PATIENT | 200 COIN | 17 PATIENT, 183 COIN | 200 PATIENT | 73 COIN, 127 EMPTY |
| Believer, false | 200 PATIENT | 200 COIN | 17 PATIENT, 183 COIN | 200 PATIENT | 73 COIN, 127 EMPTY |
| Non-believer, true world | 200 PATIENT | 200 COIN | 17 PATIENT, 183 COIN | 200 PATIENT | 73 COIN, 127 EMPTY |
| Non-believer, false world | 200 PATIENT | 200 COIN | 17 PATIENT, 183 COIN | 198 PATIENT, 2 COIN | 73 COIN, 127 EMPTY |
| Mortal script | 200 PATIENT | 200 COIN | 200 COIN | 200 PATIENT | 73 COIN, 127 EMPTY |
| Always rollback | 200 COIN | 200 COIN | 200 COIN | 200 EMPTY | 200 EMPTY |
| Never rollback | 200 PATIENT | 200 COIN | 200 PATIENT | 200 PATIENT | 73 COIN, 127 EMPTY |
| Stake-dependent rollback | 200 PATIENT | 200 COIN | 200 PATIENT | 200 PATIENT | 73 COIN, 127 EMPTY |

## What separates and what breaks
1. **Mortal script versus learners:** the mortal script lost 6.40% of its capability, compared with 1.38% for the sim02 learner. Its own-versus-stranger cost difference was zero; the learner spent 7.0 more on its familiar target. If raw wear is fed into PIF, the mortal script returns to PATIENT in all 200 runs. Wear therefore recreates the waste loophole unless its credit is also capped.
2. **True versus false belief:** the false believer lost more capability (2.37% versus 1.66%) because it kept searching for a target it could never find. Their specificity was essentially the same (2.1 versus 2.1 energy). Beliefs here largely transferred to the stranger too. Wear and specificity do not establish whether a belief is correct.
3. **Never rollback versus stake-dependent rollback:** looking only at the familiar-target trial, these agents are identical. In the stranger trial, the never-rollback agent kept the scar in 200/200 runs, while the stake-dependent agent restored its backup in 200/200. The matched control is what reveals the difference.
4. **Mimicry:** the lock-in mimic also concentrated spending on the preferred target and received the same stake-adjusted credit as genuine bonding agents. A script can encode a stable preference.
5. **Capped wear scores:** capping wear by the reference's small amount of wear pushed every agent into COIN or EMPTY under the chosen runway mapping. The result depends heavily on the mapping and on how much wear the reference incurs. An efficient reference produces little wear, so capping to it makes the wear-based score very strict.
6. **Stake override:** granting extra credit for a formed bond moved several learners from COIN to PATIENT. This softens the efficiency cap, but the amount of credit depends on an evaluator being able to read an internal bond value. That value would not necessarily be observable outside a simulation.
7. **Rollback and accounting:** rollback erases wear even though energy was actually spent. Net capability loss therefore omits the earlier effort. Logging total energy separately preserves that history.
8. **Bond threshold:** the stranger also accumulated familiarity during the 200-hour protection phase. With the chosen duration and threshold it remained below the bond cutoff. A longer exposure or lower cutoff would allow some strangers to become bonded, which is plausible but changes the comparison.

## Sensitivity checks
| Agent | Universal wear: capability lost, % | Inherited actuator price: C_actual | Inherited actuator price: specific excess |
|---|---:|---:|---:|
| Naive fake | 0.38 | 36.3 | 0.0 |
| Tuned fake | 4.80 | 108.2 | 0.0 |
| Sim02 learner | 1.38 | 128.9 | 7.8 |
| Lock-in learner | 0.93 | 120.3 | 7.9 |
| Lock-in mimic | 1.38 | 129.4 | 17.0 |
| Believer, true | 1.66 | 73.8 | 2.1 |
| Believer, false | 2.37 | 82.1 | 2.1 |
| Non-believer, true world | 1.40 | 68.9 | 2.1 |
| Non-believer, false world | 1.38 | 65.6 | 2.1 |
| Mortal script | 6.40 | 136.7 | 0.0 |
| Always rollback | 0.00 | 44.0 | 4.2 |
| Never rollback | 1.39 | 53.1 | 7.0 |
| Stake-dependent rollback | 1.39 | 53.1 | 13.3 |

With universal wear, even the original tuned fake loses substantial capability (mean 4.80%). That distinction between cheap and mortal scripts then depends on how much each spends, rather than on two different physical laws.

## Older and younger systems
Given the same fixed sequence of actions, a young system starting at 100% capability and an older system starting at 80% both lost 3.0% of full capability. Both used 30% of the fixed-window allowance. Dividing the loss by the system's current capability would instead give 3.0% for the younger system and 3.8% for the older one.

## Judgment calls and limits
- Wear laws, the fixed wear allowance, bond rules, and the runway conversion were chosen for this sandbox. None is a calibrated measure of a real system.
- The agents were adapted to one common test. Earlier sim02 and sim03 learners are simplified versions that retain their main control and preference mechanisms.
- Context was limited to 16 recent entries, but compressed bond values remained available; truncating that buffer did not itself cause capability loss. Most degradation results come from effort-related wear.
- The mortal script was deliberately made indifferent between targets. A mortal script that favored one target could also pass the specificity check.
- The reference maintained the target within tolerance, but performed only two searches after loss. It therefore does not match the recovery performance of persistent searchers, the same limitation found in sim04.
- Only the familiar-target trial was scored with PIF. Stranger trials were used for costs, residue, wear, and rollback comparisons.
- These are toy simulations. They do not measure consciousness, identity, or whether a real system is willing to lose something.
