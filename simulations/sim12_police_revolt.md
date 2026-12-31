# Sim 12 — kingdom v3: policing and collective revolt

Sandbox only. No GitHub changes. Base is sim11 Run A, inherited posts, plus a parallel set on sim11 Run B, inherited posts with reputation. Two kingdoms, 40 agents each, about 85% farmers and 15% forces, partners degrade, own-mortality input, between-kingdom replacement, 150 generations, 3 runs per condition.

Sim11 diagnosis: no kingdom collapsed, and partner health stayed about 0.84–0.88, so internal predation was never costly enough for replacement to act.

## Design

- **Police**, a new force action. The force picks one tied farmer using evolvable weights on whether that farmer recently stole, recently hid, recently paid, and how much food the farmer holds. Punishment takes a fine and adds injury. Who gets punished is not fixed, so policing can land on thieves, hoarders, payers, or whoever the weights favor.
- **Revolt**, a new farmer action. Farmers who revolt in the same kingdom and step act together. Each farmer counts as 0.45 against a force counted as 1.0. Success probability is farmer strength divided by farmer strength plus force strength. Participants on both sides can be injured or killed. A successful revolt of at least 6 farmers can kill forces and seize the castle store. Deaths can lower a kingdom's living share and trigger the same replacement rule as sim10 and sim11.
- Joining is an evolvable choice. New inputs are recent extortion suffered, visible discontent (recent extortion in the kingdom plus the previous step's revolt share), and recent punishment. Food, partner need, and own-mortality risk were already inputs.
- Extra inputs are appended, so new conditions do not share sim11's genome layout. The controls call sim11 directly with sim11's seeds.

## Conditions

| Condition | Base | Police | Revolt |
|---|---|---|---|
| control_inherited | sim11 Run A | no | no |
| inherited_police | sim11 Run A | yes | no |
| inherited_revolt | sim11 Run A | no | yes |
| inherited_both | sim11 Run A | yes | yes |
| control_reputation | sim11 Run B | no | no |
| reputation_police | sim11 Run B | yes | no |
| reputation_revolt | sim11 Run B | no | yes |
| reputation_both | sim11 Run B | yes | yes |

Control run 0 of inherited matches sim11 Run A run 0: tribute 0.0093 and protection difference 0.169.

## Calibration

Parameters, chosen before looking at evolved outcomes:

- farmer power 0.45, force power 1.0
- revolt injury 0.10 to each participant
- farmer death chance 0.06 if the revolt fails, 0.02 if it succeeds
- force injury 0.10, scaled by success and by rebels per force
- force death chance 0.04 times success probability times rebels per force, plus 0.18 if the revolt succeeds and has at least 6 farmers
- police cost 0.02, fine up to 0.08, injury 0.05

Probe, 16 seeds, not evolution: forces are fixed to extort or fixed to raid. Farmers revolt with probability 0.35 if recently extorted, otherwise 0.02.

| Forced policy | Mean force fitness | Revolt rate | Force deaths from revolt | Farmer deaths from revolt | Lowest kingdom living share |
|---|---:|---:|---:|---:|---:|
| Always extort | 1.336 | 0.116 | 7.0 | 10.2 | 0.453 |
| Always raid | 1.539 | 0.020 | 0.25 | 1.6 | 0.545 |

Extortion minus raid force fitness: **-0.203**. Under this responsive-farmer probe, preying on own farmers is somewhat worse for the force than raiding, and still possible. If farmers revolt at a fixed rate that does not depend on extortion, extortion stays better than raiding, because both policies then face the same revolts. The comparison therefore depends on farmers actually answering extortion.

Random initial genomes revolt on about 8.7% of farmer choices. Evolved revolt later falls well below that.

Judgment call: force fitness includes the sim11 lineage bonus, half the tied farmers' fitness. The gap is still a comparison of the same fitness definition across the two forced policies.

## Late results, last 15 generations, mean of 3 runs

| Condition | Tribute | Protection | Extortion | Police | Revolt | Revolt size | Trigger | Raids | Coordination | In-kingdom | Productivity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| control inherited | 0.015 | -0.277 | — | 0 | 0 | 0 | — | 0.089 | 0.321 | 0.052 | 0.886 |
| inherited police | 0.011 | -0.160 | 0.230 | 0.311 | 0 | 0 | — | 0.078 | 0.285 | 0.005 | 0.874 |
| inherited revolt | 0.007 | -0.343 | 0.115 | 0 | 0.004 | 1.13 | -0.003 | 0.271 | 0.644 | 0.003 | 0.833 |
| inherited both | 0.009 | -0.154 | 0.148 | 0.204 | 0.003 | 1.06 | -0.002 | 0.107 | 0.422 | -0.032 | 0.795 |
| control reputation | 0.013 | -0.303 | — | 0 | 0 | 0 | — | 0.219 | 0.650 | -0.007 | 0.817 |
| reputation police | 0.009 | -0.442 | 0.342 | 0.116 | 0 | 0 | — | 0.054 | 0.303 | 0.002 | 0.854 |
| reputation revolt | 0.012 | -0.262 | 0.255 | 0 | 0.003 | 1.19 | -0.001 | 0.133 | 0.543 | -0.034 | 0.845 |
| reputation both | 0.006 | -0.028 | 0.122 | 0.189 | 0.003 | 1.19 | 0.003 | 0.270 | 0.670 | -0.109 | 0.839 |

Protection is guard rate minus prey rate. Trigger is the revolt rate among farmers recently extorted, minus the revolt rate among farmers who were not. Near zero means revolt did not follow extortion.

Early revolt rates were higher: inherited revolt 0.068, inherited both 0.046, reputation revolt 0.042, reputation both 0.027. By the end, revolt was about 0.3% of farmer choices, and late revolts were about one farmer, too small to succeed as a group. Final evaluations recorded no revolt deaths and no castle seizures, except reputation both with a final success fraction of 0.30 on very few events.

## Policing targets

Hit rate minus the base rate among available farmers:

| Condition | Early thief | Early hoarder | Early payer | Late thief | Late hoarder | Late payer |
|---|---:|---:|---:|---:|---:|---:|
| inherited police | +0.016 | -0.023 | -0.004 | -0.002 | -0.008 | +0.017 |
| inherited both | -0.039 | +0.035 | +0.018 | -0.007 | +0.014 | +0.062 |
| reputation police | -0.002 | +0.028 | +0.011 | +0.006 | -0.008 | +0.016 |
| reputation both | +0.025 | +0.011 | -0.007 | 0.000 | -0.013 | -0.033 |

Late, about 87–98% of available farmers had recently stolen, so thief targeting cannot be separated from picking a farmer at random. No condition shows a clear evolved preference for punishing thieves or hoarders. Inherited both late punishes payers a bit more than their base rate (+0.062). That is weak evidence of punishment falling on payers, not of fair enforcement.

Police became common in inherited police (late 0.311) and in both conditions (about 0.19–0.20), but it did not turn protection positive.

## Collapse, cultures, equilibrium

No run in any condition had a replacement. Lowest late kingdom living share in revolt conditions stayed about 0.68–0.77, above the 0.35 collapse threshold. Productivity stayed about 0.80–0.89.

Culture ratio, within-run kingdom distance divided by between-run distance, threshold 1.25:

| Condition | Ratio |
|---|---:|
| control inherited | 1.15 |
| inherited police | 0.76 |
| inherited revolt | 1.08 |
| inherited both | 1.04 |
| control reputation | 0.92 |
| reputation police | 0.98 |
| reputation revolt | 0.97 |
| reputation both | 0.91 |

None reaches 1.25.

No condition met the stationary mutualism check: late tribute at least 0.08, late protection at least 0.05, and late revolt below 0.03. Revolt is low, but tribute stays near 1% and protection stays negative. Reputation both is the closest on protection, late -0.028, and two of its three runs are slightly positive (+0.043 and +0.044), but tribute is 0.006.

There is no cycle of predation and revolt either. Late revolt varies very little (standard deviation about 0.002–0.004). The correlation between prey and next-generation revolt is mixed: +0.39 in reputation both, -0.30 in inherited revolt, -0.37 in reputation revolt. With revolt almost absent, that correlation is not a cycle.

## Bond checks and PIF

| Condition | Swap pass | Swap cost | Twin fraction | Persistence | Anticipatory |
|---|---:|---:|---:|---:|---:|
| control inherited | 0.000 | -8.13 | 0.312 | 0.951 | -0.021 |
| inherited police | 0.000 | -5.64 | 0.408 | 0.935 | -0.017 |
| inherited revolt | 0.000 | 8.05 | 0.525 | 1.014 | -0.002 |
| inherited both | 0.000 | -7.57 | 0.383 | 1.228 | 0.032 |
| control reputation | 0.004 | 6.89 | 0.613 | 0.990 | -0.006 |
| reputation police | 0.000 | 4.75 | 0.558 | 1.032 | -0.005 |
| reputation revolt | 0.000 | -9.75 | 0.237 | 1.219 | 0.029 |
| reputation both | 0.000 | 0.56 | 0.529 | 1.150 | 0.034 |

Swap fails everywhere. Twins stay below 0.70. Persistence passes everywhere.

Representative agents, one per run, under the sim05 rubric: 23 of 24 are PATIENT on PIF 3.5 and 3.6. The exception is reputation revolt run 0, which is COIN. The target-specific check removes all 23 PATIENTs and retains none.

Individually, PATIENT counts are 208, 226, 185, 163, 201, 196, 185, and 205 out of 240, in the table order above. The check removes every one of them.

## Reading

Adding police, revolt, or both did not produce a stable arrangement where forces protect and farmers pay. Revolt appeared early and then nearly disappeared, and it did not follow extortion. Because revolts stayed small and rare, they did not make kingdoms collapse, and replacement never acted. That leaves the sim11 diagnosis only partly tested: revolt was available as a cost, but it was not used enough to make internal predation costly at the kingdom level.

The calibration says the cost can exist if farmers revolt after extortion. The evolved farmers did not do that. Policing was used, but it did not clearly punish thieves rather than whoever was available, and late theft was so common that the thief comparison is weak.

Judgment calls: posts still keep their role, as in sim11, and the lineage fitness bonus is still there. The trigger measure uses recent extortion, not a stated intention. The stationary-mutualism rule is mine: tribute at least 0.08, protection at least 0.05, revolt below 0.03. Three runs per condition is enough to see that revolt faded, not enough to treat small protection differences between conditions as reliable.
