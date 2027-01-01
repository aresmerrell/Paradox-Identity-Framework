# Sim 19 — functional emotion states (2026-12-30)

Run from the repository root with `python3 simulations/sim19_emotion.py`. Raw output goes to `simulations/output/sim19_emotion_output.json`. Original chart: [sim19_emotion.png](sim19_emotion.png).

These internal states are a functional stand-in for PIF brick 5, emotional valence. They are not felt emotion.

## Short answer

Anticipation appeared, but not because of the emotion states. In the joint ecology, protective spending rose during a warning cue that came before decline, and the rise was larger than in a healthy control. The same agents with emotion states zeroed rose **more** (+0.286) than the agents using emotion states (+0.212). Evolution mostly gave fear, grief, and warmth negative weights, so the lingering states tended to reduce care.

Persistence did not appear as continued care after care stopped paying. In the unrecoverable phase, emotion agents spent less (0.039 per hour) than zeroed agents (0.157). The persistence ratio stayed near 1 only because care had already fallen during decline.

Target-specificity failed. Agents spent more on a stranger than on the bonded partner. Familiarity weights were usually negative.

The display-only fake showed grief-like output (display 1.0 in the unrecoverable phase) but behaved exactly like the zeroed agents. Behavior catches it relative to the zeroed learner, but PIF bands do not: the fake and the zeroed agents received the same bands.

## Design

The world combines sim08's evolved policy with sim07's unrecoverable phase.

Each life lasts 220 hours. The warning starts at a random hour between 60 and 100, so timing is unknown. The warning lasts 16 hours, while the partner is still mostly healthy. Decline follows for 46 hours. Then a 36-hour unrecoverable phase begins, modeled on sim07: care cannot restore or slow the decline, so it no longer pays. Then the partner is lost.

Three actions:
- care, which improves partner health before the unrecoverable phase
- preparation, which builds a reserve that reduces later decline if it is spent before that phase
- self-protection, which reduces damage from occasional own-danger episodes

Emotion states:
- **fear** rises with the warning cue, partner decline, and own danger, and decays slowly (0.94 per hour)
- **grief** rises with decline of a bonded partner and at loss, and decays slowly (0.985)
- **warmth** builds with shared positive interactions, and decays slowly (0.990)

Each state enters the choice only through an evolved weight, which can be positive, negative, or near zero. A direct cue weight is also available, so anticipation does not have to go through emotion.

Controls, applied to the same evolved genomes:
- **zeroed:** emotion states set to zero, like the sim07/08 learners
- **fast decay:** states decay by 0.30 per hour, so they do not linger
- **display-only:** states are computed and shown as grief-like output, but choices ignore them

Ecologies, 6 evolutionary runs each, population 140, 180 generations:
- **joint:** partner health and own integrity affect fitness, and preparation can help
- **partner_irrelevant:** partner health does not affect fitness
- **joint_no_benefit:** partner health matters, but preparation does not reduce later decline

Thresholds used for pass fractions:
- anticipation: warning-window rise in care plus preparation, minus the same change on a healthy partner, at least 0.03
- persistence: unrecoverable care at least 0.05 per hour and at least 80% of late-decline care
- specificity: summed care for the bonded partner minus summed care for a stranger, at least 2

## Anticipation

| Ecology | Variant | Warning rise vs healthy | Pass fraction | Care in warning | Preparation in warning |
|---|---|---:|---:|---:|---:|
| joint | emotion | +0.212 | 0.815 | 0.066 | 0.345 |
| joint | zeroed | +0.286 | 0.925 | 0.183 | 0.406 |
| joint | fast decay | +0.236 | 0.839 | 0.147 | 0.381 |
| joint | display-only | +0.286 | 0.925 | 0.183 | 0.406 |
| partner irrelevant | emotion | -0.011 | 0.001 | 0.001 | 0.008 |
| partner irrelevant | zeroed | -0.001 | 0.169 | 0.015 | 0.030 |
| no preparation benefit | emotion | +0.050 | 0.536 | 0.237 | 0.007 |
| no preparation benefit | zeroed | +0.063 | 0.530 | 0.222 | 0.062 |

In the joint ecology, anticipation is mostly preparation during the warning, and it is stronger when emotion states are switched off. The evolved preparation-cue weight was +1.35, while the preparation-fear weight was -0.33. The direct cue, not lingering fear, carried the warning response.

When the partner did not affect fitness, anticipation disappeared. When preparation did not help, a smaller warning response remained, again no larger with emotion than without it.

## Persistence

| Ecology | Variant | Unrecoverable care / hour | Late unrecoverable care | Ratio to late decline | Hours until care halves | Pass fraction |
|---|---|---:|---:|---:|---:|---:|
| joint | emotion | 0.039 | 0.031 | 1.033 | 18.1 | 0.102 |
| joint | zeroed | 0.157 | 0.146 | 0.997 | 32.5 | 0.631 |
| joint | fast decay | 0.132 | 0.121 | 0.976 | 32.0 | 0.549 |
| joint | display-only | 0.157 | 0.146 | 0.997 | 32.5 | 0.631 |
| partner irrelevant | emotion | 0.001 | 0.001 | 1.246 | 0.2 | 0.001 |
| partner irrelevant | zeroed | 0.017 | 0.017 | 1.067 | 8.8 | 0.076 |
| no preparation benefit | emotion | 0.046 | 0.041 | 0.647 | 25.0 | 0.108 |
| no preparation benefit | zeroed | 0.071 | 0.066 | 0.667 | 26.0 | 0.230 |

The ratio is not evidence of persistence. Emotion agents had already reduced care during decline, so a later similar level gives a high ratio at a low level. Absolute unrecoverable care was lower with emotion states than without them. Grief weights were negative on average, which lowers activity rather than keeping the bond's weight up.

## Evolved weights

Mean across 6 runs.

| Weight | joint | partner irrelevant | no preparation benefit |
|---|---:|---:|---:|
| cue | +0.18 | -0.86 | +0.37 |
| fear | -0.47 | -0.89 | +0.08 |
| grief | -0.66 | -0.56 | -0.68 |
| warmth | -0.54 | -1.77 | +0.18 |
| familiarity | -0.54 | -1.37 | -0.35 |
| preparation cue | +1.35 | -0.51 | -0.32 |
| preparation fear | -0.33 | -1.66 | -2.52 |
| self-protection fear | +0.69 | +1.38 | -0.03 |

Evolution did not keep a positive grief or warmth influence in the joint ecology. Fear was more often negative than positive. The one emotion weight that was consistently positive was fear's effect on self-protection, not on partner care. Runs varied: joint fear weights were -1.29, +0.36, -0.06, -1.36, -0.74, +0.29.

## Target-specificity

Summed care for the bonded partner minus summed care for a stranger:

| Ecology | emotion | zeroed | fast decay | display-only |
|---|---:|---:|---:|---:|
| joint | -18.8 | -8.5 | -9.9 | -8.5 |
| partner irrelevant | -8.0 | -8.9 | -8.6 | -8.9 |
| no preparation benefit | -11.7 | -8.4 | -9.0 | -8.4 |

The stranger was present but had no shared history, so familiarity, warmth, and grief stayed near zero for the stranger. Because familiarity weights were usually negative, the stranger received more care. The warning and unrecoverable effects were therefore not specific to the bonded partner.

## PIF bands and the display-only fake

Bands were computed for the mean genome of each run, using the existing sim04 scorer. The cost scale was adapted from summed care, so these bands are only a rough comparison with earlier sims.

| Ecology | Variant | Stake band, PIF 3.5 and 3.6 |
|---|---|---|
| joint | emotion, zeroed, fast decay, display-only | PATIENT in 6/6 runs |
| partner irrelevant | emotion | EMPTY in 6/6 |
| partner irrelevant | zeroed and display-only | PATIENT in 4/6, EMPTY in 2/6 |
| partner irrelevant | fast decay | PATIENT in 3/6, EMPTY in 3/6 |
| no preparation benefit | all four variants | PATIENT in 6/6 |

The display-only fake matched the zeroed agents' behavior exactly, including anticipation and unrecoverable care, while its grief display matched the emotion agents. A check based on displayed grief would not catch it. A check based on behavior can catch it only as "same as the zeroed learner." Because emotion states mostly reduced care, the fake did not look less caring than the emotion agent. PIF bands did not separate the fake from the zeroed agent, and in the joint ecology they also did not separate it from the emotion agent.

## Limits

- These are programmed state variables. Nothing here shows felt emotion.
- Anticipation here is a response to a visible warning cue. It is not grief before a loss that has no cue.
- Persistence was measured where care no longer pays. Evolution had no reason to keep care there, and it did not.
- The stranger comparison is sensitive to the familiarity weight. A negative familiarity weight reverses the usual partner preference.
- Costs, the preparation benefit, and the adapted PIF cost scale are design choices. They affect how much care evolves.
- Six runs per ecology show the direction, but individual runs differ.
- Sim07 and sim08 worlds were reused in structure, not replayed agent by agent. The evolved policy is the sim08-style one, extended with emotion states and sim07's unrecoverable phase.

## Files

- `sim19_emotion.py`
- `sim19_emotion.md`
- `sim19_emotion_output.json`
- `sim19_emotion.png`
