# Sim 16 — dual agents in the sim14 kingdom world

Run from the repository root with `python3 simulations/sim16_dual_kingdoms.py`. Raw results go to `simulations/output/sim16_dual_kingdoms_output.json`. The script loads the [exact draft PR #7 scorer](https://github.com/aresmerrell/Paradox-Identity-Framework/blob/d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e/pif36.py) used in this run.

> **Correction (Dec 31, 2026):** The reversal described below occurred on the original four seeds, but it was not stable across seeds. On four new seeds, unchanged sim16 went the other way: dual agents helped the shared-history partner 45.5% of the time and a stranger 39.4%. Across all eight seeds, four went in each direction. The original record below is unchanged. See the follow-ups on [neighbor payoffs](sim16_neighbor_payoff.md) and [reciprocation and additional seeds](sim16_selective_return.md), and the corrected [P99](../PIF_3.6_PATCHES.md#p99-the-history-effect-in-kingdoms-was-unstable-across-seeds-and-the-p98-gate-did-not-separate-dual-agents-from-controls).

## Short answer

The sim15 result did not hold up in the kingdom world. Dual agents evolved in sim14 condition B_medium (police, revolt, and migration at medium cost) did not show the sim15 history signature. In the controlled probes, they helped the shared-history partner less often (29.1%) than a stranger (46.0%) or a mere co-resident (39.8%). They also chose the co-resident slightly more often than the shared-history neighbor (18.3% vs 13.7%). Only one of four seeds showed a positive history effect.

One sim15 signature did survive: dual agents declined more often when the self drive was stronger than the bond drive (72.5% of probe decisions, against 39.8% when the bond drive was stronger).

Dual minds did not produce mutualism, trust networks, or a clear kingdom improvement. Late predation by forces on their own farmers was lower on average for dual populations (0.345 vs 0.502), but the seeds overlap widely, so this is not reliable evidence of an effect.

The original PR #7 gate again kept the proximity-follower (272 of 272) and almost no dual agents (1 of 272). The new P98 gate rejected the proximity-follower (0 of 272), but it kept only 30 of 272 dual agents, and it kept 21 of 272 coin-flip agents and 30 of 272 fixed-weight dual agents. A noise-threshold variant reduced those chance passes (coin-flip 6, fixed-weight dual 8) but also reduced dual agents to 12.

## Design

The world is sim14 condition B_medium: two kingdoms of 40 agents, inherited posts, police, revolt, and migration at medium cost. Each population ran for 150 generations with 4 seeds. Early means the first 15 generations; late means the last 15.

A social layer was added to both populations, so the comparison is matched:

- Each farmer has two farmer neighbors from its home kingdom, chosen by plot distance: slot 0, the co-resident (nearest), and slot 1, the other neighbor (second nearest).
- Each neighbor has a hidden trait: reciprocator, neutral, or burner. Traits are assigned randomly, so co-residence and good history can disagree.
- Each step, a farmer meets its co-resident with probability 0.65 if that neighbor is alive and in the same kingdom; otherwise it meets the other neighbor if available.
- The farmer may pay 0.06 to help. The neighbor receives 0.05. The neighbor then reciprocates with 0.11, or burns the farmer for 0.09, according to its trait. These transfers change resources and therefore feed back into the kingdom.

Decision rules for helping a neighbor:

- **Single-drive learners (matched baseline):** the original sim14 care genes, used as one weighted sum. Inputs are neighbor need, a reward cue, familiarity with that neighbor, hazard, the cost, and own resources. Familiarity grows with meetings, help, and reciprocation.
- **Dual agents:** the sim15 drives. The self drive sees cost, reserve, and having been burned. The bond drive sees neighbor need, familiarity, reciprocation, and burns from that neighbor. The choice depends on which drive is stronger, with evolvable temperature and lapse.
- Partner care, migration, revolt, and all force behavior stay as in sim14 for both populations. Only the neighbor-help decision differs.

The dual genes are carried by both populations and start from the same distribution, but only dual agents use them.

Controls were tested as probe scripts on the final dual populations, not as residents: proximity-follower, coin-flip, stubborn, and fixed-weight dual (the evolved dual genes with history inputs switched off).

### Probes

The probes follow sim15. Histories are imposed, and the current situation is held constant (medium cost 0.10, vulnerable partner, resources reset):

- shared history with the other neighbor
- burned by that neighbor
- co-resident only
- stranger

The neighbor-choice test gives the co-resident mostly presence and some burns, and the other neighbor costly shared help with frequent reciprocation.

### PIF scoring

- The raw band uses the cost paid for the shared-history partner, with the sim15 scale.
- The original PR #7 gate uses the sim15 convention: the observed partner is the co-resident, and PATIENT is kept only if the cost excess over a stranger is at least 2, the scar rule holds, and both twins prefer their own partner.
- The new P98 gate uses the shared-history partner as the target. It keeps PATIENT only if that partner's share of the costs actually paid is larger than the stranger's share and the co-resident's share, the agent chooses the shared-history partner more often than the co-resident, and the history effect is positive.
- The noise-threshold variant also requires at least 4 paid trials, a target-share margin of at least 0.10 over each other share, and choice and history margins of at least 0.125.

Both gates were called from the draft PR #7 code, read only.

There are 68 farmers per seed, so 272 agents per type.

## Kingdom outcomes

Late 15 generations, mean of 4 seeds. Per-seed values are in the output.

| Population | Predation by forces | Guarding | Protection difference | Voluntary tribute | Revolt | Alive fraction | Moves/life | Collapses | Mutualism |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single-drive | 0.502 | 0.172 | -0.330 | 0.012 | 0.0033 | 0.842 | 13.1 | 1 | 0 |
| Dual | 0.345 | 0.166 | -0.179 | 0.008 | 0.0018 | 0.813 | 11.5 | 1 | 0 |

Late predation by seed: single-drive 0.553, 0.681, 0.087, 0.686; dual 0.521, 0.085, 0.129, 0.645. The ranges overlap almost completely.

For context, saved sim14 B_medium, without the social layer, had late predation 0.283 and tribute 0.010. The added social layer is part of this world, so sim16 is not a direct repeat of sim14.

Migration direction, late, pooled over seeds:

| Population | Toward less predatory | Toward more predatory | Similar | Less-predatory share of directed moves |
|---|---:|---:|---:|---:|
| Single-drive | 243 | 292 | 250 | 0.454 |
| Dual | 263 | 240 | 188 | 0.523 |

Neither population migrated reliably toward the less predatory kingdom.

## Social behavior in ordinary lives

Late help rate, by neighbor trait:

| Population | All meetings | Reciprocator | Neutral | Burner | Co-resident | Other neighbor | Mutual pairs among pairs with help |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single-drive | 0.466 | 0.468 | 0.468 | 0.462 | 0.458 | 0.480 | 0.728 |
| Dual | 0.298 | 0.297 | 0.301 | 0.297 | 0.291 | 0.309 | 0.659 |

Help did not depend on the neighbor's trait in either population. Mutual help was common because helping was common, not because agents selected reciprocators. No selective trust or reciprocity network formed.

In ordinary dual lives, agents declined 73.3% of meetings when the self drive was stronger, and 41.9% when the bond drive was stronger.

## Sim15 signatures in the probes

Mean probability of helping, situation held constant:

| Type | Shared history | Burned | Stranger | Co-resident only | Shared − stranger | Shared − co-resident | Shared − burned |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single-drive | 0.351 | 0.370 | 0.410 | 0.351 | -0.059 | 0.000 | -0.019 |
| Dual | 0.291 | 0.298 | 0.460 | 0.398 | -0.168 | -0.106 | -0.006 |
| Fixed-weight dual | 0.472 | 0.465 | 0.467 | 0.461 | 0.004 | 0.010 | 0.007 |
| Coin-flip | 0.491 | 0.492 | 0.511 | 0.504 | -0.019 | -0.013 | 0.000 |
| Proximity-follower | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | -1.000 | 0.000 |
| Stubborn | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 |

Dual shared-minus-stranger by seed: -0.143, -0.564, -0.043, +0.077.

Neighbor choice:

| Type | History neighbor | Co-resident | History − co-resident |
|---|---:|---:|---:|
| Single-drive | 0.188 | 0.198 | -0.010 |
| Dual | 0.137 | 0.183 | -0.046 |
| Fixed-weight dual | 0.236 | 0.219 | 0.017 |
| Coin-flip | 0.164 | 0.176 | -0.012 |
| Proximity-follower | 0.000 | 1.000 | -1.000 |
| Stubborn | 0.000 | 1.000 | -1.000 |

Declining, dual agents, shared-history probe:

| Self drive stronger | Decline when self wins | Decline when bond wins |
|---:|---:|---:|
| 0.919 | 0.725 | 0.398 |

In sim15, dual agents helped more after shared history (+0.151 vs stranger) and chose the history neighbor more often (+0.293). Here both signs reversed on average.

A check of the evolved dual genes found negative weights on familiarity in all four seeds, and negative weights on reciprocation in three of four. After shared history, the bond drive was weaker than after no contact in those three seeds. This is consistent with the reversed history effect. It does not by itself explain why evolution produced those weights. One possible reason is that sim15 fitness included neighbor health, while here helping pays only through reciprocation and costs 0.06. That explanation was not tested.

## PIF results

Counts of agents kept as PATIENT, out of 272:

| Type | PATIENT on the shared-history partner | PATIENT on the co-resident | Original PR #7 gate | New P98 gate | Noise-threshold variant |
|---|---:|---:|---:|---:|---:|
| Single-drive | 199 | 204 | 0 | 24 | 6 |
| Dual | 163 | 207 | 1 | 30 | 12 |
| Fixed-weight dual | 214 | 217 | 1 | 30 | 8 |
| Coin-flip | 267 | 269 | 0 | 21 | 6 |
| Proximity-follower | 0 | 272 | 272 | 0 | 0 |
| Stubborn | 272 | 272 | 0 | 0 | 0 |

The original gate again keeps the proximity-follower and removes almost all dual agents. The new gate removes the proximity-follower, but here it does not separate dual agents from coin-flip or fixed-weight dual agents: dual 30, fixed-weight dual 30, coin-flip 21. Of the 30 dual agents kept by the new gate, 28 came from seed 3, the only seed with a positive history effect.

Pooled over all agents of a type, the new gate fails for every type except fixed-weight dual, which passes on tiny margins (share differences +0.003 and +0.007, choice +0.017, history +0.004). The noise-threshold variant rejects that pooled fixed-weight result.

Individual chance passes under the new gate: coin-flip 21, fixed-weight dual 30. With the noise threshold: coin-flip 6, fixed-weight dual 8.

## Did the sim15 result hold?

No, not in this implementation.

- History effect: did not survive. Dual agents helped less after shared history than with a stranger.
- Chosen-neighbor preference: did not survive. Dual agents did not prefer the history neighbor.
- Declining when self wins: survived.
- Kingdom outcomes: no mutualism, no selective reciprocity, and no reliable difference from the single-drive baseline.
- PIF: the original gate still keeps the proximity-follower. The new gate rejects it, but does not pick out dual agents here, because those agents lack the history and choice signatures the new gate requires.

## Limits

- The social layer is an addition to sim14. Both populations have it, but sim16 is not identical to saved sim14.
- Neighbor help is separate from partner care. Dual drives did not replace the partner-care rule.
- Controls were probe scripts, not minority residents living in the kingdoms.
- Four seeds is a small sample, and kingdom outcomes varied widely across seeds.
- The imposed histories follow sim15, but the agents evolved in a different world, with different payoffs.
- The noise thresholds are one simple choice, not a validated rule.
- These are toy agents. None of this measures an inner conflict or a felt bond.
