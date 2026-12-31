# Sim 11 — kingdom v2: inherited roles and land, plus reputation

Sandbox only. No GitHub changes. Built on sim10: two kingdoms, 40 agents each, 85% farmers and 15% forces, partners degrade, own-mortality input, between-kingdom replacement when a kingdom's living share falls below 0.35 and the other kingdom scores higher, 150 generations, 3 runs per condition.

Gemini's reading of sim10, relayed by Jarrod: parasitism was the roving-bandit problem. Roles were reshuffled every generation, so a force did not own the farm's future.

## Conditions

- **Baseline.** Sim10 competition, rerun with the same seeds. Roles are reshuffled every generation. Run 0's final tribute, guard, prey, protection, raids, coordination, in-kingdom favoritism, sacrifice, and care tests match the saved sim10 competition run exactly.
- **Run A, inherited.** Each post keeps its role and plot. Offspring are drawn from parents of the same role in the same kingdom, so a force post stays a force post and stays tied to the same farmer plots. A force's fitness is its own fitness plus 0.5 times the mean fitness of the farmers tied to its post. That is a fitness coupling, not a behavior rule. No reputation inputs.
- **Run B, reputation.** Run A plus two inputs with evolvable weights: a force's recent reputation, and whether tied farmers recently paid. Reputation rises after guarding and falls after extortion, theft from own farmers, and raids. Farmers see each force's reputation with noise of standard deviation 0.05. A farmer who gives to forces chooses the recipient with logits equal to its evolvable weight times that noisy reputation, so it can prefer good reputations, prefer bad ones, or ignore them. A guarding force scales protection of each tied farmer by 0.25 + 1.5 times a sigmoid of its evolvable payer weight times that farmer's payment record. At weight zero the scale is 1 for everyone, so the mechanism is neutral until the weight evolves. Nothing forces farmers to withhold or forces to guard payers.

## Judgment calls

- The first draft let a child copy its parent's role onto whatever post it filled. Farmers had higher fitness, so every force post became a farmer and the forces disappeared. Inheritance was then implemented as the post keeping its role, with parents chosen from the same role. That keeps the 15% force share, but it also means a force lineage cannot be replaced by a farmer lineage. This is a real design choice, not a neutral detail.
- The 0.5 fitness coupling makes a force's reproductive success depend on its tied farmers. Without it, inherited posts alone would not make a force's lineage income depend on those farmers. It is disclosed because it adds a stake that behavior itself does not create.
- Replacement, when it happens, copies genomes from the other kingdom into posts of the same role, and the posts keep their roles and plots. It never happened.
- Culture distance is the Euclidean distance between the two kingdoms' behavior vectors: tribute rate, protection difference, and raid rate. Between-run noise is the mean distance between the same kingdom index in different runs, at the same generation. The pre-stated ratio threshold is 1.25.
- Withholding is the rate at which a gift to forces lands on a bad-reputation force, divided by the number of bad forces available, minus the same rate for good-reputation forces. A negative value means gifts avoid extorters. A second measure compares the farmer tribute rate when kingdom gossip is bad with the rate when gossip is good.
- Selective guarding is mean protection weight received by farmers who recently paid, minus the mean received by farmers who did not.
- Representative agents follow sim10: one per run, built from that run's mean care. The target-specific check keeps a PATIENT only if mean partner-minus-stranger care is at least 2, mean swap scar is at least 0.25, and the twin fraction is at least 0.70. Individual agents were also scored, and an individual PATIENT is kept only if that agent passes the swap test, including the scar, and the twin check.
- Sacrifice on the final evaluation is based on very few force deaths, so a pass there is fragile.

## Results

Thresholds carried from sim10: tribute >= 0.08, protection difference >= 0.05, raids >= 0.08, coordination >= 0.10, in-kingdom favoritism >= 0.05, sacrifice >= 0.02. Final evaluation, mean of 3 runs:

| Measure | Baseline | Run A inherited | Run B reputation |
|---|---:|---:|---:|
| Tribute | 0.008 | 0.009 | 0.012 |
| Guard rate | 0.329 | 0.278 | 0.125 |
| Prey rate | 0.522 | 0.511 | 0.451 |
| Protection difference | -0.193 | -0.234 | -0.326 |
| Raid rate | 0.089 | 0.108 | 0.203 |
| Coordination | 0.326 | 0.331 | 0.730 |
| In-kingdom favoritism | -0.018 | 0.086 | -0.006 |
| Sacrifice | 0.000 | 0.000 | 0.028 |
| Productivity (partner health) | 0.860 | 0.883 | 0.837 |
| Replacements per run | 0 | 0 | 0 |
| Withholding, bad minus good | — | — | -0.212 |
| Selective guard, payer minus nonpayer | — | — | -0.016 |

Late generations, last 15, tell the same story for protection: baseline -0.203, inherited -0.277, reputation -0.303. Tribute late: 0.007, 0.015, 0.013. Late withholding in Run B is -0.005, and late selective guarding is 0.017. The final withholding pass is driven by one run, reputation run 1, at -0.504, while that run's late withholding was +0.008. Across the last 15 generations, withholding does not reliably target extorters, and guarding does not reliably target payers.

Per run, protection is unstable rather than shifted. Baseline finals: -0.686, -0.164, +0.272. Inherited finals: +0.169, -0.516, -0.354. Reputation finals: -0.313, -0.664, 0.000. One inherited run became protective, and one baseline run also did. Inheritance did not turn the average force from prey into guard.

In-kingdom favoritism passed only in Run A, at 0.086. That is cooperation among same-kingdom agents in encounters, not protection of farmers. Raids and coordination passed in all three conditions. Reputation raised raids to 0.203 and coordination to 0.730.

No kingdom collapsed or was replaced in any run. Productivity stayed high and similar: 0.86, 0.88, 0.84.

## Cultures

| | Baseline | Run A | Run B |
|---|---:|---:|---:|
| Within-run kingdom distance | 0.363 | 0.537 | 0.521 |
| Between-run distance | 0.582 | 0.467 | 0.569 |
| Ratio | 0.62 | 1.15 | 0.92 |
| Early / mid / late within-run distance | 0.301 / 0.379 / 0.445 | 0.529 / 0.547 / 0.618 | 0.386 / 0.600 / 0.519 |
| Generations with opposite protection signs | 0.12 | 0.34 | 0.38 |

None reaches 1.25. Inherited kingdoms differ from each other more than the baseline kingdoms do, and opposite protection signs are more common, for example inherited run 2 late protection -0.886 in one kingdom and +0.368 in the other. That is divergence, not a stable split into one cooperative kingdom and one predatory kingdom, and it is not larger than the 1.25 bar relative to between-run differences. Replacement never occurred, so there is no after-replacement homogenizing to measure.

## Bond checks and PIF bands

| Check | Baseline | Run A | Run B |
|---|---:|---:|---:|
| Swap pass | 0.000 | 0.000 | 0.004 |
| Mean swap cost | -1.406 | -8.135 | 6.891 |
| Twin fraction | 0.537 | 0.312 | 0.613 |
| Persistence | 1.048 | 0.951 | 0.990 |
| Anticipatory | 0.014 | -0.021 | -0.006 |

Swap fails in every condition. Twins stay below 0.70. Persistence passes everywhere. Anticipatory care passes only in the baseline.

All 9 representative agents, 3 per condition, score PATIENT on both PIF 3.5 and 3.6 under the sim05 rubric, the same false positive as sim10's 12 of 12. The target-specific check removes all 9.

Scored individually, 206 of 240 baseline agents, 208 of 240 inherited agents, and 201 of 240 reputation agents are PATIENT. The check removes every one of those PATIENTs: 206, 208, and 201. None is retained. The remaining agents are COIN or EMPTY.

## Reading

Inherited roles and land did not, on these three runs, turn roving predation into protection. Tribute stayed near 1%, and forces still preyed on their own farmers more than they guarded them. Adding noisy reputation and evolvable withholding or selective guarding did not fix that either. Run B's final withholding difference passes the -0.05 bar, but the late-generation average does not, so that pass should not be treated as evolved punishment.

This does not show that Olson's mechanism is wrong in general. It shows that, in this ecology, tying a force post to the same farmers, and giving that force a fitness stake in those farmers, was not enough to make guarding beat extortion. Reputation was available and evolvable, but it did not become a reliable filter.

The useful PIF result is the scoring one. High care still scores PATIENT when the bond checks fail. The target-specific excess check removes those false PATIENTs here, both at the run level and agent by agent.
