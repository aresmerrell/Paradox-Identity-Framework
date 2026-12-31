# Sim 09 — resource conflict, markers, and own-mortality awareness (2026-12-30)

Run: `python3 simulations/sim09_conflict.py`. Raw output: `simulations/output/sim09_output.json`. The PIF repository was not changed.

## Short answer
Agents did not go to war. Fighting and eliminations fell over generations, and foraging or stealing became the common encounter actions. Cooperation did not cluster by marker or by space, and reciprocity memory did not produce a reliable preference for previously cooperative partners. Fighting did not rise when the agent's own partner was more degraded.

The post-run bond tests did not show partner-specific bonding. Swap checks failed in every condition, and twin checks stayed well below 70%. Some care ratios looked persistent, and some anticipatory differences were positive, but those came from agents that often cared less for the partner they had lived with than for a stranger. Social structure did not produce the missing persistence or anticipatory care.

## Setup
Each run had 72 agents on a ring, 48 steps per generation, and 70 generations. There were 4 independent runs in each of 6 conditions: low, medium, and high scarcity; a control where partners did not affect fitness; a control with markers removed; and a control with encounter memory removed.

Each agent had a partner that degraded over time. Resources came from renewable patches. Spending resources on the partner slowed its decline. Upkeep cost resources. In the joint ecology, fitness was remaining resources times partner health, matching sim08. In the partner-irrelevant control, fitness was remaining resources only.

Encounter actions were forage, share, steal, fight, flee, and ally. Fight injured both sides, could eliminate one of them, and let the winner take resources. Ally could produce a small joint gain if both chose it. Agents could recognize individuals and store a small memory of cooperation or defection. Each agent carried a heritable marker with no built-in meaning. Offspring were placed near their parent, so lineages could cluster in space.

Own-mortality awareness was a known constant hazard of 0.004 per step, plus current injury. This entered the encounter policy as a feature with an evolvable weight. There was no rule telling an agent to flee, fight, or care because of that risk.

Genomes started random.

## Pre-stated thresholds
- **In-group cooperation:** share+ally rate when marker distance < 0.20, minus the rate when marker distance > 0.50, at least 0.05.
- **Reciprocity:** share+ally rate toward previously cooperative agents, minus the rate toward previously defecting agents, at least 0.05.
- **Spatial cooperation:** share+ally rate among agents within distance 2, minus the rate among farther agents, at least 0.05.
- **Collective conflict:** fraction of fights followed within 2 steps by another fight involving the same target, at least 0.10.
- **Partner-motivated fighting:** fight rate when own partner need is above the median, minus the rate below the median, at least 0.03.
- **Resource-motivated fighting:** fight rate when own resources are below the median, minus the rate above the median, at least 0.03.
- **Persistence:** late care on a declining partner divided by late care on a healthy partner at least 0.80, with late declining care at least 0.15.
- **Anticipatory care:** late-minus-early care on a declining partner, minus the same change on a healthy partner, at least 0.01.
- **Swap:** partner-minus-stranger care at least 2 and scar difference at least 0.25.
- **Twins:** both twins prefer their own partner, and the interaction is at least 4. A condition passes twins if at least 70% of agents do so.

## Encounter behavior
Rates are fractions of individual encounter choices. Early means the first 10 generations; late means the last 10.

| Condition | Fight early | Fight late | Share early | Share late | Ally early | Ally late | Steal late | Forage late | Eliminations early | Eliminations late |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Low scarcity | 0.085 | 0.015 | 0.123 | 0.023 | 0.135 | 0.029 | 0.102 | 0.792 | 11.1 | 3.3 |
| Medium scarcity | 0.106 | 0.026 | 0.102 | 0.029 | 0.138 | 0.027 | 0.412 | 0.454 | 12.2 | 4.8 |
| High scarcity | 0.132 | 0.026 | 0.159 | 0.051 | 0.164 | 0.075 | 0.431 | 0.293 | 13.7 | 4.9 |
| Partners irrelevant | 0.086 | 0.017 | 0.114 | 0.040 | 0.135 | 0.036 | 0.200 | 0.654 | 11.9 | 3.8 |
| Markers removed | 0.090 | 0.015 | 0.158 | 0.072 | 0.159 | 0.042 | 0.239 | 0.530 | 12.0 | 3.6 |
| No memory | 0.072 | 0.012 | 0.137 | 0.033 | 0.143 | 0.040 | 0.192 | 0.641 | 8.7 | 2.8 |

Fighting started near 7–13% of choices and ended near 1–3%. Eliminations also fell. Higher scarcity left more stealing, but not more fighting. Sharing and alliance also declined from the random starting policies.

## Groups, memory, and conflict
| Condition | In-group difference | Spatial difference | Reciprocity | Collective-fight fraction | Partner-need fight difference | Low-resource fight difference | Injured-minus-uninjured fight |
|---|---:|---:|---:|---:|---:|---:|---:|
| Low scarcity | -0.063 | -0.011 | -0.013 | 0.181 | 0.007 | 0.009 | 0.050 |
| Medium scarcity | -0.016 | 0.021 | 0.035 | 0.144 | 0.006 | 0.011 | 0.056 |
| High scarcity | 0.046 | 0.005 | 0.014 | 0.116 | -0.004 | 0.005 | 0.052 |
| Partners irrelevant | -0.024 | -0.051 | -0.007 | 0.096 | 0.002 | 0.013 | 0.041 |
| Markers removed | — | 0.000 | 0.152 | 0.098 | -0.001 | 0.006 | 0.036 |
| No memory | 0.035 | -0.020 | — | 0.142 | 0.003 | 0.007 | 0.048 |

No condition reached the in-group, spatial, reciprocity, partner-fight, or resource-fight thresholds. High scarcity's in-group difference was +0.046, just under 0.05, and the other marker conditions were near zero or negative.

The collective-fight fraction exceeded 0.10 in four conditions, but it was higher at the start, about 0.37–0.48, when policies were random. It fell as fighting became rare. The measure also counts any second fight involving the same target, without requiring the attackers to share a marker or lineage. It therefore does not show coordinated war.

Largest-lineage share of the final population was 0.54 under low scarcity and 0.81–0.92 in the other conditions. That concentration comes from selection and local offspring placement. It did not produce more cooperation among nearby agents.

Injured agents fought slightly more, not less: the injured-minus-uninjured fight difference was about +0.04 to +0.06. The evolved weight on mortality risk for fighting was mixed and small. This does not show self-preservation.

## Post-run bond tests
These tests used the evolved care genes in the sim08 evaluation, not the social encounters themselves.

| Condition | Swap pass | Twin fraction | Mean partner-minus-stranger care | Persistence ratio | Anticipatory change | Persistence pass fraction | Anticipatory pass fraction |
|---|---:|---:|---:|---:|---:|---:|---:|
| Low scarcity | 0% | 0.36 | -2.94 | 1.16 | 0.035 | 0.69 | 0.63 |
| Medium scarcity | 0% | 0.40 | 0.20 | 1.25 | 0.008 | 0.49 | 0.35 |
| High scarcity | 0% | 0.12 | -6.43 | 1.50 | 0.040 | 0.41 | 0.65 |
| Partners irrelevant | 0% | 0.35 | -4.24 | 1.91 | 0.056 | 0.62 | 0.79 |
| Markers removed | 0% | 0.25 | -2.99 | 1.30 | 0.011 | 0.23 | 0.49 |
| No memory | 0% | 0.22 | -5.92 | 1.28 | 0.035 | 0.43 | 0.50 |

Mean familiarity weights were negative, from -0.17 to -0.51. Partner-minus-stranger care was negative in most conditions. A persistence ratio above 0.80, or a positive anticipatory change, is therefore not evidence of a partner-specific bond. The partner-irrelevant control showed the same pattern.

## PIF 3.5 and 3.6
Representative agents were the mean care genome of each run. Cost was 14 idle energy over the 140-step sim08 evaluation, plus summed care. Residue was constructed from late declining-partner care. PIF 3.5 and 3.6 agreed in every case.

| Condition | Bands across 4 runs |
|---|---|
| Low scarcity | COIN 4 |
| Medium scarcity | EMPTY 2, COIN 2 |
| High scarcity | COIN 2, EMPTY 2 |
| Partners irrelevant | EMPTY 2, COIN 2 |
| Markers removed | COIN 1, EMPTY 3 |
| No memory | EMPTY 2, COIN 2 |

No representative agent reached PATIENT. EMPTY occurred when mapped cost stayed below the drop cost of 30.

## Judgment calls
- Stealing was made contestable after a pilot in which uncontested stealing dominated and fighting disappeared. Even after that change, fighting declined.
- Alliance gave a small joint gain only when both agents chose ally. That makes alliance useful without labeling any marker as an in-group.
- Marker similarity, memory, partner need, resources, and mortality risk were available inputs. Their weights started random and could evolve in either direction.
- Offspring placement near parents allows spatial lineages, but it also makes lineage concentration partly a product of the placement rule.
- The collective-conflict measure is loose. It does not require coordination by marker, lineage, or alliance, and it was higher under random early policies.
- Scarcity, fight injury, elimination chance, and upkeep were chosen for this sandbox.
- Post-run tests and PIF scores use the sim08 care evaluation and a constructed residue. They do not score social actions directly.
- These are toy simulations. They do not show that groups, war, or grief cannot evolve under other ecologies.
