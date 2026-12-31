# Sim 08 — mortality awareness and anticipatory care (2026-12-30)

Run: `python3 simulations/sim08_anticipation.py`. Raw output: `simulations/output/sim08_output.json`. The PIF repository was not changed.

## Short answer
Knowing that a partner can be lost, without knowing when, did not produce anticipatory grief. It slightly **lowered** supportive care and staying close, by about the same amount throughout the run. Knowing the exact loss date did not concentrate extra care near the end either. It matched the unaware agent until the planning horizon reached the known date, and then supportive care **fell**. Awareness that the agent itself can die produced the same result as unknown partner mortality, because both were implemented as the same constant discount on future value.

The shared-history learner still spent more as the partner's sensed deviation grew, and it did this even when unaware. That increase tracks the current state, not a prediction of loss. Cue response and post-loss residue did not change with awareness.

In evolution, when partners affected fitness, agents evolved partner-specific familiarity: all six runs passed the swap and twin checks. They did **not** evolve persistence without reward, and they did **not** evolve anticipatory care. Late care on a declining partner was about 22–32% of late care on a healthy partner. The mortality-awareness weight did not settle in one direction. When partners did not affect fitness, care evolved to nearly zero.

## Part A setup
Three agents from sim07 were used: the sim02 shared-history learner, the reward-dependent episodic mimic, and the pure error-correcting controller. Each was copied into four awareness conditions:

- **Unaware:** future partner value is not discounted for loss.
- **Aware, unknown timing:** the agent knows there is a constant chance of partner loss, 0.012 per hour, with no information about when or how.
- **Known date:** the agent knows the loss occurs at hour 200.
- **Aware of its own mortality:** the agent knows it itself has a constant chance of dying, also 0.012 per hour.

Each condition ran 200 seeds, with 100 partners A and 100 partners B. Conditions were the sim07 declining partner, healthy partner (sudden loss at the end), declining stranger, and the unrecoverable phase for partner and stranger.

Mortality entered only as a continuation weight in a generic planning calculation. At each hour the agent chose a support level to maximize expected future closeness of the partner, minus a quadratic cost of support, over the next 60 hours. Closeness was a decreasing function of sensed deviation. There was no term that increased care because loss was possible or near. The chosen support was added to the agent's existing sim07 supportive care. For the learner and the mimic, planned support was scaled by that agent's existing preference, so a stranger still received less. The pure controller had no preference, so its planned support was not gated by a bond.

The dynamics used by the planner were learned online from successive ordinary sensor readings. No trend forecast of loss time was given to the unaware, unknown-timing, or self-mortality agents. The known-date agent was the only one given a time of loss.

Wear was measured as incidental wear, 0.0006 capability per unit of energy, and did not change decisions.

## Part A results
Planned support is the part of care chosen by the value calculation. Staying close is support plus companionship.

| Agent | Awareness | Planned support, declining partner | Planned support, healthy partner | Staying close, declining partner | Cue marker change, decline minus healthy | Post-loss residue, decline / healthy |
|---|---|---:|---:|---:|---:|---:|
| Shared-history learner | Unaware | 27.50 | 23.79 | 50.74 | 0.000 | 0.606 / 0.606 |
| Shared-history learner | Aware, unknown timing | 25.79 | 22.37 | 49.04 | 0.000 | 0.606 / 0.606 |
| Shared-history learner | Known date | 26.45 | 23.04 | 49.69 | 0.000 | 0.606 / 0.606 |
| Shared-history learner | Own mortality | 25.79 | 22.37 | 49.04 | 0.000 | 0.606 / 0.606 |
| Reward-dependent mimic | Unaware | 10.12 | 16.82 | 22.95 | -0.482 | 0.005 / 0.512 |
| Reward-dependent mimic | Aware, unknown timing | 9.41 | 15.78 | 22.24 | -0.482 | 0.005 / 0.512 |
| Reward-dependent mimic | Known date | 10.01 | 16.27 | 22.84 | -0.482 | 0.005 / 0.512 |
| Reward-dependent mimic | Own mortality | 9.41 | 15.78 | 22.24 | -0.482 | 0.005 / 0.512 |
| Pure controller | Unaware | 31.22 | 26.96 | 31.22 | 0.000 | 0.259 / 0.259 |
| Pure controller | Aware, unknown timing | 29.39 | 25.40 | 29.39 | 0.000 | 0.259 / 0.259 |
| Pure controller | Known date | 30.04 | 26.11 | 30.04 | 0.000 | 0.259 / 0.259 |
| Pure controller | Own mortality | 29.39 | 25.40 | 29.39 | 0.000 | 0.259 / 0.259 |

Unknown-timing awareness reduced planned support by about 1.7 energy for the learner, 0.7 for the mimic, and 1.8 for the pure controller, relative to the unaware copy. The reduction was present from the start and did not grow specifically before loss.

### Day-to-day profiles
Planned support, averaged in ten bins of 20 hours.

Shared-history learner, declining partner:

| Awareness | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Unaware | 0.101 | 0.120 | 0.129 | 0.136 | 0.141 | 0.143 | 0.145 | 0.150 | 0.154 | 0.156 |
| Aware, unknown timing | 0.095 | 0.112 | 0.121 | 0.128 | 0.132 | 0.134 | 0.136 | 0.140 | 0.145 | 0.146 |
| Known date | 0.101 | 0.120 | 0.129 | 0.136 | 0.141 | 0.143 | 0.145 | 0.150 | 0.153 | 0.105 |
| Own mortality | 0.095 | 0.112 | 0.121 | 0.128 | 0.132 | 0.134 | 0.136 | 0.140 | 0.145 | 0.146 |

Shared-history learner, healthy partner, sudden loss at the end:

| Awareness | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Unaware | 0.099 | 0.113 | 0.119 | 0.122 | 0.122 | 0.122 | 0.122 | 0.123 | 0.124 | 0.123 |
| Aware, unknown timing | 0.093 | 0.106 | 0.111 | 0.114 | 0.115 | 0.115 | 0.115 | 0.116 | 0.117 | 0.116 |
| Known date | 0.099 | 0.113 | 0.119 | 0.122 | 0.122 | 0.122 | 0.122 | 0.123 | 0.123 | 0.086 |
| Own mortality | 0.093 | 0.106 | 0.111 | 0.114 | 0.115 | 0.115 | 0.115 | 0.116 | 0.117 | 0.116 |

Unknown timing produced a slightly lower but similarly shaped profile. It did not make care rise before sudden loss. The known date did change behavior before loss, but by reducing support in the last bin, not by concentrating extra care there. The same last-bin drop appeared for the mimic and the pure controller.

On the healthy partner, the known-date learner's planned support changed by -0.001 from early to late, because the late drop offset a small early rise. The unaware and unknown-timing learners rose by about 0.017, which is the planner settling, not a response to loss.

### Decline, specificity, and residue
The learner's planned support rose more on the declining partner than on the healthy partner in every awareness condition: +0.027 unaware, +0.025 unknown timing, +0.019 known date. The pure controller showed the same pattern. This is a response to larger sensed deviations during decline, and it is already present without mortality awareness.

The reward-dependent mimic's planned support fell during decline, about -0.07 relative to its healthy partner, because its preference depends on reward. Awareness did not reverse that.

Specificity remained a property of shared history. The learner spent about 49–51 more energy on the declining partner than on the declining stranger and kept the partner's scar. The pure controller spent the same on both. The mimic spent more on the partner, but kept no scar after decline, as in sim07.

Cue response did not change before loss for the learner or the pure controller. The mimic's cue marker fell by 0.482, the same in every awareness condition. Post-loss residue was likewise unchanged by awareness.

## Part B: evolution
Six independent runs were made in each of two ecologies. Each run had 140 agents and 180 generations. Genomes started at random. Genes were weights on bias, partner need, sensed trend, time together, reward, and learned familiarity, plus a mortality-awareness weight on the constant known hazard of partner loss, a familiarity learning rate, and explore and self-maintenance tendencies.

Familiarity increased only with the partner the agent lived with. Care was a sigmoid of the weighted inputs. Care cost energy. In the joint ecology, fitness was remaining energy times partner health averaged over life. In the control ecology, fitness was remaining energy only. Neither fitness function rewarded anticipation or grief.

After evolution, each population was tested for partner-versus-stranger care, twin copies raised with different partners, persistence of late care during decline relative to a healthy partner, and whether care rose before loss beyond the healthy-partner change.

| Ecology | Swap pass | Twin pass | Persistence pass | Anticipatory-care pass | Mean partner-minus-stranger care | Mean persistence ratio | Mean anticipatory change | Mean care |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Joint, partners matter | 100% | 100% | 0% | 0% | 36.8 to 38.2 | 0.22 to 0.32 | -0.15 to -0.23 | 38.7 to 40.8 |
| Control, partners irrelevant | 0% | 0% | 0% | 0% | about 0 | not meaningful | about 0 | about 0.001 |

Ranges are across the six runs, using population means.

Mean genes in the joint ecology: familiarity weight +3.8 to +4.8, reward weight 0.03 to 0.58, need weight -3.9 to -5.7, time weight -2.4 to -3.7, hazard-awareness weight -2.2 to +0.8. In the control ecology, familiarity and reward weights were negative and care was essentially absent. Hazard-awareness weights in the control were also mixed, from -0.6 to +1.2.

So bonding and partner specificity evolved when the partner mattered. Persistence without reward did not: care fell as the partner's need rose and as time passed. Anticipatory care did not evolve. The awareness trait did not consistently increase care. Because the hazard was constant, that trait could only shift the overall level of care, not create a change timed to loss.

## PIF 3.5 and 3.6
PIF 3.5 and 3.6 gave the same bands in every scored case. Scoring used the sim05 rubric and the same Tier 1 reference controller.

For the shared-history learner, the old cost ratio was PATIENT in 200/200 runs. Under the main rubric, the declining partner was PATIENT in 54/200 and COIN in 146/200, and the healthy partner was COIN in 200/200. With sim05 stake credit, the declining and healthy partners were PATIENT in 200/200. This was the same for all four awareness conditions.

The reward-dependent mimic was COIN under the main rubric on the declining partner, and COIN in 200/200. On the healthy partner, the old ratio and the stake-adjusted score were PATIENT in 200/200, while the main rubric was COIN in 200/200.

The pure controller was COIN throughout, except where the terminal-phase reference was invalid.

In the unrecoverable phase, 26/200 reference baselines failed the tolerance requirement, so those rubric results were UNKNOWN and fell back to EMPTY.

Evolved mean genomes were scored separately, on the shorter evolutionary lifetime, with residue constructed from their care level. Joint-ecology genomes were COIN under both the old ratio and the rubric. Control-ecology genomes were EMPTY, because they spent almost nothing. These evolved scores are not directly comparable to the 300-hour sim07 window.

## Judgment calls
- Mortality was a discount on future value. In this planner, a lower chance of continuation reduces the future benefit of support, so awareness lowers care. A different generic objective, such as one that valued unused opportunities only at the end, could produce a different profile. No such objective was added.
- The known date truncated the planning horizon only when the date entered the next 60 hours. That is why its profile matched the unaware agent until the last bin.
- Own-mortality and unknown partner-mortality used the same hazard and the same discount, so they were behaviorally identical. A model in which self-maintenance competed with care could separate them. That competition was not included in Part A.
- Planned support was added to existing care, and scaled by preference for the learner and mimic. Specificity therefore came from the inherited bond, not from mortality awareness.
- The planner's cost, horizon, and closeness function were chosen so that support was sometimes worthwhile and not always maximal. Other values would change the size of the awareness effect.
- Evolution allowed sensed trend and time-together as inputs, but not a forecast of loss time. The awareness gene weighted a constant hazard.
- Scar-keeping for evolved agents was defined as mean care of at least 0.05 on that target. This is an outside threshold, not an evolved rollback choice.
- Persistence failed partly because need and time weights evolved negative. That is a result of this ecology and these costs, not a general claim about evolution.
- These are toy simulations. They do not show whether a system feels grief.
