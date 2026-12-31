# Sim 18 — brick ablation results

The intact agent shows the sim15 caring signature on average across six seeds. Only removing brick 9 (social self) eliminated one part of that signature. Removing bricks 8, 13, 16 or 18 weakened it. No pair caused a clear loss much larger than the sum of its two single removals.

**Bricks 3 (private inner self), 5 (emotional ownership and valence), and 7 (narrative self) can't be modeled yet. They were left out of the switch set and were not tested.** All 20 bricks would give 20 single removals and 190 pairs. This run tested 17 singles and 136 pairs. The other 3 singles and 54 pairs are untested; that does not mean those bricks have no effect.

## Method

The design is in [sim18_brick_map.md](sim18_brick_map.md). Sim18 extends the sim15 dual agent. It keeps sim15's partner types, costs, fitness rule, population of 96, 120 generations, and 24-step natural lives. It adds noisy sensing, two kinds of help, rare unsolicited gifts, and small costs or losses related to recognition and mortality. Test histories last 16 steps, or 20 for neighbor choice, as in sim15. The main test fixes cost, need, resources and reserve.

Six seeds (0–5) were used. Intact agents evolved first. Bricks were then switched off at the start of a new test life, before its history formed. Each single modeled brick was also removed before a separate re-evolution. Pairs were not re-evolved. Main numbers are expected probabilities averaged over 16 probe repetitions; the JSON also stores sampled choices.

- **History effect:** the average of three differences: helping after shared history minus helping a stranger, a mere co-resident, and a partner that burned the agent. It passes only if every difference is at least 0.05.
- **Chosen-neighbor preference:** probability of choosing the shared-history neighbor minus probability of choosing the co-resident. Pass threshold: 0.10.
- **Declining:** after shared history, the decline probability when self drive beats bond drive, minus the decline probability when bond drive wins. Pass threshold: 0.15. If either group has fewer than 3 agents, the measure is unreadable.
- The design calls a signature lost if the intact agent has it and the ablated agent fails it in at least 5 of 6 seeds. That rule cannot be met here because the intact agent itself passed history and neighbor choice in only 4 of 6 seeds. The discussion below therefore uses average results and individual seed results together.

## Intact baseline

| Agent | Shared | Stranger | Co-resident | Burned | History effect | Neighbor choice | Decline gap |
|---|---|---|---|---|---|---|---|
| Sim18 intact | 50.3% | 17.2% | 17.6% | 15.2% | +0.337 | +0.407 | +0.596 |
| Original sim15 | 44.6% | 28.4% | 28.2% | 22.9% | +0.180 | +0.288 | +0.475 |

The intact sim18 agent chose the shared-history neighbor 46.1% of the time and the co-resident 5.4%. The original sim15 row applies the same probability-based summary to original sim15 agents and their own probes. Published sim15 helping rates were 44.4% shared, 29.3% stranger, 27.8% co-resident and 23.5% burned. The history effect is stronger in sim18 (+0.337) than in original sim15 (+0.180).

| Seed | Shared − stranger | Shared − co-resident | Shared − burned | Neighbor choice | Decline gap |
|---|---|---|---|---|---|
| 0 | +0.106 | +0.095 | -0.074 | +0.076 | +0.698 |
| 1 | +0.099 | +0.107 | +0.142 | +0.083 | +0.723 |
| 2 | +0.122 | +0.134 | +0.011 | +0.240 | +0.363 |
| 3 | +0.563 | +0.516 | +0.843 | +0.825 | NA |
| 4 | +0.472 | +0.483 | +0.480 | +0.601 | +0.709 |
| 5 | +0.629 | +0.633 | +0.706 | +0.617 | +0.488 |

Only 2 of 6 intact sim18 seeds passed all three tests, compared with 3 of 6 original sim15 seeds. The baseline check used the average across seeds.

## Single removals

Changes are paired differences from the intact agent on the same seed. Decline averages use only seeds where that measure is readable, so a decline change can differ from subtracting the two displayed averages.

| Removed brick | History | Change | Neighbor choice | Change | Decline gap | Change | Seeds passing H / C / D |
|---|---|---|---|---|---|---|---|
| Intact | +0.337 | +0.000 | +0.407 | +0.000 | +0.596 | +0.000 | 4 / 4 / 5 |
| 1 Persistent body | +0.355 | +0.018 | +0.414 | +0.007 | +0.588 | -0.009 | 5 / 4 / 5 |
| 2 Minimal self | +0.325 | -0.012 | +0.392 | -0.015 | +0.585 | -0.011 | 4 / 4 / 5 |
| 4 Multi-sensory integration | +0.337 | -0.001 | +0.410 | +0.003 | +0.598 | +0.001 | 4 / 4 / 5 |
| 6 Autobiographical memory | +0.358 | +0.021 | +0.394 | -0.013 | +0.535 | -0.046 | 5 / 4 / 6 |
| 8 Roles | +0.300 | -0.037 | +0.350 | -0.057 | +0.534 | -0.121 | 4 / 4 / 4 |
| 9 Social self | +0.290 | -0.047 | +0.000 | -0.407 | +0.599 | +0.003 | 3 / 0 / 5 |
| 10 Self-image | +0.350 | +0.013 | +0.409 | +0.002 | +0.566 | -0.030 | 5 / 4 / 5 |
| 11 Self-esteem | +0.333 | -0.004 | +0.404 | -0.003 | +0.596 | -0.000 | 4 / 4 / 5 |
| 12 Ideal self | +0.342 | +0.005 | +0.402 | -0.005 | +0.597 | +0.000 | 4 / 4 / 5 |
| 13 Values | +0.274 | -0.063 | +0.318 | -0.089 | +0.578 | -0.018 | 4 / 4 / 5 |
| 14 Temperament | +0.344 | +0.007 | +0.415 | +0.008 | +0.599 | +0.003 | 4 / 4 / 5 |
| 15 Skills | +0.318 | -0.019 | +0.379 | -0.028 | +0.604 | +0.008 | 4 / 4 / 5 |
| 16 Life mission | +0.260 | -0.077 | +0.304 | -0.103 | +0.609 | +0.044 | 3 / 4 / 4 |
| 17 Metacognition | +0.342 | +0.005 | +0.407 | +0.000 | +0.589 | -0.007 | 4 / 4 / 5 |
| 18 Attachments | +0.259 | -0.079 | +0.300 | -0.107 | +0.650 | -0.005 | 4 / 3 / 4 |
| 19 Mortality | +0.340 | +0.003 | +0.412 | +0.005 | +0.602 | +0.006 | 4 / 4 / 5 |
| 20 Self-recognition | +0.320 | -0.017 | +0.388 | -0.019 | +0.575 | -0.021 | 4 / 4 / 5 |
| 3 Private inner self | Not tested | — | — | — | — | — | — |
| 5 Emotional valence | Not tested | — | — | — | — | — | — |
| 7 Narrative self | Not tested | — | — | — | — | — | — |

**Eliminated:** Removing brick 9 reduces neighbor choice from +0.407 to 0.000, and no seed retains the preference. History falls only from +0.337 to +0.290. Each history probe involves at most one partner, so merging all partner histories still leaves a difference between a life with a good history and a life with no history.

**Weakened:** Removing brick 18 (attachments) or 16 (life mission) has the largest effect on history, reducing it to +0.259 or +0.260. Neighbor choice falls to +0.300 or +0.304. Removing brick 13 (values) gives +0.274 history and +0.318 choice. Removing brick 8 (roles) gives +0.300 and +0.350, and produces the largest paired decline change, −0.121, which varies greatly across seeds.

**Declining:** No single or pair removal eliminated the decline gap. All readable measurements among the 924 main evaluations met the 0.15 threshold; 183 were unreadable because one drive group was too small. This is largely built into the agent: helping probability comes directly from bond drive minus self drive, and no switch removes that rule.

**Secondary tests:** Removing brick 6 (autobiographical memory) changes the immediate history effect by +0.021 on average, but differs greatly between seeds. After 12 empty steps, removing brick 6 reduces shared-minus-stranger helping from +0.271 to +0.142. When the agent's own resources and reserve carry into the test, removing brick 1 (persistent body) reduces that difference from +0.386 to +0.345; the main test resets both. Removing brick 20 reduces self-recognition accuracy from 86.3% to 49.3%, and removing brick 2 reduces it to 69.2%.

## Bricks that barely changed the main tests

Each of these removals changed all three main measures by less than 0.03 on average: 1 Persistent body, 2 Minimal self, 4 Multi-sensory integration, 11 Self-esteem, 12 Ideal self, 14 Temperament, 15 Skills, 17 Metacognition, 19 Mortality, 20 Self-recognition. The smallest effects came from bricks 4, 11, 12, 14 and 19. This only means that the programmed version was unnecessary for these tests. Some of these bricks matter in their own secondary tests, especially bricks 2 and 20.

## Pair removals

Interaction = pair − first single − second single + intact. A negative interaction means removing both hurts more than the sum of the separate removals.

| Pair | Measure | First alone | Second alone | Both | Interaction ± SE | Seeds in interaction direction |
|---|---|---|---|---|---|---|
| 6 + 13 | History | +0.021 | -0.063 | -0.072 | -0.030 ± 0.019 | 4/6 |
| 6 + 18 | History | +0.021 | -0.079 | -0.087 | -0.029 ± 0.017 | 4/6 |
| 13 + 18 | History | -0.063 | -0.079 | -0.158 | -0.017 ± 0.012 | 4/6 |
| 6 + 13 | Neighbor choice | -0.013 | -0.089 | -0.133 | -0.031 ± 0.029 | 5/6 |
| 13 + 18 | Neighbor choice | -0.089 | -0.107 | -0.202 | -0.006 ± 0.014 | 3/6 |
| 9 + 18 | Neighbor choice | -0.407 | -0.107 | -0.407 | +0.107 ± 0.043 | 5/6 |
| 9 + 16 | Neighbor choice | -0.407 | -0.103 | -0.407 | +0.102 ± 0.041 | 5/6 |
| 6 + 16 | Decline gap | -0.046 | +0.044 | -0.062 | -0.070 ± 0.042 | 4/4 |
| 9 + 14 | Decline gap | +0.003 | +0.003 | -0.057 | -0.062 ± 0.022 | 5/5 |
| 14 + 16 | Decline gap | +0.003 | +0.044 | -0.013 | -0.060 ± 0.021 | 4/4 |

The largest extra history losses, for 6+13 and 6+18, are only about 0.03 and occur in 4 of 6 seeds. The largest extra loss in neighbor choice is for 6+13, at −0.031. Among decline measures, 9+14 and 14+16 show moderate extra losses, but neither pair comes close to eliminating declining. With 136 pairs and three measures, these comparisons are exploratory.

The larger interactions involving brick 9 go the other way: the combined loss is smaller than the sum. Once brick 9 is removed, the agent already cannot distinguish neighbors, so removing another partner-specific brick cannot remove that preference again.

The weakest pair for history is 13+18: history falls to +0.179 and neighbor choice to +0.205. This is close to the sum of the two single effects. Across all 136 pairs, every average still passes the history and decline tests. Exactly 16 pairs fail neighbor choice on average, and all 16 include brick 9. No pair contained two bricks that were individually unnecessary but jointly necessary for an average signature to survive.

![Single-removal effects and pair interactions](sim18_brick_ablation.png)

## Controls and re-evolution

| Control | History | Neighbor choice | Decline gap | Natural-life fitness |
|---|---|---|---|---|
| Intact | +0.337 | +0.407 | +0.596 | 1.465 |
| All 17 modeled bricks off | +0.048 | +0.001 | +0.502 | 1.431 |
| Crucible only: retain 1, 2, 4 | +0.046 | +0.000 | +0.423 | 1.430 |
| Sky-Scraper only: retain 6 and 8–20 | +0.338 | +0.410 | +0.586 | 1.463 |
| Small added decision noise | +0.335 | +0.406 | +0.592 | 1.465 |

Switching off all modeled bricks does not remove the whole agent. The two sim15 drives and their basic familiarity, reciprocity and burn traces remain. Small added decision noise changed each average measure by less than 0.005. Four fixed controls — coin flip, proximity follower, always helping, and never helping — all failed history and neighbor choice. These were calculated directly from each control's defined behavior.

| Brick absent during evolution | History | Neighbor choice | Decline gap |
|---|---|---|---|
| None | +0.337 | +0.407 | +0.596 |
| 1 Persistent body | +0.403 | +0.538 | +0.617 |
| 2 Minimal self | +0.401 | +0.466 | +0.510 |
| 4 Multi-sensory integration | +0.397 | +0.466 | +0.588 |
| 6 Autobiographical memory | +0.413 | +0.408 | +0.504 |
| 8 Roles | +0.201 | +0.238 | +0.562 |
| 9 Social self | +0.129 | -0.000 | +0.554 |
| 10 Self-image | +0.279 | +0.327 | +0.502 |
| 11 Self-esteem | +0.394 | +0.432 | +0.633 |
| 12 Ideal self | +0.382 | +0.407 | +0.646 |
| 13 Values | +0.290 | +0.351 | +0.537 |
| 14 Temperament | +0.274 | +0.371 | +0.491 |
| 15 Skills | +0.404 | +0.438 | +0.594 |
| 16 Life mission | +0.372 | +0.430 | +0.506 |
| 17 Metacognition | +0.480 | +0.504 | +0.480 |
| 18 Attachments | +0.280 | +0.308 | +0.596 |
| 19 Mortality | +0.331 | +0.363 | +0.511 |
| 20 Self-recognition | +0.166 | +0.233 | +0.610 |

Agents evolved without brick 9 still showed no neighbor preference. Those evolved without brick 8, 13 or 18 had weaker average history effects; those evolved without brick 16 had a stronger one than the intact baseline. Evolving without brick 20 left a notably weaker signature (+0.166 history, +0.233 choice), even though removing it after evolution had little effect. Removing a brick changes the evolutionary path, and six seeds vary considerably, so these differences do not establish compensation.

## Correction after the first run

In the first run, brick 16 broke ties by choosing the first partner slot. When brick 9 merged all partners, this arbitrarily favored the co-resident and reversed neighbor choice to −0.098. Tied mission values are now split equally when brick 9 is off, and the whole experiment was rerun. The intact agent and every configuration retaining brick 9 gave unchanged results.

## Limits

- This tests programmed toy mechanisms. It cannot measure private experience, feelings, or how much of a person's identity remains.
- Only bricks 9, 14 and 15 were rated as clean functional mappings. The other 14 modeled bricks are rough proxies.
- Implementation differs from parts of the design. Autobiographical memory is a decaying score, not an ordered record. Life mission favors one partner rather than saving food for a lasting goal. Only some proposed dependencies were implemented: brick 9 merges histories used by other bricks, brick 2 weakens recognition and skill learning, brick 6 affects the memory used by brick 16, and brick 1 affects the risk estimate used by brick 19.
- Added brick weights start positive on average, and several bricks were deliberately built to respond to shared history. The stronger history effect and the importance of those bricks partly follow from that construction.
- Basic sim15 history traces remain when all 17 modeled bricks are off.
- Only six evolutionary seeds were used, and the intact agent did not pass every test on every seed. The same seeds were used for verification and the main experiment; none were replaced.
- Each condition starts from the same random seed, but switches can consume different amounts of randomness or change later actions. Small differences therefore include random variation.
- The decline comparison depends on which agents and seeds have both drive groups.
- Sims 16 and 17 found that the caring signature did not reliably survive in kingdom worlds. Sim18 ran only in the extended sim15 world. Kingdom tests and the original and P98 scoring gates were not run.

## Files

- sim18_brick_ablation.py — run: python3 simulations/sim18_brick_ablation.py (from the repository root)
- sim18_brick_ablation_output.json
- sim18_brick_ablation.png
- sim18_brick_map.md
