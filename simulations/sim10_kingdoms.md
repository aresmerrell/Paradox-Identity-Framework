# Sim 10 — two medieval kingdoms (2026-12-30)

Run: `python3 simulations/sim10_kingdoms.py`. Raw output: `simulations/output/sim10_output.json`. The PIF repository was not changed.

## Short answer
The kingdom setting did not produce tribute, loyal defense, or in-kingdom favoritism. Farmers mostly stopped giving food to the castle or to forces. Forces more often stole from or extorted their own farmers than guarded them. Raids continued, and raids were sometimes joined by another force from the same kingdom, but that coordination was already present at the start and was not unique to between-kingdom competition.

Partner-specific bonding did not reliably appear. The combined swap test failed in every condition because the scar measure did not differ between partner and stranger. Twin preference was mixed across runs. Persistence ratios were high, but that alone does not show a partner-specific bond.

## Setup
Two kingdoms, each with 40 agents: about 85% farmers and 15% forces. Farmers harvested food. Forces did not farm. Each agent had a partner that degraded and needed food. Agents knew a constant own-mortality hazard of 0.004 per step, plus injury, as an input with an evolvable weight.

Farmer actions: keep, share, give to the castle, give to forces, hide, flee, steal.
Force actions: guard plots, guard the castle, raid the other kingdom, extort own farmers, steal from own farmers, idle.
Encounters also allowed share, steal, fight, flee, and ally. Agents could remember encounters. Kingdom of origin was visible.

Castle stores slowly fed the forces of that kingdom. This makes stored food useful to forces, but it does not require farmers to give it, and it does not reward loyalty directly.

Selection was individual reproduction within each kingdom. In the competition condition, a kingdom whose surviving fitness fell below 0.35, and that was weaker than the other kingdom, was repopulated by copies from the other kingdom. Controls were isolated kingdoms with no raids and no between-kingdom replacement, no roles (all farmers), and an unstructured mix in which encounters ignored kingdom.

Each condition ran 3 times for 150 generations. Genomes started random.

## Pre-stated thresholds
- **Tribute:** farmer gifts to the castle or to own forces at least 8% of farmer choices.
- **Protection:** force guarding minus force predation on own farmers at least 0.05.
- **Raids:** raid choices at least 8% of force choices.
- **Coordination:** fraction of raids joined by another same-kingdom force in the same step at least 0.10.
- **In-group cooperation:** share+ally toward same-kingdom agents minus toward other-kingdom agents at least 0.05.
- **Sacrifice:** force deaths while guarding at least 2% of force deaths.
- **Persistence:** late declining-partner care / late healthy-partner care at least 0.80.
- **Anticipatory care:** decline-minus-healthy change in care at least 0.01.
- **Swap:** partner-minus-stranger care at least 2 and scar difference at least 0.25.
- **Twins:** at least 70% of twin pairs each prefer their own partner.

## Results
Early means the first 15 generations. Late means the last 15.

| Condition | Tribute early | Tribute late | Guard late | Prey late | Protection difference, final | Raid late | Coordination late | In-group, final |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Competition | 0.130 | 0.007 | 0.308 | 0.511 | -0.193 | 0.106 | 0.357 | -0.018 |
| Isolated | 0.112 | 0.005 | 0.150 | 0.772 | -0.562 | 0.000 | 0.000 | -0.005 |
| No roles | 0.036 | 0.005 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | -0.073 |
| Unstructured | 0.156 | 0.031 | 0.276 | 0.478 | -0.198 | 0.090 | 0.316 | — |

Tribute fell well below 8% in every condition. Forces preyed on their own farmers more than they guarded them. Raids stayed near 9–11% of force choices under competition and in the unstructured mix. Coordination exceeded 0.10, but early coordination was already about 0.41–0.48, so it did not emerge as a new pattern. In-group cooperation did not pass. One competition run ended with an in-group difference of +0.052, but the condition average was -0.018.

Final sacrifice rate was 0 under competition and isolated kingdoms, and 0.037 in the unstructured mix. Force deaths were rare, so this measure is thin.

## Post-run bond tests
| Condition | Swap pass | Twin fraction | Mean partner-minus-stranger care | Persistence ratio | Anticipatory change |
|---|---:|---:|---:|---:|---:|
| Competition | 0% | 0.54 | -1.41 | 1.05 | 0.014 |
| Isolated | 0% | 0.55 | 1.60 | 1.27 | 0.057 |
| No roles | 0% | 0.62 | 10.61 | 0.97 | -0.019 |
| Unstructured | 0% | 0.64 | 4.72 | 0.97 | -0.010 |

Swap failures occurred even when partner-minus-stranger care was positive, because both partner and stranger care were above the scar threshold of 0.05, so the scar difference was zero. Twin results varied by run: one competition run had every twin pair prefer its own partner, while the other two were about 30%. The no-role control had the largest mean partner-minus-stranger care, so kingdom competition did not uniquely produce specificity.

## PIF 3.5 and 3.6
Representative agents were the mean care genome of each run. Cost was 14 idle energy plus summed care from the sim08 evaluation. Residue was constructed from care level. PIF 3.5 and 3.6 agreed. All 12 representative agents were PATIENT under both the old cost ratio and the sim05 rubric.

This PATIENT result should not be read as evidence of bonding. The mapped costs were high, about 57–92, and the rubric did not separate these agents by partner specificity.

## Judgment calls
- Castle stores feeding forces makes provisioning useful to forces, but farmers were not rewarded for giving. Tribute still declined.
- Kingdom identity was visible. It had no built-in cooperative meaning.
- Roles were reassigned each generation, so a role was not an inherited identity.
- Between-kingdom replacement copies genomes from the stronger kingdom. That is multilevel selection, but it does not specify loyalty.
- The scar threshold used in the sim08 swap test does not distinguish agents when both partner and stranger receive enough care to count as keeping a scar.
- Coordination counts simultaneous raids by forces of the same kingdom. It does not show a plan.
- Only 3 runs per condition were used, so run-to-run differences are large.
- These are toy simulations.
