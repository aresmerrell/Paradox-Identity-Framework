# Sim 13 — one meaningless binary signal

Originally run in the sandbox. Run from the repository root with `python3 simulations/sim13_signal.py`. Raw results are written to `simulations/output/sim13_output.json`. Built on sim12 inherited posts with police and revolt. 150 generations, 3 runs per condition.

Question: does one meaningless signal solve the first-mover revolt trap, or does it turn into cheap talk and spies?

## Design

Each step, before actions, an agent can send one binary signal. Neighbors are agents in the same kingdom whose plot is within 6 plots. Sending and responding are evolvable. The send decision sees the agent's own resources, partner need, injury, mortality risk, recent extortion, discontent, recent punishment, and the previous step's nearby farmer-signal and force-signal counts. Actions see the current nearby counts. Revolt can therefore depend on how many neighbors signaled, but no threshold is hard-coded. No meaning is assigned to the signal.

- **no_signal.** sim12 inherited both, same seeds. Run 0 matches sim12: tribute 0.00214 and protection difference -0.235.
- **public.** Farmers and forces send. Farmers and forces see nearby farmer signals and force signals. Cost 0.
- **private.** Farmers send. Farmers see nearby farmer signals. Forces do not send and do not see farmer signals. Police cannot use the signal as a target. Cost 0.
- **costly.** Same visibility as public, but sending costs 0.04 resources. This is the honest-signal test.

Police targeting has an evolvable weight on whether the candidate signaled this step, but only when forces can see farmer signals.

Balance parameters are the sim12 values: farmer power 0.45, force power 1.0, revolt injury 0.10, farmer death 0.06 on failure and 0.02 on success, force injury 0.10, large revolt at 6, police cost 0.02.

The calibration probe was rerun. Extortion minus raid force fitness was -0.223, against -0.203 in sim12. The parameters are the same. The probe differs because the genome now includes signal weights and an extra police-target gene, so the same seed draws different encounter weights, and encounters still happen under forced role actions.

## Judgment calls

- Neighbors are defined by plot distance, radius 6. That is a local channel, not the whole kingdom.
- Signals are sent and observed in the same step, before actions, so coordination within the step is possible.
- Cheap talk is the share of farmer signals whose sender does not revolt in that step. When revolt itself is rare, this share is high even if the signal means something else.
- "Police when signaled" is the share of police actions taken while nearby farmer signals were above 0.25. It is not normalized by how often that happened, so it is weak evidence of preemption.
- Private-channel police excess can still be nonzero by chance, because punishment can land on a signaler without the force seeing the signal.
- Mutual information is in bits, between the binary signal and recent extortion, and between the binary signal and revolting in the same step.
- The mutualism check is the sim12 rule: late tribute at least 0.08, late protection at least 0.05, and late revolt below 0.03.

## Late results, last 15 generations, mean of 3 runs

| Condition | Tribute | Protection | Revolt | Revolt size | Success | Trigger | Farmer signal | MI signal-extortion | MI signal-revolt | Cheap talk | Police signaler excess |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no signal | 0.009 | -0.154 | 0.003 | 1.06 | 0.068 | -0.002 | — | — | — | — | — |
| public | 0.010 | -0.217 | 0.002 | 1.01 | 0.054 | 0.005 | 0.454 | 0.045 | 0.001 | 0.998 | 0.035 |
| private | 0.013 | -0.283 | 0.007 | 1.19 | 0.115 | -0.002 | 0.416 | 0.002 | 0.000 | 0.992 | 0.003 |
| costly | 0.010 | 0.014 | 0.005 | 1.14 | 0.144 | -0.001 | 0.074 | 0.002 | 0.001 | 0.996 | 0.008 |

Trigger is revolt among recently extorted farmers minus revolt among others.

Public signals were common, about 45% of farmer choices late. They carried some information about extortion, late MI 0.045, but that is uneven: public runs were 0.106, 0.028, and 0.001. MI between the signal and revolting stayed about 0.001. Private signals did not pick up extortion information, MI 0.002. Costly signals became rare, farmer signal rate 0.074, and also carried almost no information about extortion or revolt.

Revolts did not become coordinated. Late revolt size stayed about 1, and success stayed low. Revolt did not start following extortion. Cheap talk was about 0.99 in every signal condition, mostly because revolt itself stayed near zero.

Police did not clearly punish signalers. Public late excess was +0.035, private +0.003, costly +0.008. That is small, and private excess is not evidence that forces used a signal they could not see.

Costly late protection was +0.014, the only non-negative average, but below the 0.05 bar, and tribute was 0.010. Per run, costly protection was +0.009, +0.075, and -0.042. No condition passed the mutualism check.

No replacement occurred in any run. Productivity late was 0.795 without signals, 0.878 public, 0.866 private, and 0.821 costly.

Public culture ratio was 1.35, above 1.25. The other ratios were 1.04, 0.98, and 0.84. Public kingdoms differed more from each other than runs differed, but replacement never happened, and this is not a cooperative-versus-predatory split tied to revolt.

## Bond checks and PIF

| Condition | Swap pass | Swap cost | Twin fraction | Persistence | Anticipatory |
|---|---:|---:|---:|---:|---:|
| no signal | 0.000 | -7.57 | 0.383 | 1.228 | 0.032 |
| public | 0.000 | 4.98 | 0.692 | 0.969 | -0.026 |
| private | 0.000 | 8.40 | 0.637 | 0.976 | -0.012 |
| costly | 0.000 | 5.60 | 0.500 | 0.973 | -0.013 |

Swap fails everywhere. Public twins, 0.692, are just under 0.70.

All 12 representative agents scored PATIENT on PIF 3.5 and 3.6 under the sim05 rubric. The target-specific check removed all 12.

Individually, PATIENT counts were 163, 233, 230, and 212 out of 240. The check removed every one of them.

## Reading

One meaningless signal did not solve the revolt trap. Public signals sometimes tracked extortion, but they did not predict revolt, and revolts stayed small and rare. Most signalers did not join, which fits cheap talk, with the caveat that joining was rare anyway. Forces did not clearly turn the signal into a spy hunt. Making the signal costly mostly stopped farmers from sending it, rather than making it honest and useful for coordination. Hiding farmer signals from forces did not produce coordination either.

The protection balance did not shift into mutualism. Costly signals were the closest on protection, and still missed the tribute bar.
