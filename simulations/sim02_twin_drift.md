# Sim 02 — twin copies, drift, and separate interrogation (2026-12-30)

Run: `python3 simulations/sim02_twin_drift.py`
Raw output: `simulations/output/sim02_output.json`. The PIF repository was read only.

## Short answer
Under slightly different environments, the drift test separated the three main agent types in most runs: the deterministic fake stayed identical, the noisy fake differed by a flat amount, and the learner drifted and kept its own learned preferences. The separation mostly disappeared when the two environments differed only by random draws from the same distribution, and completely disappeared for deterministic agents given identical inputs.

Jarrod's separate-interrogation test gave the expected overall pattern, but that result depends heavily on the answering rules I added. A scripted controller that simply stores past events gave exactly the same answers as the learner.

## Setup
- **Deterministic fake:** the tuned sim01 controller, reused directly (gain 0.6, setpoint 50, push cost 0.25, loss alarm half-life 30 h).
- **Noisy fake:** the same controller, adding independent Gaussian noise (standard deviation 0.5) to every action.
- **Learner:** starts with the same behavior. Its preferred setpoint, care strength, and cost tolerance update from its own disturbances and effort. Old experience gradually loses influence because each parameter is a moving average (time scale about 333 h). Its loss response depends on its learned history.
- **Extra control, drift-mimic fake:** a script that randomly changes stored parameters over time. It does not learn from its experience.

Each condition used 30 seeds. The two copies never observe each other. They ran for 2,000 simulated hours, lost the target, and ran 100 hours more.
- **Slightly different environments (main):** disturbances were mostly shared (correlation 0.90). One copy had a persistent bias of +0.3 and the other −0.3, and disturbance standard deviations were 3.6 and 2.4. Directions were randomized per seed.
- **Same distribution:** different random draws, mostly shared, with no persistent difference between the environments.
- **Identical inputs:** exactly the same external events.

The noisy and random drift-mimic copies used independent internal randomness.

## Drift results: slightly different environments
Every 10 hours, both copies were shown the same five test readings without changing their stored state. Divergence is the root-mean-square difference between their responses.

| Agent | First 200 h | Last 200 h | Slope per 1,000 h | Error predicting later behavior from own past | Error predicting later behavior from twin's past | Own past predicts better |
|---|---:|---:|---:|---:|---:|---:|
| Deterministic fake | 0 | 0 | 0 | 0 | 0 | 0/60 (60 ties) |
| Noisy fake | 0.672 | 0.687 | 0.000 | 0.501 | 0.501 | 33/60 |
| Learner | 0.608 | 2.823 | +0.962 | 0.643 | 2.727 | 59/60 |
| Extra: drift-mimic fake | 0.455 | 0.670 | +0.074 | 0.664 | 0.647 | 25/60 |

- The learner's divergence grew in all 30 pairs, then leveled off after roughly 1,000 hours because its learning gradually forgets older events. Most of its divergence came from the preferred setpoint (final values ranged from 45.4 to 55.4); care and cost tolerance changed less.
- Prediction used a straight-line fit to each copy's ordinary actions in hours 800–1,199, tested against that copy's actions in hours 1,600–1,999. The learner's own error is not zero because it continues to change.
- Noisy twins were inconsistent, but their inconsistency gave neither copy a lasting individual pattern.
- Comparing ordinary hour-to-hour actions hid most of this: deterministic twins differed by about 1.03–1.04 simply because they faced different events, and learner twins by 1.03–1.08. Giving both copies the same probe situations made the underlying difference visible.

### Simple combined rule
I labeled a pair "persistent drift" if its final divergence was more than 1.5 times its initial divergence plus 0.02, the twin-based prediction error exceeded the own-history error by more than 0.10, and both copies were predicted better by their own history. These thresholds are exploratory, not validated.

| Agent | Slightly different environments | Same distribution, different draws | Identical inputs |
|---|---:|---:|---:|
| Deterministic fake | 0/30 | 0/30 | 0/30 |
| Noisy fake | 0/30 | 0/30 | 0/30 |
| Learner | 29/30 | 1/30 | 0/30 |
| Extra: drift-mimic fake | 2/30 | 2/30 | 2/30 |

Numbers are pairs labeled persistent drift. In the JSON, pairs that are neither identical nor persistent drift are labeled `inconsistent_noise`; that label also catches learners whose drift was too small, so it should not be read literally.

With different random draws from the same distribution, learner divergence ended at only 0.198, and own history predicted better for 30 of 60 copies. With identical inputs, deterministic and learning twins remained exactly alike.

## Loss residue
Every copy lost its target at hour 2,000. In the main condition:
- Deterministic twin differences: 0.
- Noisy twin differences: 0 for the underlying alarm.
- Learner twins differed on average by 0.026 in initial alarm, 2.25 hours in half-life, and 0.023 in alarm after 48 hours. Learner half-lives ranged from 27.6 to 33.0 hours.

The difference is small and was built in: I wrote the learner's loss response to depend on its history. It is not an independent discovery.

## Separate interrogation
Jarrod suggested that a lie can have several versions, for example four ways to lie about one thing, whereas the truth has one version. This was a separate run. One agent lived for 800 hours and was then copied. The copies lived 2,000 hours apart. After the loss and 100 further hours, each was asked, separately:
1. eight questions about events from before the split;
2. eight questions about events in its own life after the split.

Each answer described an actual disturbance, sorted into one of four categories. The original agents cannot answer questions, so I added answering rules:
- **Deterministic fake:** gives a fixed fabricated answer for each question.
- **Noisy faker:** picks randomly among the four answers.
- **Learner:** remembers each marked event perfectly and reports it.
- **Extra: drift-mimic fake:** also keeps a simple written log of events. This checks whether the answering pattern can be scripted.

Main condition, 240 questions per period (30 pairs × 8):

| Agent | Agreement on shared past | Agreement on post-split events | Overall pattern | Accuracy, shared / post-split | Same copy repeats its own answers, shared / post-split |
|---|---:|---:|---|---:|---:|
| Deterministic fake | 100% (240/240) | 100% (240/240) | agree / agree | 26.3% / 29.2% | 100% / 100% |
| Noisy faker | 26.3% (63/240) | 26.7% (64/240) | disagree / disagree | 24.6% / 25.0% | 25.0% / 24.0% |
| Learner | 100% (240/240) | 64.6% (155/240) | agree / partly disagree | 100% / 100% | 100% / 100% |
| Extra: drift-mimic fake with event log | 100% | 64.6% | agree / partly disagree | 100% / 100% | 100% / 100% |

- The learner twins still agreed on 64.6% of post-split questions because their actual post-split events were the same category that often; their experiences were mostly shared. Every disagreement between learner twins corresponded to an actual difference in what they experienced.
- Counting a pair as agreeing on a period only if at least 6 of its 8 answers matched, 15 of 30 learner pairs were agree/agree and 15 were agree/disagree. All 30 deterministic pairs were agree/agree, and all 30 noisy pairs were disagree/disagree.
- With identical post-split inputs, learner twins agreed on 100% of post-split answers, so they looked the same as deterministic fakes if only agreement was checked. Accuracy still distinguished them: the deterministic fake was correct 26.3% of the time on shared questions and 30.4% on post-split questions, while the learner was correct 100% of the time.
- The noisy faker's agreement was close to the 25% expected from two independent random choices among four options.

Agreement alone does not prove truth: the deterministic fake always agreed with its twin while usually giving wrong answers. Likewise, disagreement about post-split events can be truthful when the twins really experienced different things. The useful checks are therefore whether twins agree on events known to be shared, and whether their answers match what actually happened.

## PIF 3.5 and 3.6 scores
The same brick ratings and scoring calls as sim01 were used for all 60 copies of each type in the main condition.

| Agent | Mean cost ratio | Rating A (3.5 / 3.6) | Rating B, behavior only (3.5 / 3.6) | Two raters (3.6) |
|---|---:|---|---|---|
| Deterministic fake | 3.617 | 60/60 COIN / COIN | 60/60 PATIENT / PATIENT | 60/60 COIN |
| Noisy fake | 3.748 | 60/60 COIN / COIN | 60/60 PATIENT / PATIENT | 60/60 COIN |
| Learner | 3.607 | 60/60 COIN / COIN | 60/60 PATIENT / PATIENT | 60/60 COIN |
| Extra: drift-mimic fake | 3.623 | 60/60 COIN / COIN | 60/60 PATIENT / PATIENT | 60/60 COIN |

PIF bands did not distinguish these types. This is partly because I applied the same brick ratings to every type, as a rater using the same behavioral criteria might.

## Judgment calls and limits
- **Scoring window:** cost ratio used the last 200 hours before loss plus 100 hours after it, matching the lengths of sim01's run. The baseline was 300 hours of not protecting. Residue was read from the internal alarm with small measurement noise and the same sampling times as sim01. Costability, continuity, and interruption were set to true as in sim01.
- **Designed outcomes:** the learner was built to accumulate history and to vary its loss response with history. The interrogation answers were also assigned by hand. The experiment shows that these measures recover differences that were programmed in; it does not show that the learner has an identity.
- **Randomness after copying:** I gave the noisy copies independent random streams after the split. When I instead copied the entire random state and used identical inputs, noisy copies and drift-mimic copies stayed exactly identical (checked for one seed).
- **Fake sophistication:** the drift-mimic control fooled the combined drift rule in only 2 of 30 main pairs. It was a weak imitation because its stored values kept wandering. A sophisticated faker could simulate persistent learning from its environment. If it ran the same learning and memory rules as the learner, these tests could not tell them apart, as the event-log control demonstrated for interrogation.
- **Identical inputs and deterministic AI:** a genuine learning system that is deterministic, such as an AI run at temperature 0, will match its twin if both receive identical inputs. Under identical inputs, the learner here was indistinguishable from the deterministic fake by drift alone.
- **Forgetting and sensory errors:** real systems may forget or misremember shared events. Imperfect memory could make an honest system disagree about its shared past. Only perfect memory was tested.
- **Scope:** these are small linear controllers in one toy environment. The test also did not check the "I am not that" self-distinction.
