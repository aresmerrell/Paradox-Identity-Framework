# Sim 16 follow-up — does beneficial neighbor help restore a positive history effect?

Follow-up to [sim16](sim16_dual_kingdoms.md), December 31, 2026 (P99). Based on main commit `6c3df8c`. The complete set of commands for both follow-ups is below; this experiment needs only the first two.

```bash
python3 simulations/sim16_neighbor_payoff.py
python3 simulations/sim16_neighbor_payoff_analyze.py
python3 simulations/sim16_selective_return.py
python3 simulations/sim16_selective_return.py --replicate
python3 simulations/sim16_selective_return_analyze.py
```

The scripts can be started from any directory, because their paths are relative to the script files. Raw results and analysis summaries go to `simulations/output/sim16_neighbor_payoff/` and `simulations/output/sim16_selective_return/`, which are gitignored. The analysis scripts need only the Python standard library. Each run takes about 50 seconds per condition and seed; each of the two experiments has 16 runs.

Both follow-ups use the [draft PR #7 scorer](https://github.com/aresmerrell/Paradox-Identity-Framework/blob/d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e/pif36.py), pinned to commit `d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e`. They reuse sim16's loader, which reads that commit from local Git history or downloads it from GitHub and checks its SHA-256. No separate copy of the scorer is stored here. If `PIF_PR7_SCORER` is set, that file must be identical to the pinned version.

## Conclusion
Making help beneficial removed the average negative history effect, but did not reliably produce a positive preference for neighbors with shared history. Only two of four seeds were positive in each of the two beneficial conditions. Removing burns from neighbors left a negative history effect in all four seeds. The previous explanation, that hostile neighbors caused agents to distrust familiar partners, is not established by these results.

## Design
Dual-agent populations in the sim16 B_medium kingdom world, 150 generations, four matched seeds per condition. Each changed condition differs from the original in one respect. Controlled probes and the draft PR #7 scorer (d7dbbb2) are unchanged and identical across conditions.
- Original sim16: reproduced the published baseline results.
- Direct return: every act of helping returns an additional 0.12 resources to the helper. Helping costs 0.06. The return does not depend on who was helped.
- Neighbor-health fitness: adds the sim15 fitness bonus for living farmers, 0.35 times the mean tracked health of their two neighbors. This tracked health starts at 1, rises by 0.12 when the farmer helps that neighbor, and falls by 0.012 when the farmer meets and does not help, clamped to [0, 1].
- No neighbor burns: neighbors never burn farmers during their ordinary lives.

## Dual-agent probes
Differences are in percentage points.

| Condition | Shared history | Stranger | Shared minus stranger | Per-seed differences | Choice: history minus co-resident | Late help in ordinary life |
|---|---:|---:|---:|---|---:|---:|
| Original sim16 | 29.1% | 46.0% | -16.8 | -14.3, -56.4, -4.3, +7.7 | -4.6 | 29.7% |
| Direct return | 71.2% | 68.3% | +2.8 | -1.7, +19.5, -17.1, +10.7 | -2.2 | 74.5% |
| Neighbor-health fitness | 45.7% | 39.2% | +6.5 | +6.9, -3.9, -3.5, +26.6 | +6.4 | 42.9% |
| No neighbor burns | 35.9% | 45.5% | -9.6 | -14.6, -5.0, -8.4, -10.3 | -8.8 | 40.1% |

## Draft PR #7 gates
Number kept out of 272 agents per type. Each cell is the P98 gate / the P98 gate plus the existing noise threshold (at least 4 paid trials, share margin 0.10, choice and history margin 0.125).

| Condition | Dual | Fixed-weight dual | Coin flip | Proximity follower |
|---|---:|---:|---:|---:|
| Original sim16 | 30 / 12 | 30 / 8 | 21 / 6 | 0 / 0 |
| Direct return | 53 / 12 | 31 / 3 | 21 / 6 | 0 / 0 |
| Neighbor-health fitness | 79 / 30 | 27 / 9 | 21 / 6 | 0 / 0 |
| No neighbor burns | 9 / 2 | 33 / 9 | 21 / 6 | 0 / 0 |

A sweep of stricter and looser thresholds is printed by [`sim16_neighbor_payoff_analyze.py`](sim16_neighbor_payoff_analyze.py). Stricter thresholds reduce chance passes but also remove dual agents. None of the tested thresholds separates dual agents from controls across all four environments. Keep draft PR #7 on hold; changing the noise threshold alone does not resolve the underlying problem.

## Limits
- Four seeds per condition, with large variation between seeds.
- The direct return is an unconditional benefit, so it gives no reason to prefer one neighbor over another. A benefit that depends on a particular neighbor was tested in the [next follow-up](sim16_selective_return.md).

These four seeds are the original sim16 seeds 0–3. The [reciprocation follow-up](sim16_selective_return.md) repeated unchanged sim16 on seeds 4–7 and found that the original reversal was not stable across seeds.
- Agents' decision rules remain those of sim16. No decision rule was changed to produce a preferred behavior.
- These are toy simulations.
