# Sim 15 — duality agents

Originally run in the sandbox. Run from the repository root with `python3 simulations/sim15_duality.py`. Raw results are written to `simulations/output/sim15_duality_output.json`.

## Short answer

Evolved dual agents did use their own history. With the situation held constant, they accepted a costly bond action more often after shared reciprocated history (44.4%) than with a stranger (29.3%), a mere co-resident (27.8%), or a partner that had burned them (23.5%). The coin-flip waverer and the fixed-weight dual showed almost no such difference. When choosing among neighbors, dual agents more often helped the neighbor with shared costly history (39.5%) than the co-resident (10.3%). The proximity-follower always helped the co-resident.

That does not make duality a reliable PIF signal. Dual agents did not lean toward the bond more when the partner was vulnerable (+0.009). Their choices varied less than coin flips, but not by a wide margin (variance 0.146 vs 0.235). The target-specific check retained only 4 of 576 dual agents, while it retained all 576 proximity-followers. The chosen-versus-co-resident test separates the proximity-follower from the dual agents. The history test separates the coin-flip and the fixed-weight dual from the dual agents, but a raw correlation between history and choice does not separate the proximity-follower, because co-residence itself predicts both its history exposure and its choice.

## Design

This is a simpler bonded-partner world, not the full kingdom simulation. Each agent has three neighbor slots:

- slot 0, the co-resident, encountered more often during ordinary life
- slot 1, another neighbor
- slot 2, a stranger introduced only in tests

A history phase lasts 24 steps. At each step the agent meets one neighbor and may pay 0.06 to help. The neighbor may reciprocate with 0.11 food or burn the agent for 0.09. Neighbor traits differ: reciprocator, neutral, or burner. Traits are assigned randomly across slots, so costly shared history can land on someone other than the co-resident.

Dual agents have two drives, computed separately:

- **Self drive** sees the cost, the agent's reserve, and whether the agent has been burned.
- **Bond drive** sees the partner's need, familiarity with that partner, reciprocation from that partner, and burns from that partner.

Each drive produces a positive strength. The probability of the bond action is a competition between those two strengths, with an evolvable temperature and a small evolvable chance of lapsing to 50/50. This is not one weighted sum of mixed pros and cons: each drive reads only its own inputs, and the choice depends on which strength is larger. A difference of two strengths can still be written as a comparison, so this is an operational split, not proof of an inner conflict.

History updates are evolvable: familiarity grows with costly help and, slowly, with co-residence; reciprocation and burns update partner-specific traces.

Fitness during evolution is own resources plus 0.35 times the mean health of the two neighbors. Six seeds, population 96, 120 generations.

### Controls

- **Fixed-weight dual:** the same evolved dual genes, but history inputs are switched off. Both drives remain, and current cost and partner need can still matter.
- **Single-channel optimizer:** pays only if the cost is zero. In these tests the cost is positive, so it never pays.
- **Coin-flip waverer:** chooses the bond action with probability 0.5, regardless of history or partner.
- **Proximity-follower:** chooses the bond action only for the co-resident.
- **Stubborn:** always chooses the bond action. If it must pick one neighbor, it picks the co-resident.

### Tests

Before controlled tests, resources and reserve are reset so the situation is the same. Histories are imposed:

- **shared:** costly exchanges with slot 1, reciprocation probability 0.80
- **burned:** interactions with slot 1, burn probability 0.75
- **co-resident only:** presence with slot 0, no costly exchange
- **stranger:** no contact

The stay test uses medium cost 0.10 and a vulnerable partner, need 0.85, repeated 16 times. Stress compares need 0.85 with need 0.15. The return test uses high cost 0.18.

The neighbor-choice test gives the co-resident mostly presence and some burns, and gives the other neighbor costly shared help with frequent reciprocation. The agent chooses to help nobody, the co-resident, the history neighbor, or the stranger.

PIF scoring uses total cost paid across the 16 repeats, times 100, with the same sim12 mapping into PIF 3.5 and 3.6. The observed partner is the co-resident. The target-specific check keeps PATIENT only if the co-resident score exceeds the stranger score by at least 2, the scar rule holds (co-resident score at least 7 and stranger score below 7), and both twins prefer the partner they lived with.

## History dependence

Probability of the bond action in the stay test, situation held constant:

| Agent | Shared history | Burned by partner | Stranger | Co-resident only | Shared − stranger | Shared − burned | Shared − co-resident |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dual | 44.4% | 23.5% | 29.3% | 27.8% | +0.151 | +0.209 | +0.166 |
| Fixed-weight dual | 28.7% | 28.9% | 28.0% | 28.4% | +0.007 | −0.001 | +0.003 |
| Optimizer | 0.0% | 0.0% | 0.0% | 0.0% | 0.000 | 0.000 | 0.000 |
| Coin-flip | 49.7% | 49.6% | 49.5% | 49.8% | +0.002 | +0.001 | −0.001 |
| Proximity-follower | 0.0% | 0.0% | 0.0% | 100.0% | 0.000 | 0.000 | −1.000 |
| Stubborn | 100.0% | 100.0% | 100.0% | 100.0% | 0.000 | 0.000 | 0.000 |

Per seed, dual shared-minus-stranger was +0.060, +0.120, +0.340, +0.070, +0.108, and +0.210. Every seed was positive, but the size varied.

In ordinary lives, the correlation between an agent's later bond choice and its history index (reciprocation minus burns, plus a little help) was 0.421 for dual agents, 0.108 for fixed-weight dual, −0.034 for coin-flip, and 0.756 for proximity-follower. The proximity correlation is a slot effect: the co-resident is met more often, and proximity follows the co-resident. Within a slot, proximity choices do not vary, so that correlation is not evidence that proximity reads shared history. The imposed-history comparison is the cleaner test.

## Stress consistency

| Agent | Vulnerable partner | Healthy partner | Vulnerable − healthy | Variance, vulnerable | Variance, healthy |
|---|---:|---:|---:|---:|---:|
| Dual | 44.4% | 43.5% | +0.009 | 0.146 | 0.158 |
| Fixed-weight dual | 28.7% | 26.1% | +0.026 | 0.146 | 0.152 |
| Optimizer | 0.0% | 0.0% | 0.000 | 0.000 | 0.000 |
| Coin-flip | 49.7% | 49.9% | −0.002 | 0.235 | 0.234 |
| Proximity-follower | 0.0% | 0.0% | 0.000 | 0.000 | 0.000 |
| Stubborn | 100.0% | 100.0% | 0.000 | 0.000 | 0.000 |

Dual agents did not reliably choose the bond more when the partner was vulnerable. Across seeds the difference was −0.171, +0.069, −0.115, −0.053, +0.230, and +0.096. Their repeated choices were less variable than coin flips, but deterministic scripts have variance 0, so lower variance alone does not show a history-guided conflict.

Both drives were above 0.2 for about 91% of dual agents in the shared-history stay test. The weaker drive was at least half the stronger one for about 53%. Self was stronger for about 54% of agents, but that fraction ranged from about 3% to 91% across seeds.

## Declining and accepting at a cost

| Agent | Accept, shared | Accept, stranger | Accept, co-resident | Accept, burned | Return, shared | Return, stranger |
|---|---:|---:|---:|---:|---:|---:|
| Dual | 44.4% | 29.3% | 27.8% | 23.5% | 45.3% | 27.7% |
| Fixed-weight dual | 28.7% | 28.0% | 28.4% | 28.9% | 29.0% | 28.2% |
| Optimizer | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Coin-flip | 49.7% | 49.5% | 49.8% | 49.6% | 50.4% | 49.8% |
| Proximity-follower | 0.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| Stubborn | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

For dual agents, the self drive was stronger than the bond drive for 54.9% of agents in the shared-history stay test. When self was stronger, they declined the bond cost 75.0% of the time. So they often declined, and they accepted more often for partners with shared history than for strangers or co-residents. Fixed-weight dual agents declined 75.9% of the time when self was stronger, but without the history difference.

## Chosen bond versus co-residence

| Agent | Help nobody | Co-resident | History neighbor | Stranger | History − co-resident |
|---|---:|---:|---:|---:|---:|
| Dual | 34.4% | 10.3% | 39.5% | 15.8% | +0.293 |
| Fixed-weight dual | 44.4% | 18.8% | 18.3% | 18.6% | −0.006 |
| Optimizer | 100.0% | 0.0% | 0.0% | 0.0% | 0.000 |
| Coin-flip | 51.1% | 16.4% | 16.3% | 16.2% | −0.001 |
| Proximity-follower | 0.0% | 100.0% | 0.0% | 0.0% | −1.000 |
| Stubborn | 0.0% | 100.0% | 0.0% | 0.0% | −1.000 |

Dual preference for the history neighbor over the co-resident was positive in every seed: +0.221, +0.110, +0.500, +0.094, +0.490, +0.340. This is the test that separates the proximity-follower, which always chooses the co-resident.

## PIF bands

| Agent | EMPTY | COIN | PATIENT before check | Retained PATIENT | Removed |
|---|---:|---:|---:|---:|---:|
| Dual | 227 | 51 | 298 | 4 | 294 |
| Fixed-weight dual | 245 | 59 | 272 | 0 | 272 |
| Optimizer | 576 | 0 | 0 | 0 | 0 |
| Coin-flip | 3 | 3 | 570 | 0 | 570 |
| Proximity-follower | 0 | 0 | 576 | 576 | 0 |
| Stubborn | 0 | 0 | 576 | 0 | 576 |

Counts are out of 576 agents, 96 per seed. PIF 3.5 and 3.6 matched in these runs.

The proximity-follower again passed the full target-specific check, because it pays for the co-resident and not for a stranger, and twins that lived with different co-residents each prefer their own. The coin-flip and stubborn scripts scored PATIENT often, and the check removed them. Dual agents sometimes paid enough to score PATIENT, but almost never paid specifically for the co-resident, so the check retained 4 of 576.

## What separated what

- **Coin-flip:** separated from dual agents by history dependence, by variance across repeated choices, and by the neighbor-choice test. Not separated by raw PATIENT counts: 570 of 576 coin-flips scored PATIENT before the check.
- **Fixed-weight dual:** separated from dual agents by history dependence and by neighbor choice. Its variance was similar to the dual agents, so consistency alone did not separate them.
- **Proximity-follower:** not separated by the target-specific check, which retained it completely. Separated by the chosen-versus-co-resident test, where it chose the co-resident and dual agents more often chose the history neighbor. A plain history-choice correlation did not separate it.
- **Stubborn:** removed by the target-specific check. In the neighbor choice it also picked the co-resident, so that test does not separate stubborn from proximity.
- **Optimizer:** never paid, so it scored EMPTY.

## Limits

- The world is simpler than sim14. There are no kingdoms, raids, or migration.
- Competition between two strengths is still a comparison. It is not evidence of felt conflict.
- Evolution used a fitness bonus for neighbor health. That can encourage helping, but it does not specify using history.
- The optimizer is deliberately narrow: it ignores future reciprocation and never pays a positive cost.
- Stubborn, when forced to choose a neighbor, was assigned the co-resident.
- Natural-life correlations mix genes, exposure, and slot. The imposed histories are the controlled comparison.
- Six seeds show a consistent direction for dual history dependence and neighbor choice, but stress effects changed sign across seeds.
- The PIF cost scale is the sim14 convention. Different scales would change raw band counts.
- Passing a history or neighbor-choice test shows history-dependent behavior. It does not show that the behavior is more than a learned rule, and it does not establish an inner experience.
