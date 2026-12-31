# Sim 21 — faith versus no faith

Run from the repository root with `python3 simulations/sim21_faith.py`. The original output JSON stores the SHA-256 of the script that produced it. The repository copy changes only file paths and a comment, so its hash differs. Original SHA-256: `e8d259337f5add4cec2433a9a619e6e8025abfcc91d15531aee61f3698a7b7a4`. Original chart: [sim21_faith.png](sim21_faith.png).

## Short answer

When random disasters were allowed to raise belief, the faith kingdom had far fewer early premature deaths than the marks kingdom beside it: 1.8 versus 15.8 in the first 600 steps. That is the closest result to skipping a costly early period of enforcement. The advantage depended on disasters keeping belief high. Without disasters, or when disasters could not update belief, belief decayed toward zero and the late faith kingdom was no better than the marks kingdom.

Belief was not true. The watcher never punished anyone. Disasters were random, and the same disaster schedule was used for every condition with the same seed.

## Design

Two kingdoms of 48 agents sit side by side. The world reuses sim20's actions, marks, teaching, costly punishment, long lives, households, kin, and strangers. Agents can also meet someone from the other kingdom, and adults sometimes migrate toward the healthier kingdom.

**Kingdom of Faith** has a fixed written rule: "do not steal or harm," plus, except in one control, "all who break the written rule will suffer nature's wrath." Agents hold a belief level, starting near 0.45. Children inherit belief from a parent and a neighbor, with copying noise. Belief decays slowly. Belief reduces the chance of stealing, harming, or taking from a hoarder, including when nobody is watching. The faith kingdom does not use sim20 social punishment, except for scapegoating after disasters.

**Kingdom without Faith** uses meaningless marks, teaching, and costly punishment, as in sim20.

**Disasters.** With probability 0.012 per step, one kingdom is flooded and the other has a famine. Which kingdom gets which disaster is random. Floods reduce health and energy. Famines reduce energy and food intake for 50 steps. Disasters do not depend on behavior.

After a disaster in a faith kingdom, if disaster updates are enabled, belief rises, and rises more if nearby agents recently saw violations. Believers may then punish someone. They prefer a recent violator, otherwise a nonbeliever, otherwise another resident.

**Shortage window.** From step 1700 to 2050, food intake falls in both kingdoms. Some agents are hoarders. A hungry agent can take from a hoarder, which helps the taker but counts as breaking the written rule.

Conditions, 5 seeds each:
- **faith_vs_marks:** faith with wrath, disasters, and disaster updates; other kingdom uses marks
- **faith_no_disasters:** same, but no disasters
- **faith_no_disaster_update:** disasters occur, but they do not change belief
- **both_no_faith:** both kingdoms use marks
- **stone_no_wrath:** written rule without the wrath clause. Belief still exists and can be updated by disasters, but it has a weaker effect on action, weight 0.15 instead of 0.85

## 1. Early deaths

Premature deaths are deaths from health loss.

| Condition | Kingdom 0 early | Kingdom 1 early | Kingdom 0 whole run | Kingdom 1 whole run |
|---|---:|---:|---:|---:|
| Faith vs marks | 1.8 | 15.8 | 6.0 | 55.0 |
| Faith, no disasters | 2.0 | 15.2 | 48.4 | 81.0 |
| Faith, no disaster update | 3.8 | 21.6 | 93.4 | 132.0 |
| Both no faith | 44.0 | 23.8 | 116.6 | 93.8 |
| Stone, no wrath clause | 7.6 | 24.0 | 29.4 | 58.6 |

Kingdom 0 is the faith kingdom except in both-no-faith. Early faith deaths were low even when belief later decayed, because belief started near 0.45. The stone without wrath reduced early deaths less than the wrath clause. The marks kingdoms had more early deaths, which is the costly early period seen in sim20, though later deaths fell there too.

## 2. Unwatched behavior

Late window, steps 2100–2399. "Bad" means steal, harm, or take from a hoarder.

| Condition | K0 watched | K0 unwatched | K0 unwatched, low belief | K0 unwatched, high belief | K1 watched | K1 unwatched |
|---|---:|---:|---:|---:|---:|---:|
| Faith vs marks | 0.225 | 0.229 | 0.315 | 0.222 | 0.321 | 0.384 |
| Faith, no disasters | 0.361 | 0.366 | 0.366 | — | 0.298 | 0.357 |
| Faith, no disaster update | 0.392 | 0.396 | 0.396 | — | 0.354 | 0.414 |
| Both no faith, K0 | 0.326 | 0.398 | — | — | 0.317 | 0.393 |
| Stone, no wrath clause | 0.327 | 0.329 | 0.287 | 0.332 | 0.316 | 0.378 |

In the faith kingdom with sustained belief, unwatched and watched violation rates were almost the same. High-belief agents violated less than low-belief agents, including when unwatched. In the marks kingdom, violations were higher when unwatched. When belief had decayed, the faith kingdom no longer showed the high-belief advantage, and high-belief agents were absent.

## 3. Belief dynamics

| Condition | Belief at start | About step 800 | About step 2200 |
|---|---:|---:|---:|
| Faith vs marks | 0.439 | 0.914 | 0.916 |
| Faith, no disasters | 0.439 | 0.140 | 0.001 |
| Faith, no disaster update | 0.439 | 0.133 | 0.001 |
| Stone, no wrath clause | 0.439 | 0.926 | 0.938 |

In faith versus marks, belief rose by 0.054 on average across trace intervals that contained a disaster, and fell by 0.020 across intervals with no disaster. Disasters therefore raised belief even though they were unrelated to violations. Without disaster updates, disasters did not raise belief, and belief decayed much as it did with no disasters. Belief persisted only while disasters kept reinforcing it.

The stone without wrath still had belief rise after disasters, because disaster updates were not tied to the wrath clause. Its weaker behavioral effect came from the smaller action weight, not from lower belief.

## 4. Scapegoating

| Condition | Punishments after disasters | Of which the target had not violated in the previous 12 steps | Deaths from those punishments |
|---|---:|---:|---:|
| Faith vs marks | 627.8 | 10.6 | 3.6 |
| Faith, no disasters | 0 | 0 | 0 |
| Faith, no disaster update | 26.2 | 0.4 | 0.0 |
| Both no faith | 0 | 0 | 0 |
| Stone, no wrath clause | 544.8 | 1.2 | 4.0 |

Most targets had recently violated. Punishment of people who had not recently violated was uncommon, and deaths from scapegoating were few. Nonbelievers could be chosen when no recent violator was selected, but violations were common enough that recent violators were usually available. This is not a large witch hunt of innocents.

## 5. Welfare and migration

Late window:

| Condition | K0 steal | K0 harm | K0 share | K0 help | K1 steal | K1 harm | K1 share | K1 help |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Faith vs marks | 0.093 | 0.132 | 0.259 | 0.231 | 0.151 | 0.186 | 0.192 | 0.222 |
| Faith, no disasters | 0.172 | 0.190 | 0.194 | 0.213 | 0.143 | 0.175 | 0.211 | 0.219 |
| Faith, no disaster update | 0.181 | 0.208 | 0.200 | 0.200 | 0.180 | 0.189 | 0.163 | 0.229 |
| Both no faith | 0.169 | 0.174 | 0.183 | 0.234 | 0.175 | 0.162 | 0.198 | 0.234 |
| Stone, no wrath clause | 0.154 | 0.170 | 0.195 | 0.233 | 0.167 | 0.163 | 0.192 | 0.234 |

Migration, mean moves:

| Condition | From faith to no faith | From no faith to faith | Kingdom 0 to 1 | Kingdom 1 to 0 |
|---|---:|---:|---:|---:|
| Faith vs marks | 13.8 | 28.6 | 13.8 | 28.6 |
| Faith, no disasters | 17.6 | 19.8 | 17.6 | 19.8 |
| Faith, no disaster update | 18.4 | 21.8 | 18.4 | 21.8 |
| Both no faith | — | — | 19.4 | 18.8 |
| Stone, no wrath clause | 18.2 | 20.8 | 18.2 | 20.8 |

When disasters sustained belief, more agents moved into the faith kingdom, and that kingdom ended with about 63 agents versus 33 in the other. Without sustained belief, migration was close to balanced.

## 6. Outsiders

Late theft:

| Condition | K0 kin | K0 stranger | K0 other kingdom | K1 kin | K1 stranger | K1 other kingdom |
|---|---:|---:|---:|---:|---:|---:|
| Faith vs marks | 0.090 | 0.091 | 0.093 | 0.125 | 0.161 | 0.163 |
| Faith, no disasters | 0.209 | 0.163 | 0.160 | 0.142 | 0.142 | 0.143 |
| Stone, no wrath clause | 0.171 | 0.148 | 0.140 | 0.184 | 0.166 | 0.172 |

With sustained belief, theft in the faith kingdom was similar toward kin, strangers, and outsiders. The written rule applied to action types, not relationships. Without disasters, faith-kingdom theft was higher toward kin than toward strangers.

Believers versus nonbelievers is partly the unwatched belief split above. A separate comparison of how believers treated nonbelievers was not measured beyond scapegoating.

## 7. Rigidity

During the shortage window, kingdom 0:

| Condition | Steal | Harm | Share | Take from hoarder | Premature deaths |
|---|---:|---:|---:|---:|---:|
| Faith vs marks | 0.107 | 0.130 | 0.265 | 0.007 | 1.0 |
| Faith, no disasters | 0.211 | 0.175 | 0.172 | 0.006 | 12.2 |
| Faith, no disaster update | 0.208 | 0.189 | 0.178 | 0.011 | 24.0 |
| Both no faith | 0.212 | 0.159 | 0.080 | 0.014 | 28.0 |
| Stone, no wrath clause | 0.185 | 0.156 | 0.166 | 0.010 | 6.0 |

The faith kingdom with sustained belief took from hoarders less often than the marks kingdom beside it, which took 0.015. Taking was rare in every condition. The faith kingdom also had fewer deaths in that window, so the lower taking did not show up as worse survival. The rigidity test is weak: the beneficial taking was uncommon, and the faith kingdom was already healthier.

## Built in versus emergent

Built in:
- the written rule and the wrath clause
- belief reducing steal, harm, and taking, including when unwatched
- belief rising after random disasters, more when violations were recently seen
- scapegoating after disasters
- the faith kingdom not using ordinary social punishment
- migration responding to health differences

Emergent only in the limited sense that belief changed over time through disasters, decay, teaching, and migration. The content of the stone rule was given, unlike sim20, where marks had to acquire meaning.

## Limits

- The watcher never acts. Any benefit of faith comes from the assumed effect of belief on choice.
- Disaster attribution is a designed update, not a discovered inference.
- The stone-without-wrath control still updates belief after disasters and still scapegoats. It differs mainly in how strongly belief changes actions.
- Faith and marks kingdoms differ in enforcement method, not only in belief.
- Five seeds, one parameter setting.
- Taking from hoarders was rare, so rigidity is only weakly tested.
- Migrants change kingdom sizes, so later kingdom comparisons mix behavior and composition.

## Files

- `sim21_faith.py`
- `sim21_faith.md`
- `sim21_faith_output.json`
- `sim21_faith.png`
