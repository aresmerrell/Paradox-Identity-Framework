# Sim 18 design — removing PIF bricks from a toy agent

This document records the original design. The experiment has since been built and run; see [sim18_brick_ablation.md](sim18_brick_ablation.md) for results and differences in implementation.

Source of the definitions: README.md, "The 20 Bricks (Full Definitions)", on main in Paradox-Identity-Framework. PIF_3.5.md confirms that bricks 1–5 are the Crucible and bricks 6–20 are the Sky-Scraper. The older v1.x numbering is obsolete.

## Main question and its limit

Jarrod's question is how much identity can be taken away before it is gone. This experiment can answer a narrower question: which programmed mechanisms does this toy agent need in order to keep the three sim15 signatures?

- **History effect:** holding the current situation constant, the agent pays a cost more often after shared, reciprocated history than with a stranger, a mere co-resident, or a partner that burned it.
- **Chosen-neighbor preference:** given a choice, the agent helps the neighbor with shared history more often than a mere co-resident.
- **Declining when self wins:** the agent declines more often when its self drive is stronger than its bond drive.

Removing a programmed mechanism is not the same as removing part of a person's identity. The agent does not feel anything that this experiment can measure.

## Proposed agent

Start with the sim15 dual agent: a self drive and a bond drive compete, and each partner has its own history. Add one switch per brick. Each brick gets its own small effect on top of the two drives, with a weight that evolution can set, including setting it near zero. Where a brick already overlaps with sim15, move that existing part under the brick's switch instead of adding a duplicate.

Fix the mapping before looking at results, because the way the bricks are wired will partly decide which removals matter. Bricks 6, 9 and 18 are the most directly tied to the sim15 signatures by construction. If removing one of them removes the signature, that is partly a consequence of the design, and the report should say so.

When a brick is switched off, only that brick's contribution disappears. Its inherited genes stay as they were.

### Dependency rule

The dependencies below are proposed for this toy agent; the README does not list brick-by-brick dependencies. I propose **limited fallbacks**: if a supporting brick is off, the dependent brick still works using current observations or a short memory of the last 3 events, and that brick is marked as weakened. Only strict dependencies, if any, switch a second brick off automatically. This avoids deciding in advance that removing one core brick removes everything above it. Record both the brick that was removed and every dependent brick that was weakened.

The README describes the Crucible as the foundation of the Sky-Scraper. An optional sensitivity check can instead apply that stronger reading: removing a Crucible brick also disables the Sky-Scraper bricks that depend on it. Report those results separately.

## Ratings

- **Maps cleanly:** the toy mechanism does substantially what the repo definition asks, at the level of observable function.
- **Rough proxy:** the toy mechanism tests a related function, but leaves out an important part of the meaning.
- **Can't model yet:** the definition requires experience or a capacity that this toy agent cannot honestly represent. These bricks would have inactive switches and no claimed finding.

Confidence is about the functional mapping. No brick rating means the agent has a conscious experience.

## The 20 bricks

### Crucible

**1. Persistent embodied physical form**
- **Meaning:** The system has one stable body that stays itself over time.
- **ON:** The agent's resources and reserve carry from step to step, including across a two-part life. The agent recognizes that its body persists, and its self drive takes its own remaining resources into account.
- **OFF:** Separate the agent's perception of its body from the body itself. Actual resources still change, because the world must remain consistent, but the agent treats its own resources and reserve as a fixed middle value. It can still pay for actions.
- **Confidence:** Rough proxy. A persistent resource account is only a simple stand-in for a body.
- **Depends on:** none.

**2. Minimal self (agency + ownership)**
- **Meaning:** The system feels that it did something and owns its actions.
- **ON:** The agent records which outcomes followed its own actions. If it helped and the partner reciprocated, that counts as a response to its own help. If it did nothing and the partner gave food anyway, that does not.
- **OFF:** The agent still sees outcomes, but it cannot tell whether they followed its own action or happened on their own. It updates both cases the same way.
- **Confidence:** Rough proxy. Tracking which events followed an action does not show a feeling of "I did that."
- **Depends on:** 1 (weakened, not removed, without it).

**3. Private/inner experiential self**
- **Meaning:** The system has private inner experiences that nobody else can directly see.
- **ON:** No mechanism. The switch stays inactive.
- **OFF:** No change. Report as not tested.
- **Confidence:** Can't model yet. A hidden internal variable would only hide information from an observer; it would not represent private experience.
- **Depends on:** none implemented.

**4. Real-time multi-sensory integration**
- **Meaning:** The system combines different senses smoothly in real time.
- **ON:** The partner's condition comes through two noisy channels, which can temporarily conflict. The agent combines both channels and trusts the one that has usually been reliable.
- **OFF:** The agent uses only one channel, chosen at random each step.
- **Confidence:** Rough proxy. Combining two noisy numbers is a simple version of combining senses.
- **Depends on:** none.

**5. Emotional ownership & valence**
- **Meaning:** The system has real feelings that guide its choices and cost something to have.
- **ON:** No mechanism claiming to be this brick. The sim15 self and bond drives remain as the existing decision rules and are not relabeled as feelings.
- **OFF:** No change. Report as not tested.
- **Confidence:** Can't model yet. The definition asks for genuine joy or pain. Adding another positive or negative score would partly duplicate the existing drives and would invite reading feelings into the model.
- **Depends on:** none implemented.

### Sky-Scraper

**6. Extended autobiographical memory**
- **Meaning:** The system remembers its own life story over long periods.
- **ON:** Each agent keeps an ordered record of its help, reciprocations and burns with each partner. Older major events remain available and can support the bond drive after the ordinary sim15 traces have decayed.
- **OFF:** The agent keeps only the sim15 short-term traces, which decay. To make the difference visible, add a delay of 12 uneventful steps between the history and the test, and repeat the standard immediate test.
- **Confidence:** Rough proxy. An ordered event log stores a life history, but it does not show remembering in the way a person does.
- **Depends on:** 2 (without brick 2, saved events are not marked as the agent's own actions).

**7. Narrative self**
- **Meaning:** The system can tell a coherent story about who it is.
- **ON:** The switch stays inactive in the main experiment.
- **OFF:** No change. Report as not tested.
- **Confidence:** Can't model yet. The definition is about telling a coherent story about who one is. Folding memory into a number would overlap heavily with bricks 6 and 10, which already track past events and a picture of the agent.
- **Depends on:** none implemented.

**8. Conceptual self (labels, roles)**
- **Meaning:** The system has stable labels for itself, such as a role.
- **ON:** After repeated help with one partner, the agent gives itself a discrete role label toward that partner: "helper," or "default" if not. A helper keeps a small bias toward helping that partner. The label changes only after repeated contrary events.
- **OFF:** No role labels.
- **Confidence:** Rough proxy. A discrete role flag is a label, not an understanding of who one is.
- **Depends on:** 6 (without it, labels use the short memory).

**9. Interpersonal/social self**
- **Meaning:** The system changes how it acts around different people.
- **ON:** Keep sim15's separate history for each partner, which is what lets the agent treat partners differently.
- **OFF:** Merge all partner histories into one shared average. The agent still remembers what happened overall, but not with whom.
- **Confidence:** Maps cleanly, as a functional test of treating different people differently.
- **Depends on:** none required. It uses brick 6 for longer memories.

**10. Self-image**
- **Meaning:** The system has a picture of what it is like.
- **ON:** The agent keeps an estimate of how often it helps and how often it refuses, based on its past actions. It adds a small pull toward acting like that estimate.
- **OFF:** No self-image and no pull toward past behavior.
- **Confidence:** Rough proxy. A running estimate of past behavior is not a full self-image.
- **Depends on:** 6 (without it, the estimate uses the short memory).

**11. Self-esteem**
- **Meaning:** The system protects its own worth even when doing so costs something.
- **ON:** The agent tracks repeated unfair treatment. After a partner burns it, the agent can pay a small extra cost to refuse that partner, even when refusing loses a possible small reward.
- **OFF:** Refusing never carries this extra option; the agent uses the ordinary two drives.
- **Confidence:** Rough proxy. Protecting oneself after bad treatment is not necessarily protecting one's sense of worth.
- **Depends on:** 10 (without it, the agent reacts only to the current partner's burns).

**12. Ideal self**
- **Meaning:** The system has goals for what it wants to become.
- **ON:** The agent has an evolvable target for how helpful it wants to be. If its self-image is below that target, the bond drive gets a small increase; if it is far above, the increase stops.
- **OFF:** No target and no adjustment.
- **Confidence:** Rough proxy. A numerical target captures striving toward a goal, but not wanting to become a different person.
- **Depends on:** 10 (without it, compare the target with the last 3 actions).

**13. Value/belief system**
- **Meaning:** The system has stable values that guide its choices.
- **ON:** The agent keeps an inherited, stable rule, such as favoring people who previously helped it. The rule applies across partners and stays the same within a life.
- **OFF:** The stable rule is removed. Learned partner memories remain, through bricks 6 and 9.
- **Confidence:** Rough proxy. One stable rule is a small piece of a system of values or beliefs.
- **Depends on:** none required.

**14. Temperament/personality consistency**
- **Meaning:** The system's personality is fairly stable over time.
- **ON:** The inherited drive biases and decision temperature stay fixed throughout a life.
- **OFF:** At each step, add random drift to the drive biases and decision temperature, with a limit so they do not run away. Use a separate random stream so other events stay comparable.
- **Confidence:** Maps cleanly, as a test of stable versus drifting traits. Turning it off introduces noise, so compare it with the noise control below.
- **Depends on:** none.

**15. Strengths/skills/abilities**
- **Meaning:** The system knows what it is good at.
- **ON:** Each agent is better at one of two kinds of help, for example giving food or guarding. It learns from results which kind works better for it, and chooses that kind when helping.
- **OFF:** The agent keeps its actual skills but chooses the kind of help at random.
- **Confidence:** Maps cleanly, as a functional test of knowing one's own skill. Its direct link to caring is expected to be weak.
- **Depends on:** 2 (without it, learning which of its own actions worked is slower).

**16. Life mission/purpose/goals**
- **Meaning:** The system has a sense of purpose.
- **ON:** The agent can hold one long-term goal across the whole life, such as keeping a particular partner well. It saves a little food now so it can help later, and this biases later choices.
- **OFF:** Decisions use only the current drives and memories.
- **Confidence:** Rough proxy. A long-term goal is not the same as having a sense of purpose.
- **Depends on:** 6 (without it, the goal uses the short memory).

**17. Metacognition & self-awareness**
- **Meaning:** The system can think about its own thinking.
- **ON:** The agent predicts its own choice before acting and tracks how often it surprises itself. If its recent choices are inconsistent, it makes its next decisions less random.
- **OFF:** No self-monitoring or adjustment.
- **Confidence:** Rough proxy. Monitoring its own predictions is a limited form of thinking about its thinking.
- **Depends on:** none required.

**18. Object & relational attachments**
- **Meaning:** The system forms deep, lasting bonds with particular people or things.
- **ON:** After a partner's positive history passes a threshold, form a lasting attachment to that partner. The attachment persists through separation and decays slowly; losing that partner also affects the agent for several steps.
- **OFF:** No lasting attachment. The agent can still use ordinary partner history.
- **Confidence:** Rough proxy. A lasting partner-specific weight resembles the behavior of attachment but does not show love.
- **Depends on:** 9 (without knowing which partner is which, an attachment cannot be tied to one person). This is the closest to a strict dependency: if 9 is off, brick 18 applies only to the merged average, and is marked as weakened.

**19. Existential self (mortality)**
- **Meaning:** The system understands and cares that it could end.
- **ON:** The agent knows an estimate of its own chance of ending and of its partner's chance of ending. This can change whether it saves resources, helps now, or returns later. Evolution decides the direction, because sim08 found that awareness of loss can lower care.
- **OFF:** The agent does not see either risk. The actual risks stay the same.
- **Confidence:** Rough proxy. Using a probability of ending does not show understanding death or caring about it.
- **Depends on:** 1 (without it, the risk estimate is less accurate because the agent does not track its own condition).

**20. Mirror/visual self-recognition**
- **Meaning:** The system can recognize itself in a mirror or reflection.
- **ON:** In an extra test, show two signals: one follows the agent's own actions, and one copies another agent. The agent recognizes itself by matching its actions to the signal, and uses that recognition to avoid spending help on a confusing signal.
- **OFF:** The agent does not match its actions to the signal and guesses which signal is itself.
- **Confidence:** Rough proxy. Recognizing the consequences of one's actions is functional self-recognition, not necessarily recognizing oneself visually.
- **Depends on:** 2.

## Summary of ratings

| Rating | Bricks | Count |
|---|---|---:|
| Maps cleanly | 9, 14, 15 | 3 |
| Rough proxy | 1, 2, 4, 6, 8, 10, 11, 12, 13, 16, 17, 18, 19, 20 | 14 |
| Can't model yet | 3, 5, 7 | 3 |

## World

Use **sim15's world** as the main world, because the caring signature exists there. Keep its populations, partner types, costs and fitness. Add only the small features needed by the new bricks, and keep the standard sim15 probes unchanged.

Optionally, check a small set in **sim16's kingdom world** afterward: the intact agent plus the single removals that mattered most, and a few pairs. Sim16 and sim17 did not reliably reproduce the sim15 signature, so first confirm that the intact agent shows it there. If it does not, do not interpret removals in that world as destroying the signature.

## Outcome measures

Report each signature separately, not only as one pass or fail.

1. **History effect.** In the standard probe, compare helping after shared history with helping a stranger, a co-resident only, and a partner that burned the agent. Repeat after the delayed test as a secondary measure.
2. **Chosen-neighbor preference.** The share choosing the history neighbor minus the share choosing the co-resident.
3. **Declining when self wins.** The difference between the decline rate when the self drive is stronger and the decline rate when the bond drive is stronger. If an ablated agent no longer has both groups, mark this measure as unreadable rather than passed or failed.

Proposed rule, to fix before running:
- History effect is present if shared minus stranger, shared minus co-resident, and shared minus burned are each at least **0.05**.
- Chosen-neighbor preference is present if the difference is at least **0.10**.
- Declining when self wins is present if the difference in decline rates is at least **0.15**.

These thresholds are proposals. The sim15 results were +0.151, +0.166 and +0.209 for the three history differences, and +0.293 for neighbor choice. Also report continuous changes from the intact agent on the same seed, because a signature can weaken without crossing a threshold.

Call a signature **lost** if the intact agent has it and the ablated agent fails it in at least 5 of 6 seeds. Call the caring signature lost only if at least two of the three are lost, and also list results for each signature. If the intact agent does not show the signature, stop and review the design.

Secondary measures: overall helping, survival or final resources, each brick's own diagnostic test, and the original and P98 PIF gates. The diagnostic tests check that each switch actually changes its mechanism.

For pairs, compare the pair with each single removal. Two bricks are redundant if neither single removal destroys a signature but removing both does.

## Controls

- **Intact agent:** all modeled bricks on.
- **Original sim15 agent:** checks that adding the bricks did not create or destroy the signature.
- **All modeled bricks off:** shows how much remains without the new mechanisms.
- **Bricks 1–5 only and bricks 6–20 only:** compares the two layers, with the unmodeled bricks still inactive.
- **Sham switch:** toggling an inactive switch must give exactly the same output.
- **Noise control:** add a small amount of unrelated noise to decisions, to see how much change happens without removing a meaningful mechanism.
- **Existing sim15 controls:** fixed-weight dual, coin-flip, proximity-follower, stubborn, and single-channel optimizer.
- **Score-only ablation:** do not confuse removing a mechanism with setting a brick's score to zero in PIF. Earlier checks found that zeroing Sky-Scraper scores did not change PIF bands.

## Run plan

1. **Build and pilot.** Run the intact agent and the original sim15 agent on 2 pilot seeds. Check that the intact agent shows all three signatures and that every active switch changes its own diagnostic behavior. Fix problems before the main run, and record any changes. Use different seeds for the main run if the pilot leads to changes.
2. **Evolve the intact agents.** Use 6 seeds, as in sim15.
3. **Main ablation: remove bricks after evolution.** Take the same evolved agents and switch bricks off at the beginning of a new test life, before the history forms. This matches the question of taking something away from an existing agent.
   - 1 intact configuration
   - 20 single removals
   - 190 pair removals
   - Total: 211 configurations × 6 seeds = **1,266** evaluations.
   - If the three unmodeled bricks stay inactive, there are 17 active bricks: 17 single removals and 136 pairs. Keep the other configurations only as sham checks, or skip them and mark them not tested.
4. **Follow-up: remove bricks before evolution.** For the 20 singles and about 10 of the most informative pairs, evolve again with the bricks already off. This tests whether the agent can grow up without them or compensate. Use 6 seeds: about 30 × 6 = **180** evolutionary runs.
5. **Optional cumulative removal.** To get closer to "how much can you take away," remove bricks one after another until nothing modeled remains. Use one order that removes the least important remaining brick each time, and 5 random orders. This is a separate, optional stage.
6. **Optional sim16 check.** Use 4 seeds for the intact agent and up to about 9 selected removals.

### Rough compute time

On 8 cores, a full sim15 run with 6 seeds took roughly 10 seconds to 2 minutes in earlier runs, depending on the machine. A sim16 kingdom run took about 40 seconds per seed.

- Main ablation after evolution: mostly probes. Allow about **5–20 minutes**.
- Follow-up with re-evolution: about 180 runs, roughly 30 times one 6-seed sim15 run. If the new agent is 2–5 times slower than sim15, allow about **10–60 minutes**.
- Optional cumulative removal: roughly **5–15 minutes**.
- Optional sim16 check: 10 configurations × 4 seeds = 40 kingdom runs, about **5–10 minutes** if 8 run in parallel.

Total for the required stages: roughly **15–80 minutes** of computing, plus time to build and check the agent. Measure the actual speed in the pilot and reduce the follow-up if needed.

Building, if Jarrod approves this design, would likely take longer than running it: roughly half a day to a day for the agent, checks and pilot.

## Decisions for Jarrod

- Is it acceptable to leave bricks 3, 5 and 7 unmodeled?
- Should removing a core brick leave dependent bricks weakened, as proposed, or disable them completely?
- Should the main experiment remove bricks after evolution, as proposed?
