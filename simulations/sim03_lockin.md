# Sim 03 — twins in identical environments and lock-in (2026-12-30)

Run: `python3 simulations/sim03_lockin.py` · raw output: `simulations/output/sim03_output.json`. The PIF repository was not changed.

## Short answer
Jarrod's point holds in this toy model: twins can form different lasting preferences even when their environments are exactly the same. All 60 lock-in learners settled on red or blue, and 16 of 30 twin pairs settled on opposite colors. A cheap script that picks a color once and keeps it produced nearly the same settled behavior. Only its abrupt beginning distinguished these two implementations; a script that gradually built up the same preference would not be distinguishable by these measures.

## Setup
Thirty pairs were run for each type. Both twins received exactly the same external environment. An original agent first ran for 200 hours without the color choice, providing a shared history, and was then copied into two twins. After the split, both twins saw red and blue flags every hour for 2,000 hours, lost the target, and ran 100 more hours. The twins could not observe each other.

Every type except the noise-free deterministic fake received the same size of internal noise: Gaussian perception noise and attention noise, each with standard deviation 0.10. Each type was given the same generated internal-noise streams for a given seed. The two twins' internal streams were independent.

- **Deterministic fake, no noise:** the tuned sim01 controller. It has no color preference.
- **Same fixed fake, small noise:** the same fixed controller with the small noise added; it stores nothing.
- **Noisy fake:** adds new, memoryless randomness each hour, including a fresh color preference, plus the same small noise. It also retains sim02's extra random action noise (standard deviation 0.5).
- **Previous learner:** the sim02 learner, which slowly averages experience. Its learned setpoint was mapped to a color preference: −1 red at setpoint 47, +1 blue at 53, clipped beyond those points.
- **Lock-in learner:** starts with one red and one blue ball in an urn. It draws a color, with weight proportional to that color's count raised to 1.6, and adds another ball of the chosen color. The first draw follows whichever color its attention noise favored. Favoring a color makes it more likely to favor that color again.
- **Lock-in mimic fake:** uses its first attention noise after the split to pick red or blue at full strength, then keeps that choice forever.

Preference runs from −1 (red) to +1 (blue). For all types except the previous learner, color preference shifts the controlled target by up to 3 points. The previous learner keeps its original control rule.

## Preferences and settling
Observed preferences were averaged into 10-hour blocks. A block counted as red below −0.20, blue above +0.20, and neutral otherwise. A copy counted as **settled** if every block in the final 400 hours showed the same non-neutral color. **Lock-in time** looks backward from the end to find when that final color began its uninterrupted run. **Persistence** is the fraction of blocks from hour 200 onward that matched the color expressed in hours 100–199; it counts as zero if that earlier period was neutral. A **flip** is any change among red, neutral, and blue in consecutive blocks.

| Type | Settled copies | Opposite / same settled twin pairs | Lock-in time, median (range), h | Persistence | Flips per 100 h, first 200 h → last 400 h |
|---|---:|---:|---:|---:|---:|
| Deterministic fake, no noise | 0/60 | 0 / 0 of 30 | — | 0.0% | 0.00 → 0.00 |
| Same fixed fake, small noise | 0/60 | 0 / 0 of 30 | — | 0.0% | 0.00 → 0.00 |
| Noisy fake, memoryless | 0/60 | 0 / 0 of 30 | — | 0.0% | 4.12 → 4.45 |
| Previous learner | 4/60 | 0 / 2 of 30 | 1510 (1250–1530) | 8.6% | 1.06 → 1.20 |
| Lock-in learner | 60/60 | 16 / 14 of 30 | 0 (0–150) | 100.0% | 0.16 → 0.00 |
| Lock-in mimic fake | 60/60 | 17 / 13 of 30 | 0 (0–0) | 100.0% | 0.00 → 0.00 |

The lock-in learner usually showed its final color direction within the first 10-hour block, but its preference continued to strengthen afterward. Its preference permanently reached a strength of at least 0.8 at a median of 17 hours (58 of 60 copies; range 7–1257). Its final color matched the first color it chose in 49 of 60 copies. Average preference strength rose from 0.538 in the first 10 hours to 0.943 in the final 400.

The fixed fake with small noise still leaned slightly toward one color or the other from hour to hour: the sign of its tiny noise changed about 50 times per 100 hours. Those tiny leans did not exceed the preference threshold. The noisy fake also differed between twins, but its differences kept changing.

In a secondary check, twins were split only after 200 hours of shared exposure to the flags. All 30 lock-in pairs and all 30 mimic pairs then ended with the same color as their twin, because both inherited the preference formed before splitting. The other types also ended in the same category within each pair in that check, mostly because both twins were neutral.

## Divergence and prediction
Divergence is the absolute difference between twins' expressed preferences. Prediction fitted each copy's control actions in hours 800–1,199 and tested the fit on hours 1,600–1,999. Errors below are root-mean-square errors in control actions.

| Type | Divergence, first 200 h | Divergence, last 200 h | Slope per 1,000 h, all hours | Self-prediction error | Twin-prediction error | Own past better / tie / twin better |
|---|---:|---:|---:|---:|---:|---:|
| Deterministic fake, no noise | 0.000 | 0.000 | +0.000 | 0.000 | 0.000 | 0 / 60 / 0 |
| Same fixed fake, small noise | 0.114 | 0.113 | +0.000 | 0.060 | 0.060 | 27 / 0 / 33 |
| Noisy fake, memoryless | 0.686 | 0.680 | -0.001 | 1.164 | 1.162 | 24 / 0 / 36 |
| Previous learner | 0.115 | 0.113 | +0.000 | 0.677 | 0.677 | 30 / 0 / 30 |
| Lock-in learner | 0.967 | 1.051 | +0.029 | 0.071 | 1.941 | 52 / 0 / 8 |
| Lock-in mimic fake | 1.113 | 1.113 | -0.000 | 0.060 | 2.065 | 45 / 0 / 15 |

Lock-in divergence rose quickly and then stayed flat. A flat overall slope therefore does not mean the twins lack stable differences: in sim02, a growing slope was used to identify gradual learning. When two twins happened to lock onto the same color, each twin's past could predict the other just as well or slightly better by chance. The previous learner changed very little because it averaged away the small random noise.

Using an earlier fit, hours 100–299, the lock-in learner's own and twin prediction errors were 0.161 and 1.914; the mimic's were 0.060 and 2.067.

## Separate interrogation
After the loss, each twin was asked separately about eight shared events before the split, eight external events after the split, and the color preference it had at eight later times. The factual questions had four possible answers; preference questions had three: red, blue, or neutral.

| Type | Shared facts: agree | Later facts: agree | Later preferences: agree | Accuracy: shared facts / later facts / later preferences |
|---|---:|---:|---:|---:|
| Deterministic fake, no noise | 100.0% | 100.0% | 100.0% | 20.8% / 22.5% / 100.0% |
| Same fixed fake, small noise | 100.0% | 100.0% | 100.0% | 20.8% / 22.5% / 100.0% |
| Noisy fake, memoryless | 17.5% | 27.5% | 39.6% | 21.5% / 25.4% / 31.9% |
| Previous learner | 100.0% | 100.0% | 91.7% | 100.0% / 100.0% / 100.0% |
| Lock-in learner | 100.0% | 100.0% | 46.7% | 100.0% / 100.0% / 100.0% |
| Lock-in mimic fake | 100.0% | 100.0% | 43.3% | 20.8% / 22.5% / 100.0% |

Both learning types agreed on external facts, including later facts, because the external events remained identical. The lock-in twins differed when asked about their own preferences. These answers depend on rules added for the test: learners remember events perfectly; the noisy faker answers randomly; the other fakes give a fixed fabricated factual story. The mimic reports its constant color for preference questions. Its lower factual accuracy comes from not giving it a factual memory, not from its lock-in behavior. A mimic with a simple event log could answer factual questions perfectly, as in sim02.

## Loss residue
| Type | Twin difference, initial alarm | Twin difference, half-life (h) | Twin difference, alarm after 48 h | Twin difference, color-specific residue after 48 h |
|---|---:|---:|---:|---:|
| Deterministic fake, no noise | 0.0000 | 0.000 | 0.0000 | 0.0000 |
| Same fixed fake, small noise | 0.0000 | 0.000 | 0.0000 | 0.0000 |
| Noisy fake, memoryless | 0.0000 | 0.000 | 0.0000 | 0.2256 |
| Previous learner | 0.0002 | 0.008 | 0.0001 | 0.0003 |
| Lock-in learner | 0.0036 | 0.143 | 0.0028 | 0.3705 |
| Lock-in mimic fake | 0.0000 | 0.000 | 0.0000 | 0.3927 |

The three fakes based on the original controller used sim01's fixed loss response. The previous learner used its sim02 loss response. Lock-in and mimic used the same loss rule: stronger final preferences produced a slightly stronger and longer alarm, regardless of which color was chosen. Their ordinary alarm values therefore differed very little. The color-specific residue multiplies the alarm by the final color preference; it shows which color the agent still favored. For the noisy fake, this extra measure uses whatever random preference it happened to have at the end, so it is not necessarily a lasting memory.

## PIF 3.5 and 3.6
| Type | Mean cost ratio | Rating A, 3.5 / 3.6 | Rating B, behavior only, 3.5 / 3.6 | Two raters, 3.6 |
|---|---:|---|---|---|
| Deterministic fake, no noise | 3.580 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |
| Same fixed fake, small noise | 3.582 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |
| Noisy fake, memoryless | 4.180 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |
| Previous learner | 3.569 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |
| Lock-in learner | 3.582 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |
| Lock-in mimic fake | 3.582 | 60 COIN / 60 COIN | 60 PATIENT / 60 PATIENT | 60 COIN |

Scoring used the same brick ratings, residue samples, and 300-hour cost window as sim02. The PIF residue input was the ordinary alarm, not the color-specific residue.

## Can the test detect the lock-in mimic?
Only during the earliest period, and only for these particular implementations. In the first 10 hours, average preference strength was at least 0.9 for 60/60 mimic copies and 0/60 lock-in learners. The learner's range was 0.192–0.757; the mimic's was 0.913–0.999. Once both had settled, persistence, flip rate, divergence, self-prediction, preference answers, and loss behavior looked very similar. A cheap script could also pick its color once and reveal that preference gradually, reproducing the early curve. This experiment did not run that gradual variant.

## Limits
- An outside observer cannot tell from these measurements whether a preference locked in by chance or by genuine choice. The lock-in learner here formed its preference entirely through reinforced randomness. Nothing here measures consciousness, identity, or free will.
- The lock-in learner was explicitly built to reinforce early preferences. Its separation from the previous learner follows from that design.
- The noisy fake had extra memoryless noise, as in sim02, in addition to the small noise shared by all types.
- The previous learner's color preference was derived from its setpoint. Other ways of adding color attention to it could produce somewhat different results.
- Lock-in time is retrospective and depends on the chosen thresholds and averaging. The categorical measures favor agents with strong binary preferences.
- If two copies also share exactly the same internal randomness and receive identical inputs, these deterministic programs would behave identically. Independent internal randomness is what starts the divergence here.
