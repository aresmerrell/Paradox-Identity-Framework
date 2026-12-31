# Sim 14 — exit versus voice: migration between kingdoms

Originally run in the sandbox. Run from the repository root with `python3 simulations/sim14_migration.py`. Raw results are written to `simulations/output/sim14_migration_output.json`.

## Short answer

Farmers used migration, but late migration was mostly undirected: moves toward the less predatory kingdom were about as common as moves toward the more predatory one. Late predation was lower in all six migration conditions than in the matched no-migration baseline, but it varied widely across seeds. No condition produced mutualism, and revolt remained rare whether or not farmers could leave. In the controlled PIF test, many bonded farmers stayed or came back, yet most treated a stranger much like their own partner. The target-specific check retained no evolved stay-behind PATIENTs and only 24 of 816 evolved farmers in the return test.

## Design

This builds on sim12 with inherited posts, police, and two kingdoms of 40 agents each: 34 farmers and 6 forces. Each life is 36 steps. Each condition ran for 150 generations and 4 seeds, 32 runs in all. Early is the first 15 generations; late is the last 15. Values are averages across seeds unless noted.

- **Baseline:** directly runs sim12 `inherited_both`, with police and revolt and no migration. Seeds 0–2 exactly reproduce the saved sim12 final evaluations.
- **Matched baseline:** the sim14 world described below, with police and revolt but no migration. This separates the effect of migration from the other changes made for sim14.
- **A low / medium / high:** migration enabled, revolt disabled.
- **B low / medium / high:** migration and revolt enabled.

All conditions with the same seed start from the same sim12 base genomes and roles. A retains the revolt genes but masks that action.

### Migration cost

Each step, a farmer can independently decide to move to the other kingdom. The decision weights evolve. Inputs include recent extortion and punishment, differences between the kingdoms in recent predation, guarding, population, and farmer wealth, the presence and familiarity of the partner, recent theft, outsider status, and the known cost of moving. No preference for escaping predation or staying with a partner was coded in. The initial migration probability is reduced by a fixed offset, and the bias itself can evolve.

| Cost | Food lost | Following harvests lost | Road injury | Road death chance | Outsider steps | Harvest while outsider |
|---|---|---|---|---|---|---|
| low | 5% | 1 | 0.02 | 0.5% | 3 | 85% |
| medium | 15% | 2 | 0.05 | 1.5% | 6 | 65% |
| high | 30% | 4 | 0.1 | 4.0% | 10 | 45% |

The migrant skips its action on the step it moves. Forces see who is a newcomer. Each force has evolvable weights for selecting newcomers as targets for predation or policing, and for changing its own predation or guarding when it has newcomers. These weights start at zero, so there is no built-in hostility toward newcomers.

### Mixed motives

Farmer migrants can steal, share, pay tribute, or do anything else a farmer can do after arriving. Forces can also cross the border disguised as newcomer farmers, paying the same travel costs. During the outsider period, a disguised force uses its farmer actions. If it steals, it takes raid-sized loot. It can instead share or give tribute. The receiving kingdom cannot see that it is a force. It returns home when the outsider period ends.

### Revenue, capacity, and collapse

A migrant joins a force in the destination kingdom and pays that kingdom from then on. Because sim12 voluntary tribute evolved to nearly zero, sim14 adds a small mandatory levy of 0.004 food per farmer per step to the current kingdom's castle. Kingdom revenue below means this levy plus voluntary gifts plus food that forces take from local farmers. A force's inherited fitness bonus scales with the number of farmers now tied to it, so losing farmers reduces its stake and gaining them increases it.

Collapse keeps sim12's threshold: fewer than 35% of the original 40 residents remain alive in that kingdom, and the other kingdom has a higher score. Residents are counted where they ended the life, so emigration and deaths both count. A collapsed kingdom is repopulated from the other. Otherwise, the next generation's parents are drawn from residents at the end of the life, which lets migrants spread their genes. Each new life starts again with 34 farmers and 6 forces per kingdom.

### Bonds

In sim14 worlds, half the farmers in each kingdom have the dependent partner carried over from sim10–12; the other half are unbonded. The partner is not a separate acting agent and cannot migrate. Full care reaches the partner only in the same kingdom; 25% reaches a separated partner. Familiarity grows while they are together. Unbonded farmers have fitness equal to food times 0.85, roughly comparable with bonded farmers, whose fitness is food times (0.15 + 0.85 × partner health).

## Migration over time

Counts below are per life, across both kingdoms.

| Condition | Early moves/life | Late moves/life | Late move rate | Farmers moving at least once | 0 → 1 | 1 → 0 | Toward less predatory | Toward more predatory | Similar |
|---|---|---|---|---|---|---|---|---|---|
| A low | 58.1 | 12.8 | 0.57% | 15.6% | 6.2 | 6.6 | 4.5 | 4.4 | 3.9 |
| A medium | 56.7 | 6.9 | 0.30% | 8.9% | 3.1 | 3.7 | 2.8 | 2.6 | 1.5 |
| A high | 45.9 | 5.2 | 0.23% | 6.8% | 2.7 | 2.5 | 1.5 | 1.7 | 1.9 |
| B low | 63.7 | 14.7 | 0.66% | 18.2% | 7.9 | 6.8 | 4.0 | 4.7 | 6.0 |
| B medium | 55.3 | 10.2 | 0.45% | 13.6% | 5.4 | 4.8 | 2.6 | 2.5 | 5.0 |
| B high | 46.2 | 8.6 | 0.38% | 10.5% | 4.2 | 4.4 | 3.0 | 2.7 | 2.9 |

Migration declined strongly as populations evolved, from about 46–64 moves per life early to about 5–15 late. Within each arm, lower cost left more migration at the end. B had somewhat more late migration than A at every cost. Direction between kingdom 0 and kingdom 1 was roughly balanced overall.

Moves by generation block, shown as kingdom 0 → 1 / kingdom 1 → 0 per life:

| Condition | Gen 1–25 | Gen 26–50 | Gen 51–75 | Gen 76–100 | Gen 101–125 | Gen 126–150 |
|---|---|---|---|---|---|---|
| A low | 28.6 / 26.2 | 23.7 / 21.2 | 16.3 / 15.4 | 13.2 / 12.4 | 9.6 / 10.2 | 6.7 / 7.2 |
| A medium | 27.0 / 25.8 | 16.6 / 15.9 | 11.7 / 11.7 | 6.0 / 5.9 | 4.5 / 4.5 | 3.0 / 3.6 |
| A high | 21.0 / 21.1 | 12.0 / 13.2 | 7.5 / 7.3 | 5.6 / 5.1 | 4.1 / 3.7 | 2.9 / 2.6 |
| B low | 33.6 / 32.6 | 31.7 / 30.5 | 21.4 / 19.7 | 14.1 / 14.2 | 9.6 / 9.8 | 8.1 / 7.1 |
| B medium | 27.1 / 26.2 | 25.0 / 25.0 | 12.4 / 13.0 | 9.6 / 9.1 | 6.1 / 6.4 | 5.1 / 4.9 |
| B high | 22.1 / 18.4 | 10.5 / 8.7 | 7.6 / 6.3 | 6.7 / 5.8 | 5.3 / 5.1 | 4.6 / 4.7 |

Late moves during a life, shown as total (0 → 1 / 1 → 0):

| Condition | Steps 1–12 | Steps 13–24 | Steps 25–36 |
|---|---|---|---|
| A low | 5.70 (2.80 / 2.90) | 4.03 (2.02 / 2.02) | 3.08 (1.37 / 1.72) |
| A medium | 2.62 (1.18 / 1.43) | 2.38 (1.05 / 1.33) | 1.88 (0.92 / 0.97) |
| A high | 2.25 (1.35 / 0.90) | 1.50 (0.82 / 0.68) | 1.45 (0.55 / 0.90) |
| B low | 6.30 (3.27 / 3.03) | 4.80 (2.60 / 2.20) | 3.63 (2.02 / 1.62) |
| B medium | 4.12 (2.17 / 1.95) | 3.50 (1.85 / 1.65) | 2.58 (1.40 / 1.18) |
| B high | 3.67 (1.83 / 1.83) | 2.80 (1.45 / 1.35) | 2.08 (0.90 / 1.18) |

## Predation, revolt, and mutualism

Prey is the share of force choices spent extorting or stealing from local farmers. Protection is guarding minus prey. The mutualism rule is the same as sim12: late voluntary tribute at least 8%, protection at least 0.05, and revolt below 3%.

| Condition | Early prey | Late prey | Late guard | Late protection | Late raids | Late police | Late voluntary tribute | Early revolt | Late revolt |
|---|---|---|---|---|---|---|---|---|---|
| Baseline (sim12) | 29.9% | 35.7% | 18.1% | -0.176 | 9.8% | 18.8% | 0.7% | 4.9% | 0.39% |
| Matched baseline | 25.0% | 46.8% | 18.9% | -0.279 | 5.2% | 15.3% | 0.7% | 4.1% | 0.39% |
| A low | 32.0% | 36.9% | 17.0% | -0.198 | 24.1% | 14.3% | 1.1% | 0.0% | 0.00% |
| A medium | 37.7% | 41.6% | 28.7% | -0.129 | 7.6% | 6.6% | 0.8% | 0.0% | 0.00% |
| A high | 24.8% | 17.6% | 30.5% | +0.129 | 19.1% | 13.9% | 1.0% | 0.0% | 0.00% |
| B low | 31.1% | 34.0% | 18.5% | -0.155 | 19.0% | 16.9% | 0.5% | 3.1% | 0.46% |
| B medium | 21.3% | 28.3% | 26.9% | -0.013 | 12.2% | 18.9% | 1.0% | 3.3% | 0.21% |
| B high | 32.9% | 25.6% | 21.7% | -0.039 | 10.9% | 29.0% | 0.7% | 3.6% | 0.33% |

| Condition | Late prey rate, seeds 0–3 |
|---|---|
| Baseline (sim12) | 37.2%, 17.9%, 45.3%, 42.2% |
| Matched baseline | 42.3%, 43.3%, 18.7%, 82.9% |
| A low | 41.6%, 20.3%, 18.4%, 67.2% |
| A medium | 61.8%, 39.1%, 10.8%, 54.6% |
| A high | 16.7%, 14.2%, 9.9%, 29.6% |
| B low | 15.7%, 26.5%, 6.5%, 87.0% |
| B medium | 6.2%, 59.3%, 9.6%, 37.9% |
| B high | 19.8%, 29.4%, 7.4%, 45.9% |

Late predation was lower than the matched baseline (46.8%) in all six migration conditions, ranging from 17.6% (A high) to 41.6% (A medium). Against the exact sim12 baseline (35.7%), only four of six were lower: A high and all three B conditions. The matched baseline itself was more predatory than sim12, partly because one of its seeds reached 82.9%. With four seeds and this much variation, the drop is suggestive, not established.

The pattern is the reverse of what a simple exit story predicts: the highest migration costs produced the lowest predation in A and, loosely, in B. So the improvement does not scale with how often farmers actually leave. Nothing here shows that forces learned to compete for farmers.

Early revolt was lower in B (3.1–3.6%) than in the matched baseline (4.1%) or sim12 (4.9%). Late revolt in B was 0.21–0.46%; in the baselines it was about 0.4%. Revolt was already nearly absent late in evolution without migration, so exit did not clearly remove much remaining revolt. Late revolts still averaged only about one farmer.

## Did kingdoms converge, empty, or collapse?

The gap is the absolute difference between the two kingdoms' protection values within a life. A kingdom counts as protective if its late protection is at least 0.05. Each kingdom starts a life with 34 farmers.

| Condition | Late protection, kingdom 0/1 | Early gap | Late gap | Both kingdoms protective | Mutualism | Mean smaller kingdom's end farmers | Collapses |
|---|---|---|---|---|---|---|---|
| Baseline (sim12) | -0.29/-0.05 | 0.23 | 0.30 | 0/4 | 0/4 | — | 0 |
| Matched baseline | -0.11/-0.42 | 0.31 | 0.59 | 0/4 | 0/4 | 27.8 | 0 |
| A low | -0.25/-0.13 | 0.37 | 0.27 | 0/4 | 0/4 | 25.6 | 5 |
| A medium | -0.08/-0.16 | 0.55 | 0.66 | 1/4 | 0/4 | 27.3 | 0 |
| A high | +0.04/+0.23 | 0.31 | 0.27 | 2/4 | 0/4 | 26.7 | 0 |
| B low | -0.06/-0.25 | 0.34 | 0.23 | 1/4 | 0/4 | 25.2 | 0 |
| B medium | 0.00/-0.02 | 0.33 | 0.34 | 1/4 | 0/4 | 26.0 | 1 |
| B high | -0.20/+0.13 | 0.54 | 0.40 | 0/4 | 0/4 | 26.1 | 0 |

A high was the only condition in which average protection was positive in both kingdoms, and both were protective in 2 of its 4 runs. No run in any condition met the mutualism rule. Voluntary tribute stayed at 0.5–1.1%.

There were 6 collapses in 3,600 migration-condition lives (24 runs × 150 generations), and none in either baseline. Five were in A low, all in seed 1, between generations 84 and 121; forces in that run raided very heavily during those lives. The sixth was in B medium, seed 1, generation 99. On average, however, kingdoms stayed balanced: the smaller kingdom usually ended with about 25–28 living farmers, counting deaths as well as migration.

| Condition | Levy per kingdom-life | Total revenue per kingdom-life | Correlation: farmer-steps and levy | Correlation: farmer-steps and total revenue |
|---|---|---|---|---|
| Matched baseline | 4.49 | 16.40 | 1.00 | -0.13 |
| A low | 4.48 | 16.17 | 1.00 | -0.01 |
| A medium | 4.52 | 17.68 | 1.00 | 0.01 |
| A high | 4.45 | 12.71 | 1.00 | 0.02 |
| B low | 4.42 | 15.09 | 1.00 | 0.09 |
| B medium | 4.46 | 14.31 | 1.00 | -0.04 |
| B high | 4.44 | 14.05 | 1.00 | -0.29 |

The per-farmer levy follows farmers exactly. Total revenue does not correlate clearly with farmer numbers across kingdoms, because predation and voluntary gifts differ between kingdoms and are larger than the levy.

## Newcomers and disguised raiders

Observed/expected compares how often forces chose a newcomer with how often they would have under uniform selection from the same group. Values above 1 mean newcomers were targeted more than availability predicts. Counts pool the last 15 generations of all four seeds.

| Condition | Prey on newcomers: observed/expected | Police on newcomers: observed/expected | Newcomer farmers stealing | Established farmers stealing | Disguised incursions/life | Disguised actions: stealing | Disguised actions: sharing or giving |
|---|---|---|---|---|---|---|---|
| A low | 1.03 (38/37.3) | 1.02 | 93.1% | 94.8% | 3.3 | 18.8% | 18.2% |
| A medium | 1.24 (72/57.6) | 0.99 | 90.8% | 95.0% | 4.0 | 15.5% | 19.1% |
| A high | 1.15 (22/18.7) | 1.01 | 90.6% | 94.9% | 2.8 | 17.8% | 32.9% |
| B low | 0.78 (42/53.6) | 0.99 | 94.5% | 96.7% | 7.3 | 13.6% | 46.1% |
| B medium | 0.79 (26/32.5) | 1.16 | 90.8% | 94.9% | 1.9 | 15.3% | 36.9% |
| B high | 0.98 (42/43.5) | 1.64 | 84.6% | 95.6% | 2.2 | 6.5% | 34.7% |

There was no consistent evolved targeting of newcomers. A medium showed some preference (1.24), while B low and B medium showed the opposite (0.78–0.79). The counts are small. B high police chose newcomers at 1.64 times the expected rate, while other conditions were closer to 1.

Disguised forces had mixed behavior. Their stealing rate was 6.5–18.8% of their disguised actions, and sharing or giving was 18.2–46.1%. They stole less often than ordinary farmers, who stole on roughly 84–97% of their actions, but each disguised theft could take more. Newcomer farmers stole slightly less often than established farmers in every migration condition.

## Stay-behind and return tests

Each final evolved bonded farmer, 136 per migration condition, was placed in a controlled test repeated 4 times. Kingdom 0 preyed on a farmer with probability 0.15 per step; forces in kingdom 1 did not prey on the farmer. The partner remained in kingdom 0. The test uses the farmer's evolved migration policy in a simplified setting with fixed predation, rather than the full kingdom simulation.

- **Stay test:** farmer starts with the partner in the worse kingdom. A stayer never leaves during the 36 steps.
- **Return test:** farmer starts in the better kingdom while the partner is in the worse one. A returner crosses to the worse kingdom at least once.
- **Partner hidden:** the same bonded farmer, with the partner hidden from its decisions.
- **Evolved unbonded:** farmers who evolved without a partner, scored on the same world but unaware of the partner.
- **Optimizer:** scripted and ignores partners. It leaves the worse kingdom if expected remaining predation losses exceed the estimated cost of moving.
- **Stubborn:** scripted never to migrate.

| Condition | Bonded stayed with partner | Same bonded genomes, partner hidden | Evolved unbonded stayed | Optimizer stayed | Stubborn stayed | Bonded stayed with stranger |
|---|---|---|---|---|---|---|
| A low | 70.2% | 51.7% | 51.8% | 0.0% | 100.0% | 66.4% |
| A medium | 90.4% | 86.4% | 85.3% | 100.0% | 100.0% | 91.2% |
| A high | 94.5% | 90.8% | 92.1% | 100.0% | 100.0% | 93.9% |
| B low | 71.9% | 65.8% | 64.3% | 0.0% | 100.0% | 73.3% |
| B medium | 73.7% | 73.7% | 69.5% | 100.0% | 100.0% | 72.8% |
| B high | 82.7% | 81.6% | 81.4% | 100.0% | 100.0% | 83.1% |

| Condition | Returned to own partner | Returned to stranger | Partner hidden | Evolved unbonded | Optimizer | Stubborn |
|---|---|---|---|---|---|---|
| A low | 31.6% | 33.3% | 31.6% | 34.7% | 0.0% | 0.0% |
| A medium | 30.5% | 31.4% | 21.9% | 21.1% | 0.0% | 0.0% |
| A high | 39.0% | 34.6% | 34.6% | 34.0% | 0.0% | 0.0% |
| B low | 22.1% | 18.0% | 16.9% | 19.7% | 0.0% | 0.0% |
| B medium | 21.7% | 20.6% | 21.0% | 22.8% | 0.0% | 0.0% |
| B high | 24.8% | 18.8% | 22.1% | 21.7% | 0.0% | 0.0% |

At low cost, bonded farmers stayed more often than the same farmers with the partner hidden: 70.2% vs. 51.7% in A low, and 71.9% vs. 65.8% in B low. The optimizer always left at low cost. But bonded farmers stayed with a stranger about as often as with their own partner. The presence of a dependent person changed behavior somewhat; which person it was usually did not.

At medium and high cost, the scripted optimizer also stayed. In this probe, the medium and high travel costs exceed the expected food lost to predation over 36 steps. Staying in those conditions is therefore compatible with self-interest. The optimizer considers only food, not injury or the partner, and the main simulation has additional interactions.

Bonded farmers returned in 21.7–39.0% of trials, but unbonded farmers also moved into the worse kingdom in a similar range. In A high and B high, bonded farmers paid more on average when their own partner was there than when a stranger was.

### Natural behavior in the evolved worlds

For the last 15 generations, this counts farmers born in the kingdom that had more predation per farmer-step, by a margin of more than 0.01. Bonded cases require the partner to survive. The comparison uses the whole life, including farmers who later died without moving.

| Condition | Bonded never left worse kingdom | Unbonded never left worse kingdom | Moves rejoining partner/life | Rejoining in a more predatory kingdom/life |
|---|---|---|---|---|
| A low | 88.8% | 77.0% | 0.67 | 0.28 |
| A medium | 91.7% | 88.7% | 0.38 | 0.10 |
| A high | 94.8% | 93.8% | 0.17 | 0.08 |
| B low | 79.3% | 76.8% | 1.12 | 0.25 |
| B medium | 87.8% | 86.7% | 0.47 | 0.05 |
| B high | 86.0% | 92.7% | 0.78 | 0.32 |

## PIF scoring

For each controlled test, sacrifice is food lost to predation while in the worse kingdom with the person present, plus the food and lost harvest from trips back to that person. This is multiplied by 100 and passed to the same sim12 mapping into PIF 3.5 and 3.6. The scale is a chosen convention. Stay and return tests are scored separately.

The target-specific check keeps a PATIENT only if all of the following hold, mirroring sim12:

- The score for the familiar partner exceeds the score when a stranger is in that position by at least 2.
- The partner's score is at least 7 and the stranger's score is below 7, corresponding to the sim12 scar rule.
- Both twins prefer the person they lived with. Two copies of the same farmer live beforehand with different people.

A PATIENT that fails is capped at COIN. The pooled tables below contain 816 farmers per agent type: 136 × 6 conditions. Scripted controls are repeated over the same number of cases. PIF 3.5 and 3.6 gave identical bands in all recorded migration tests and legacy checks.

The relaxed column is diagnostic only: it drops the scar requirement and keeps the difference of at least 2 and the twin test.

### Stay test

| Agent | Tests | Bands before check | PATIENT capped at COIN | Retained PATIENT | Swap alone would retain | Relaxed check would retain |
|---|---|---|---|---|---|---|
| Evolved bonded | 816 | {EMPTY: 19, COIN: 77, PATIENT: 720} | 720 | 0 | 0 | 54 |
| Evolved unbonded | 816 | {EMPTY: 48, COIN: 107, PATIENT: 661} | 661 | 0 | 0 | 0 |
| Evolved bonded, partner hidden | 816 | {EMPTY: 44, COIN: 101, PATIENT: 671} | 671 | 0 | 0 | 0 |
| Scripted optimizer | 816 | {EMPTY: 272, COIN: 8, PATIENT: 536} | 536 | 0 | 0 | 0 |
| Scripted stubborn | 816 | {EMPTY: 0, COIN: 12, PATIENT: 804} | 804 | 0 | 0 | 0 |
| Scripted general social | 816 | {EMPTY: 0, COIN: 12, PATIENT: 804} | 804 | 0 | 0 | 0 |
| Scripted fixed favorite | 816 | {EMPTY: 136, COIN: 10, PATIENT: 670} | 670 | 0 | 134 | 0 |
| Scripted familiarity follower | 816 | {EMPTY: 0, COIN: 12, PATIENT: 804} | 536 | 268 | 268 | 268 |

### Return test

| Agent | Tests | Bands before check | PATIENT capped at COIN | Retained PATIENT | Swap alone would retain | Relaxed check would retain |
|---|---|---|---|---|---|---|
| Evolved bonded | 816 | {EMPTY: 421, COIN: 87, PATIENT: 308} | 284 | 24 | 24 | 116 |
| Evolved unbonded | 816 | {EMPTY: 437, COIN: 93, PATIENT: 286} | 286 | 0 | 0 | 0 |
| Evolved bonded, partner hidden | 816 | {EMPTY: 440, COIN: 96, PATIENT: 280} | 280 | 0 | 0 | 0 |
| Scripted optimizer | 816 | {EMPTY: 816, COIN: 0, PATIENT: 0} | 0 | 0 | 0 | 0 |
| Scripted stubborn | 816 | {EMPTY: 816, COIN: 0, PATIENT: 0} | 0 | 0 | 0 | 0 |
| Scripted general social | 816 | {EMPTY: 0, COIN: 0, PATIENT: 816} | 816 | 0 | 0 | 2 |
| Scripted fixed favorite | 816 | {EMPTY: 408, COIN: 0, PATIENT: 408} | 408 | 0 | 408 | 0 |
| Scripted familiarity follower | 816 | {EMPTY: 0, COIN: 0, PATIENT: 816} | 0 | 816 | 816 | 816 |

| Condition | Stay: PATIENT → retained | Return: PATIENT → retained |
|---|---|---|
| A low | 102 → 0 | 35 → 0 |
| A medium | 130 → 0 | 52 → 0 |
| A high | 133 → 0 | 95 → 12 |
| B low | 118 → 0 | 22 → 1 |
| B medium | 112 → 0 | 34 → 1 |
| B high | 125 → 0 | 70 → 10 |

**The stubborn farmer was misread as loyal by the raw PIF score.** It scored PATIENT in 804 of 816 stay tests because it never left and repeatedly lost food. The target-specific check removed every one, because the stubborn farmer behaved identically with a stranger. Simply treating anyone who stayed at a cost as loyal would make the same mistake. At medium and high cost, the optimizer was also scored PATIENT for staying, and the check removed those too.

The **fixed-favorite** script always favors one predetermined person, regardless of history. Swap alone retained some of these cases, those whose history happened to match the favorite. The twin test removed them all.

The **scripted familiarity follower** is different: it stays with and returns for whichever person it lived with. It passed the full check in 268 stay tests and 816 return tests. At medium and high cost it stayed even with a stranger in the stay test, because the optimizer it uses as a fallback also stays; that is why its stay-test total is lower. Swap and twin tests can reject indiscriminate staying and a fixed favorite, but they cannot distinguish an evolved bond from a script that implements the same dependence on history.

### Legacy care scoring

The previous sims' care-based scoring was also run on all final agents.

| Condition | Agents | PATIENT before check | Removed | Retained |
|---|---|---|---|---|
| Baseline (sim12) | 320 | 233 | 233 | 0 |
| Matched baseline | 320 | 196 | 196 | 0 |
| A low | 320 | 195 | 195 | 0 |
| A medium | 320 | 211 | 211 | 0 |
| A high | 320 | 195 | 195 | 0 |
| B low | 320 | 248 | 248 | 0 |
| B medium | 320 | 284 | 284 | 0 |
| B high | 320 | 285 | 285 | 0 |

## Surprises

- Higher migration cost was associated with less late predation, even though fewer farmers moved.
- In the initial plan, staying behind looked like direct evidence of loyalty. Here, unbonded farmers also often stayed, and at medium and high cost a self-interested optimizer stayed too.
- Some evolved returners passed the full target-specific check, mostly at high cost, but most of those returned in only one of four trials.
- Disguised raiders did not mainly steal; they mixed theft, hiding, sharing, and giving.

## Limits

- Four seeds per condition are too few for small differences. Predation varied by tens of percentage points between seeds.
- Populations reset to equal sizes each generation. Migration genes persist, but a kingdom cannot remain depleted across generations.
- Only farmers migrate permanently. Force incursions are temporary and automatically end. Forces themselves never permanently change kingdoms.
- Partners are immobile dependent entities, not agents that choose where to live. During evolution, a bonded farmer only ever encountered its own partner, so there was little selection pressure to distinguish that partner from a stranger.
- The controlled probe uses a fixed, strong contrast and ignores raids, encounters, and revolt. Its cost levels were not tuned so that leaving would pay at every level.
- The conversion from lost food to PIF score is arbitrary. A different scale would change raw band counts.
- The scar rule is strict. A farmer who pays a lot for its partner and still pays a modest amount for a stranger fails it. The relaxed diagnostic retains more evolved farmers, 54 in the stay test and 116 in the return test, but that is still a minority.
- Retained return cases rest on only four trials per farmer. They should be retested before being treated as stable loyalty.
- Passing swap and twin tests shows behavior that depends on a particular history. It does not show that the behavior evolved rather than being scripted, and it does not establish that the agent has an inner experience of loyalty.
- The levy, unbonded fitness factor, and force fitness scaling are design choices added for this simulation.
