# Sim 16 follow-up — larger returns from reciprocation, and additional seeds

Follow-up to [sim16](sim16_dual_kingdoms.md) and the [neighbor-payoff experiment](sim16_neighbor_payoff.md), December 31, 2026 (P99). Based on main commit `6c3df8c`. Baseline seeds 0–3 are reused from the neighbor-payoff experiment, so run that one first.

```bash
python3 simulations/sim16_neighbor_payoff.py
python3 simulations/sim16_neighbor_payoff_analyze.py
python3 simulations/sim16_selective_return.py
python3 simulations/sim16_selective_return.py --replicate
python3 simulations/sim16_selective_return_analyze.py
```

The scripts can be started from any directory, because their paths are relative to the script files. Raw results and analysis summaries go to `simulations/output/sim16_neighbor_payoff/` and `simulations/output/sim16_selective_return/`, which are gitignored. The analysis scripts need only the Python standard library. Each run takes about 50 seconds per condition and seed; each of the two experiments has 16 runs.

Both follow-ups use the [draft PR #7 scorer](https://github.com/aresmerrell/Paradox-Identity-Framework/blob/d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e/pif36.py), pinned to commit `d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e`. They reuse sim16's loader, which reads that commit from local Git history or downloads it from GitHub and checks its SHA-256. No separate copy of the scorer is stored here. If `PIF_PR7_SCORER` is set, that file must be identical to the pinned version.

## Design
Sim16 B_medium, dual agents, 150 generations. Decision rules, probes and scorer unchanged.
- Baseline: original sim16.
- Reciprocation bonus: each actual reciprocation gives the helper an additional 0.30 resources.
- Selective loss: same bonus, plus an additional loss of 0.15, limited to available resources, when the helper is burned after helping. Only seeds 0-3.
Seeds 0-3 are the original seeds. Seeds 4-7 are new.

## Results
Shared-history help minus stranger help, percentage points, 8 seeds (544 agents per type).
- Baseline, original seeds 0-3: -16.8.
- Baseline, new seeds 4-7: +6.1 (shared 45.5%, stranger 39.4%). Three of four new seeds were positive.
- Baseline, all 8 seeds: -5.4. Four of eight seeds positive and four negative.
- Reciprocation bonus, seeds 0-3: +26.7.
- Reciprocation bonus, new seeds 4-7: +13.2. Three of four positive.
- Reciprocation bonus, all 8 seeds: +20.0 (shared 77.2%, stranger 57.2%). Seven of eight positive.
- Bonus was higher than its matched baseline in 6 of 8 seeds.
- Selective loss, seeds 0-3: -0.8.

Per-seed differences in percentage points:

| Seed | Unchanged sim16: shared minus stranger | Reciprocation bonus: shared minus stranger |
|---:|---:|---:|
| 0 | -14.3 | +16.9 |
| 1 | -56.4 | +38.6 |
| 2 | -4.3 | +21.2 |
| 3 | +7.7 | +30.2 |
| 4 | -8.7 | +10.8 |
| 5 | +7.4 | +3.7 |
| 6 | +17.2 | +59.7 |
| 7 | +8.5 | -21.3 |

Draft PR #7 P98 gate / P98 plus noise threshold, all 8 seeds, out of 544:
| Condition | Dual | Fixed-weight dual | Coin flip | Proximity follower |
|---|---:|---:|---:|---:|
| Baseline | 106 / 47 | 67 / 20 | 52 / 12 | 0 / 0 |
| Reciprocation bonus | 248 / 138 | 53 / 7 | 52 / 12 | 0 / 0 |

In the reciprocation bonus condition across 8 seeds, dual agents helped burned partners 71.8% of the time and shared-history partners 77.2%. Of the 248 dual agents kept by P98 there, 141 helped the shared-history partner at least 12.5 percentage points more often than the burned partner, and the other 107 did not. Across all 248, the averages were 82.2% for the shared-history partner and 62.1% for the burned partner. In seeds 0-3, the 139 kept agents helped shared-history partners 85.6% and burned partners 81.0%.
Late ordinary-life help with the bonus: reciprocators 74.2%, neutral 72.3%, burners 71.5%.

## Interpretation
The reversed history effect reported by sim16 is not stable across seeds. A large return tied to reciprocation increased helping and, on average, increased preference for shared-history partners. The gate still passed many agents that treated burned and reciprocally helpful partners similarly. Keep PR #7 on hold and use more than four seeds before interpreting these effects.

## Limits
Toy model. The bonus is large and comes from outside the simulated resource system. The extra bonus itself is not a separate input to the agents; they observe the existing reciprocation event. Eight seeds is still a modest sample.

The original script for the analysis of the additional seeds was not saved. [`sim16_selective_return_analyze.py`](sim16_selective_return_analyze.py) reconstructs that analysis from the saved probe results and writes `replication_summary.json`.
