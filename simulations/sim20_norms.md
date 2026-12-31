# Sim 20 — emergent norms

Run from the repository root with `python3 simulations/sim20_norms.py`. The original output JSON stores the SHA-256 of the script that produced it. The repository copy changes only file paths and a comment, so its hash differs. Original SHA-256: `ba44e5451f40bef946945f10a5daa6a3d026f84761dfe475076c27f7defc5777`. Original chart: [sim20_norms.png](sim20_norms.png).

## Short answer

Shared marks emerged in all six seeds of the full condition. The most common convention was a mark used mainly for theft and harm, which triggered punishment, alongside marks used for sharing, helping, or doing nothing, which usually did not. The particular mark used differed between seeds. No separate obligation to share or help emerged, and no separate rule for kin versus strangers emerged.

Teaching was needed for marks to become shared. Punishment was needed for those marks to change behavior: without punishment, shared marks also formed and were even more informative, but behavior stayed close to the no-marks baseline.

The marks applied to strangers and recent immigrants because the model lets agents mark action types without distinguishing the relationship. Protection of immigrants improved over time along with protection of everyone else.

The content of these rules is only partly emergent. No mark started with a meaning, but agents were built to become more punitive toward a mark when an action reduced their own or their kin's resources or health. The division between harmful and beneficial acts therefore has a substantial built-in component.

## Design

This is a standalone simulation that borrows the idea of meaningless signals from sim13 and local households from sim15/16. It does not import those simulations.

- **Population.** 96 agents in 12 households, each starting with four kin pairs. Agents die at age 900 or when health reaches zero. Adults are age 80 and older. Each run lasts 3,600 steps. A dead agent is replaced in its household by a child of another household member, who inherits genes with small mutations. Populations therefore stay constant, so survival is measured by premature deaths rather than population size.
- **Strangers.** Every 180 steps, two adults are replaced by immigrants with new lineages and random cultural tables. They count as recent immigrants for 220 steps.
- **Interactions.** Each step every agent meets one partner and chooses nothing, share, help, steal, or harm. Sharing costs 0.07 energy and gives 0.11. Helping costs 0.045 energy and restores 0.10 health. Stealing takes up to 0.12 and gives the thief up to 0.09. Harming costs 0.015 and removes 0.10 health. Energy below 0.08 damages health.
- **Marks.** Four marks, initially random. After an action, the recipient and up to three other observers each attach a mark to that type of action. The most common mark becomes the public label; ties are random. Punished actors can also receive a mark on themselves, which can affect how others treat them later.
- **Learning.** If an action reduced the energy or health of the observer or its kin, the observer becomes more likely to punish that mark. If it benefited the observer or its kin, the observer becomes less likely to punish it. After a loss, the observer also shifts toward labeling that action with the mark it is most ready to punish. In teaching conditions, observers move toward the public mark for the observed action. Actors remember how often each of their actions was punished and reduce actions that brought punishment.
- **Teaching.** Children copy mark usage and reactions from a parent and a household neighbor, averaging the two and adding copying noise. In conditions without teaching, children start with fresh random tables.
- **Enforcement.** An observer can pay 0.012 energy to remove 0.035 energy and 0.012 health from the actor. At most one observer punishes a given action. Whether it punishes depends on its gene for punitive willingness and its learned reaction to the mark. Punishment gives the punisher no direct reward.

Controls:
- **no_teaching:** individual marks and costly punishment remain. Children do not copy cultural tables, and each observer uses its own mark.
- **no_punishment:** marks and teaching remain, but nobody can punish.
- **cheap_signals:** free marks without teaching or punishment.
- **no_marks:** no marks and no punishment.

Six seeds per condition: 11, 22, 33, 44, 55, 66. Early is steps 0–799, middle 1400–2399, late 2600–3599. Agreement is the average, over actions, of the fraction of agents preferring the most common mark. Its starting value is about 30%, since even random preferences produce some agreement.

An earlier version broke ties toward mark 0, which biased which symbols were used. The current run breaks ties randomly. Results differed noticeably between the two versions, so only the rerun is reported here.

## Late results

| Condition | Mutual information (bits) | Mark agreement | Steal | Harm | Share | Help | Shuffled mutual information |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full | 1.020 | 94.0% | 14.6% | 13.0% | 22.2% | 25.1% | 0.0001 |
| No teaching | 0.002 | 30.8% | 26.8% | 17.3% | 13.8% | 18.6% | 0.0001 |
| No punishment | 1.289 | 96.9% | 15.7% | 20.3% | 18.5% | 22.0% | 0.0001 |
| Cheap signals | 0.004 | 30.5% | 16.0% | 21.6% | 19.2% | 21.4% | 0.0001 |
| No marks | 0.000 | — | 16.4% | 20.8% | 20.1% | 21.8% | 0.0000 |

The shuffled baseline pairs the same actions and marks at random. Full-condition mutual information was well above it. Agreement alone is not enough to show a norm: everyone can use the same mark for every action.

## Change over time

| Condition | MI early | MI middle | MI late | Steal early | Steal middle | Steal late |
|---|---:|---:|---:|---:|---:|---:|
| Full | 0.085 | 0.828 | 1.020 | 24.2% | 18.4% | 14.6% |
| No teaching | 0.002 | 0.002 | 0.002 | 23.4% | 26.5% | 26.8% |
| No punishment | 0.101 | 1.208 | 1.289 | 16.2% | 16.0% | 15.7% |
| Cheap signals | 0.004 | 0.004 | 0.004 | 16.5% | 16.0% | 16.0% |
| No marks | 0.000 | 0.000 | 0.000 | 16.7% | 16.9% | 16.4% |

## Rules in each full run

The arrows show the most common late mark for each action. Drift is the average total-variation difference between middle and late mark distributions for each action; 0 means identical, 1 means completely different.

| Seed | Late most common marks | MI | Agreement | Steal | Drift, middle to late |
|---|---|---:|---:|---:|---:|
| 11 | nothing → 3; share → 2; help → 0; steal → 3; harm → 3 | 1.28 | 97.7% | 18.8% | 0.141 |
| 22 | nothing → 2; share → 2; help → 2; steal → 3; harm → 3 | 0.85 | 100.0% | 14.1% | 0.057 |
| 33 | nothing → 1; share → 1; help → 1; steal → 2; harm → 2 | 0.54 | 92.5% | 13.1% | 0.101 |
| 44 | nothing → 3; share → 2; help → 2; steal → 1; harm → 1 | 1.22 | 94.8% | 15.5% | 0.154 |
| 55 | nothing → 0; share → 0; help → 0; steal → 1; harm → 1 | 0.77 | 78.8% | 12.3% | 0.141 |
| 66 | nothing → 0; share → 2; help → 2; steal → 3; harm → 3 | 1.46 | 100.0% | 14.1% | 0.056 |

In every full seed, theft and harm ended with the same most common mark, and that mark was different from the marks for sharing and helping. The clearest rules were therefore:
1. **Theft and injury are punishable.** Late theft and late harm were each punished 79.2% of the time.
2. **Sharing and helping are allowed.** Late sharing was punished 5.2% of the time and helping 2.1%.

There were exceptions. In seed 11, the mark used for theft and harm was also used for doing nothing. In seed 44, doing nothing had its own mark that was punished frequently, so doing nothing was punished often even though theft and harm had moved to another mark. Doing nothing was punished 29.0% of the time on average late in the full condition.

No distinct rule rewarded sharing or required helping. No rule distinguished kin from non-kin.

## Persistence

In the full condition, no seed lost its marks entirely after they became informative. Mutual information rose from 0.085 early to 0.828 in the middle and 1.020 late. It continued rising or stayed roughly stable in the second half of most runs. The most common mark for theft and harm changed between the middle and late windows in seed 44 only. Other seeds drifted by changing which mark some sharing or helping actions used, or by sharpening existing mappings.

Full runs had 722 deaths and replacements on average in a population of 96, about 7.5 turnovers. The conventions survived that turnover. There was no test in which all existing adults were removed at once.

## Strangers

Full condition. The last column is the chance that a theft or harm against that kind of partner was punished.

| Window | Recipient | Steal | Harm | Share or help | Theft or harm punished |
|---|---|---:|---:|---:|---:|
| early | Kin | 23.6% | 16.5% | 35.1% | 60.6% |
| early | Non-kin household member | 23.2% | 17.4% | 35.5% | 56.0% |
| early | Other outsider | 24.5% | 17.3% | 34.0% | 60.5% |
| early | Recent immigrant | 24.9% | 16.8% | 33.2% | 61.1% |
| middle | Kin | 18.6% | 14.0% | 42.0% | 74.8% |
| middle | Non-kin household member | 16.7% | 14.0% | 43.2% | 74.0% |
| middle | Other outsider | 18.5% | 14.6% | 40.6% | 77.2% |
| middle | Recent immigrant | 18.4% | 14.3% | 41.5% | 77.4% |
| late | Kin | 14.6% | 12.3% | 48.7% | 77.2% |
| late | Non-kin household member | 13.8% | 14.5% | 45.7% | 77.2% |
| late | Other outsider | 14.5% | 13.0% | 47.6% | 80.3% |
| late | Recent immigrant | 15.2% | 13.1% | 46.4% | 80.5% |

Recent immigrants received better treatment over time: theft from them fell from 24.9% to 15.2%, and sharing plus helping rose from 33.2% to 46.4%. Kin received similarly improved treatment. This is not a process in which a kin-only rule gradually extended to strangers, because marks never depended on the recipient's relationship. Also, late theft from immigrants was lower than in the early full window, but was about the same as late theft from immigrants in the no-marks baseline (15.6%). Late harm to immigrants was 13.1%, compared with 20.7% without marks.

Immigrants replaced existing agents and brought unrelated marks, and they did not directly receive lessons after arrival; they could only learn through their own observations.

## Welfare

Premature deaths are deaths from health loss, counted as premature even if the agent also reached the age limit in that step. Population slots are always refilled.

| Condition | Premature, early | Premature, middle | Premature, late | Premature, whole run | All deaths | Late health | Late energy |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full | 289.8 | 61.7 | 16.2 | 508.5 | 722.2 | 0.89 | 1.10 |
| No teaching | 306.8 | 452.2 | 493.2 | 1637.7 | 1693.7 | 0.61 | 0.27 |
| No punishment | 31.5 | 92.0 | 85.2 | 265.5 | 535.5 | 0.80 | 1.28 |
| Cheap signals | 29.8 | 96.3 | 136.3 | 314.0 | 572.3 | 0.76 | 1.27 |
| No marks | 36.0 | 52.2 | 74.3 | 217.2 | 487.5 | 0.79 | 1.28 |

The full condition lost many agents early, while marks and punishment were poorly coordinated. Late in the run it had the fewest premature deaths and the highest health. It had lower late theft than the no-marks baseline in 5 of 6 seeds and lower late harm in 6 of 6. Across the whole run, however, it had more premature deaths than every control except no teaching.

## Enforcement targeting

| Condition | Window | All actions punished | Steal punished | Harm punished | Share punished | Help punished | Nothing punished | Share of punishments after theft or harm | Theft or harm among all actions |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Full | early | 51.1% | 58.4% | 61.5% | 47.2% | 42.5% | 46.0% | 48.2% | 41.2% |
| Full | late | 28.7% | 79.2% | 79.2% | 5.2% | 2.1% | 29.0% | 79.0% | 27.7% |
| No teaching | early | 50.5% | 56.5% | 58.3% | 47.5% | 44.6% | 45.9% | 46.8% | 41.3% |
| No teaching | late | 49.8% | 58.9% | 59.7% | 45.0% | 40.9% | 42.8% | 52.2% | 44.1% |

Punishment became increasingly targeted at theft and harm in the full condition. It did not become completely selective: 21.0% of late punishments still followed sharing, helping, or doing nothing. Without teaching, punishment remained much less selective.

Punishers never gained resources from punishing, so this model cannot produce predatory punishment for material gain. Mistaken or unintended punishment is still possible, and the 21% above includes it. The comparison therefore cannot rule out predatory norms in a model where punishment can benefit the punisher.

## Limits

- The learning rule is supplied by the designer. Agents learn to punish marks associated with losses to themselves or kin and to spare marks associated with benefits. This makes a prohibition on theft and harm much more likely. The arbitrary symbols and their meanings are not supplied.
- Action marks depend only on the type of action. They could not express rules such as "do not steal from immigrants" or "share with kin." Marks attached to agents affected others' choices through a random inherited association that was copied culturally but not individually learned.
- Obligation enforcement is indirect. If an agent fails to share, that is recorded as doing nothing or as another action; there is no direct punishment for omitting a required act.
- Punishment has no material benefit for the punisher, and there is a baseline chance of punishment even for marks with neutral reactions.
- The population is fixed by automatically replacing dead agents. Parent choice for replacement is random among available household adults, so genetic selection is weak. There is no explicit delayed reward, and lineages do not receive a separate survival bonus.
- Control conditions differ in more than one respect in some cases. Cheap signals removed both teaching and punishment. No marks also removed punishment, because punishment depended on marks.
- In individual-mark controls, the recorded mark is the recipient's own mark. Low population-level mutual information there means individuals did not use a common code; it does not prove that every individual mark was meaningless to its owner.
- Costs and demographics were adjusted during pilot runs after early versions caused very short lives or collapsed most agents into one lineage. Results were sensitive to those choices and to tie-breaking.
- Six seeds show consistency across this setting, but only one main parameter setting was run in full.
- Optional PIF bands and sim15 history signatures were not computed.

## Files

- `sim20_norms.py`
- `sim20_norms.md`
- `sim20_norms_output.json`
- `sim20_norms.png`
