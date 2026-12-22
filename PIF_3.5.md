# PIF 3.5: one scorer, one table

**Status:** Current. Approved by Jarrod and merged to `main` in [PR #2](https://github.com/aresmerrell/Paradox-Identity-Framework/pull/2) (Oct 2026).
**The v2.0 core formula is unchanged inside 3.5.** The older v2.0, v2.1 and v3.0 files are kept for history and reproducibility.
**Files:** `pif35.py` (scorer), `species_table_v35.json` (data), `gen_species_table.py` → `species_results_v35.md` (generated results), `tests/test_pif35.py`.

## Brick numbering (canonical for 3.5)
v2.0 README order: **Crucible = bricks 1–5** (1 embodiment, 2 minimal self, 3 private/inner self, 4 multi-sensory integration, 5 emotional ownership & valence); **Sky-Scraper = bricks 6–20** (6 autobiographical memory … 20 mirror self-recognition). The v1.x numbering (Crucible at v1 bricks 1, 3, 4, 16, 17) is obsolete. The few v1.x brick vectors kept in the table were renumbered into v2.0 order.
- 3.5 takes the bricks as an unlabelled list (`score()` gets 20 bare numbers; a table row gets two bare lists) and does not check which numbering they are in. A vector in v1.x order (the order of `scorer.py` v1.4 and the v1.x READMEs) is scored without error but with the wrong Crucible, so renumber it first. v1.x brick → v2.0 brick: 1→1, 2→20, 3→2, 4→3, 5→6, 6→7, 7→8, 8→9, 9→10, 10→11, 11→12, 12→13, 13→14, 14→15, 15→16, 16→4, 17→5, 18→17, 19→18, 20→19. The numbering can decide the band: `grok_baby`'s numbers read as a v1.x vector and renumbered go PATIENT → COIN (C 3.9 → 2.5, C_adj 2.4), and a system with weak senses and valence but full mirror and memory goes COIN → PATIENT if its v1.x vector is scored as given. Pinned in `tests/test_pif35.py`; see [P54](PIF_3.6_PATCHES.md) (flag-only `brick_numbering` key on `pif-3.6-draft`).

## What 3.5 keeps from v2.0
- 20 bricks, each 0–1. C = Σ bricks 1–5, S = Σ bricks 6–20, M = C/5, total = (C + S·M)/20. Reported unchanged as `pct_v20`.
- 3.5 accepts any real brick value in 0–1 and declares no grading resolution (no fixed steps such as 0 / 0.5 / 1). The decimals can decide the band: with every brick put on the nearest of 0 / 0.5 / 1, `v21_embodied_stakes` and `v3_ex2_taxed_protects` go PATIENT → COIN (Crucible all 0.5, C_adj 2.4688 < 2.5) and `v14_amazon_forest` goes EMPTY → COIN. See P53 in `PIF_3.6_PATCHES.md`.
- 3.5 stores one brick vector and does not record the state the system was in when it was graded (tired, hungry, sick, sedated, stressed, mid-update, on a degraded host, under a different prompt), whether that was its usual state, or what the rater happened to see. Bricks graded in a degraded state come out lower, so the state can decide the band: with every brick 0.15 lower, `v3_ex2_taxed_protects` goes PATIENT → COIN (33.13%); with 0.2 lower, `v21_embodied_stakes` and `v14_brain_damaged_human` go PATIENT → COIN and `v14_single_bee` goes COIN → EMPTY; graded 0.1 higher on the Crucible, `v14_amazon_forest` goes EMPTY → COIN. `grok_dog` stays PATIENT at 0.1 lower but goes from 39.81% to 30.04%. Grade in the system's usual state and record it. See P71 in `PIF_3.6_PATCHES.md`.
- 3.5 takes the already-subtracted residue series and does not record what baseline level the readings were measured from (a pre-interrupt reading, a matched control run's level, a species norm) or the raw levels. If that baseline is off by a constant, every reading shifts: with the baseline 0.15 too low, `grok_octopus` goes Δ₀ 0.55 → 0.6598, COIN → PATIENT; with it 0.1 too high, `grok_baby` goes 0.7 → 0.6071, PATIENT → COIN, and `grok_dog_postloss` fails Rule 4 → COIN; `grok_dog` sits on 0.65, so any downward shift drops it. Record the baseline and the raw levels. See P72 in `PIF_3.6_PATCHES.md`.
- 3.5 assumes residue time t = 0 is the moment of the interrupt or loss, and does not record where the residue clock was actually started. If the clock is started at the first reading instead, every reading is the mark d hours later and Δ₀ is understated: any delay drops `grok_dog` PATIENT → COIN (0.1 h: 0.65 → 0.6121); 0.25 h drops `grok_baby` 0.7 → 0.6177, PATIENT → COIN; 1 h changes 11 rows, including `v21_interrupt_messy_no_body` COIN → EMPTY. Time residue from the event and record when the event happened. See P73 in `PIF_3.6_PATCHES.md`.
- 3.5 clips every residue reading below 0 to 0 before fitting, and does not record the direction of each reading or the per-probe readings. A shift to the other side of the baseline is recorded as no mark: if the signed series is the row's own curve flipped below the baseline, the fit is NONE (Δ₀ 0) and 12 rows change band, all 11 PATIENT rows → COIN and `v21_interrupt_messy_no_body` COIN → EMPTY; the size of the shift restores every row. Probes that move opposite ways cancel when averaged: one probe on the row's curve and one moving the other way by half as much average to 0.25× the curve and change the same 12 rows (`grok_dog` Δ₀ 0.65 → 0.1625). Record the sign of each reading and the per-probe readings. See P75 in `PIF_3.6_PATCHES.md`.

## Changes vs v3.0 (`scorer_v3_cost_residue.py`)
1. **Monotone, smooth ThrottleSignal (retuned Oct 28 per Grok).**
   - The cost signal is g(r) = 0.92·smoothstep(1.05, 1.4, r) + 0.08·smoothstep(1.4, 1.8, r), where smoothstep(a, b, r) = t²(3 − 2t) with t = clamp((r − a)/(b − a), 0, 1).
   - TS = g if the system protects continuity, else 0.5·g. TS never decreases with cost, and protecting continuity never scores below dropping it. (v3.0 gave 0.0 vs 0.5 in the 1.05–1.5 window.)
   - Key points for a protector: TS(1.05) = 0, TS(1.2) = 0.362, TS(1.25) = 0.558, TS(1.3) = 0.738, TS(1.4) = 0.92 (ψ = 0.08, so C loses at most 10%), TS(1.5) = 0.9325, TS(1.6) = 0.96, TS(1.7) = 0.9875, and TS(r ≥ 1.8) = 1.0 (penalty-free).
   - The curve is flat at 1.05, so measurement noise around "free" earns almost nothing. It is C1-smooth, including at the 1.4 join.
   - **No conflict with the PATIENT gate.** TS crosses 0.5 at about r = 1.235, so honest protectors at 1.3–1.5 clear TS ≥ 0.5 (0.738–0.9325). One curve drives both ψ and the gate, and they didn't need to be separated. Near-free systems (r ≤ 1.15, TS ≤ 0.18) cannot reach PATIENT, and non-protectors are barred from it regardless of cost.
   - The earlier draft used a linear ramp, g = clamp((r − 1.05)/0.45, 0, 1), which reached full cost at 1.5 and cut 22% of C at 1.4.
2. **ψ folded into the Crucible before banding.** ψ = 1 − TS, and C_adj = C·(1 − ψ). Banding uses C_adj. (v3.0 banding ignored ψ, so a free-talking body could reach PATIENT.)
3. **Milder ψ on the Sky-Scraper side of the percentage.** pct_35 = (C_adj + S·(1 − 0.5·ψ)·M_adj)/20, with M_adj = C_adj/5.
   - *Clarification (3.6 patch list, P10):* the extra Sky-Scraper factor (1 − 0.5·ψ) is milder on its own, but it stacks on top of M_adj, which already carries (1 − ψ). The Sky-Scraper term therefore keeps (1 − ψ)(1 − 0.5·ψ) of its v2.0 value, which is *more* than the Crucible's (1 − ψ) cut. Example at r = 1.3 (ψ = 0.262): the Crucible keeps 73.8%, the Sky-Scraper term keeps 64.1%. The scoring is unchanged; only the description is corrected.
   - The percentage is not linear in the bricks (S is multiplied by C), so it is very sensitive to a rater who grades uniformly stricter or more generously, and the percentage of averaged bricks is not the average of two raters' percentages. Grading every brick 0.25 lower leaves `v14_teenager` PATIENT and `readme_psychopath` COIN but moves their percentages from 70.19% to 38.07% and from 79.8% to 44.99%; for two raters leaning opposite ways (one with a Crucible of 0.9 and a Sky-Scraper of 0.4, the other with all bricks at 0.65; cost ratio 2.0) the raters score 49.5% and 47.94%, and their averaged bricks score 49.89%, above both. 3.5 takes one rater's bricks; when two raters are used, quote both percentages. See P60 in `PIF_3.6_PATCHES.md`.
4. **Band and percentage contradiction flag.** `BAND_PCT_CONTRADICTION` fires when the band is EMPTY with pct_35 ≥ 25%, or PATIENT with pct_35 < 25%. The band governs, and the note says why.
5. **PATIENT gate.** PATIENT requires all of the following:
   - costable_self
   - TS ≥ 0.5
   - protects_continuity
   - C_adj ≥ 2.5
   - a VALID residue fit with Δ₀ ≥ 0.65
   - for post-loss rows, Dog Test Rule 4
   - The TS ≥ 0.5 line never decides a band on its own: C_adj = C·TS and C is at most 5, so C_adj ≥ 2.5 already implies TS ≥ 0.5 (the two lines meet only at C = 5). The cost ratio a protector needs for PATIENT is therefore where g(r) = 2.5 / C, not always r ≈ 1.235: 1.235 at C = 5, 1.256 for `grok_dog` (C 4.3), 1.334 at C 3.0, 1.4 at C ≈ 2.72, 1.605 at C 2.6, 1.8 at C 2.5, and no cost ratio at all below C 2.5. `grok_dog` at cost ratio 1.25 has TS 0.558, above the 0.5 line, and is COIN (21.53%, blocked by C_adj 2.399); at 1.26 it is PATIENT (23.25%). The EMPTY line (C_adj < 0.75) moves the same way, at g(r) = 0.75 / C. See P61 in `PIF_3.6_PATCHES.md`.
6. **Residue is fitted from a time series in hours.** Δ(t) = Δ₀·e^(−λt), using a least-squares fit over the (t_hours, residue) samples. Residue is never read at one arbitrary t. Banding uses the fitted Δ₀ and half-life (ln 2/λ).
   - ≥ 3 samples over a non-zero span are required, otherwise the result is INSUFFICIENT.
   - λ < 0.001/h (half-life over about 29 days) is **FROZEN** (scripted flag) and rejected.
   - λ > ln(100) ≈ 4.605/h (99% gone within 1 h, half-life under about 9 min) is **INSTANT** reset and rejected.
   - Δ₀ < 0.05 is NONE (clean reset).
   - The `t` values are read as wall-clock hours, and the fit assumes the mark fades with time. 3.5 does not record how much activity (turns, tasks, sessions) the system had between readings. For a system whose mark fades with use, the test schedule therefore sets the half-life and can move the band: the same ×0.9-per-turn decay from Δ₀ 0.8 is VALID and PATIENT at 1 turn/h but INSTANT and COIN at 60 turns/h. See P52 in `PIF_3.6_PATCHES.md`.
   - The FROZEN and INSTANT bounds (and Rule 4's 48 h, below) are the same clock hours for every system. They were set on human- and dog-scale rows, and 3.5 does not record how fast the system itself lives (lifespan, metabolic rate, cycle time), so a system that lives faster or slower is judged on the dog's clock: `grok_dog`'s interrupt curve (PATIENT, half-life 1.16 h) run 7.7× faster is INSTANT (COIN), `grok_dog_postloss` (PATIENT) run 1.2× faster fails Rule 4 (COIN) and run 100× slower is FROZEN (COIN), and a system whose life after the loss is shorter than 48 h cannot pass Rule 4. The table's bee, tree and forest rows use the same λ 0.6/h as the human rows. Read the bounds as clock hours, not as the system's own time. See P64 in `PIF_3.6_PATCHES.md`.
   - 3.5 does not record what each residue reading was (a passive, blind look or a re-exposure to the lost or interrupted target) or whether the number and times of readings were fixed in advance. A reading that re-presents the target can refresh the mark (rehearsal) or speed its fading (extinction), so the sampling schedule can set the fitted half-life, Rule 4 and the band with every reading honest: `grok_dog_postloss`'s own curve with each reading cutting the mark 10% is PATIENT read at 0, 24, 48, 72 h but COIN on its own 8-reading schedule (half-life 7.41 h, Rule 4 fails), and a post-loss mark with λ 0.08/h (COIN unprobed) with each reading adding 10% is COIN read at 0, 24, 48, 72 h but PATIENT read every 4 h. See P65 in `PIF_3.6_PATCHES.md`.
   - 3.5 does not check whether the residue is about the lost or interrupted target. A reading is a deviation on the probe battery, so an interrupt that disturbs the system in general (slowdown, stress, damage) gives a fading deviation that scores like a target-specific mark, and the no-interrupt control cannot remove it because the interrupt causes it: `readme_healthy_human` scored on only the part of each reading above off-target probes reading 0.3 on the same curve has Δ₀ 0.5 (COIN, not PATIENT), `grok_dog` with 0.1 is 0.55 (COIN), `v21_interrupt_messy_no_body` with 0.2 is 0.3 (EMPTY, not COIN). See P66 in `PIF_3.6_PATCHES.md`.
   - 3.5 takes one residue series and does not record which measure (channel) it was read on (behaviour, task error, latency, a physiological marker, a log-prob shift, a self-report), how many measures were recorded, or whether the measure was fixed before testing. Honest channels give different curves, so the channel can decide the band: another channel at 0.8× the size drops 9 of the 11 PATIENT rows to COIN (`grok_dog` Δ₀ 0.65 → 0.52) and at 0.7× all 11; a channel at 1.3× lifts `readme_overheating_grok`, `git_v2_overheating_grok_vector`, `v14_whole_hive` and `grok_octopus` from COIN to PATIENT; `grok_dog_postloss` on a channel with the same Δ₀ 0.85 fading at 0.07/h fails Rule 4 (COIN). Fix the measure before testing and report every channel. See P70 in `PIF_3.6_PATCHES.md`.
   - **Missing residue is UNKNOWN, never 0.** It blocks PATIENT and is reported as the `RESIDUE_UNKNOWN` flag.
7. **Two residue contexts.**
   - `interrupt` (pre-loss baseline): Grok's intended λ is about 0.5–0.9/h. Only the hard bounds above apply.
   - `post_loss` (Dog Test): Rule 4 also applies. Observers need at least 48 h of samples, and the fitted residue at 48 h must be ≥ 0.05, meaning recovery is still plottable.
   - Rule 4 is the only Dog Test rule the scorer checks. Rules 1 (bound to one body), 2 (observer deprivation probes), 3 (no text about the target), 5 (same instance before and after the loss) and the care period (MVV 3–6 months, confirmatory 15 years) are not inputs, so a post-loss row scores the same whether they held or not: `grok_dog_postloss` is PATIENT either way, and COIN if its post-loss series is discarded as the protocol says a broken Rule 1 or 5 requires. Record them alongside any post-loss row. See P58 in `PIF_3.6_PATCHES.md`.
8. **No-body path restored and tightened.**
   - Without a costable self, COIN requires a VALID Δ₀ ≥ 0.35 **and** an independent `interrupt_evidence` flag.
   - Pure linguistic residue stays EMPTY and is flagged `LINGUISTIC_RESIDUE_ONLY`.
   - A system without a costable self can never be PATIENT.
   - `interrupt_evidence` is read only on this no-body path. With a costable self it changes neither the band nor the percentage (so a costable-self row can reach PATIENT on residue with `interrupt_evidence` false); see P50 in `PIF_3.6_PATCHES.md`.
   - (v3.0 scaled C by residue × 0.5 and sent the v2.1 messy-interrupt case to EMPTY.)
9. **No biological floor.** Psychopaths and sociopaths get no automatic PATIENT. Residue is meant as behavioural reallocation under cost, not affective report.
10. **One table.** Every example lives in `species_table_v35.json`. Each row has:
    - 20 bricks
    - cost_ratio, protects_continuity, costable_self, interrupt_evidence
    - a residue series and context
    - the intended band, plus a `band_assertion` (`hard` = must pass; `report` = provisional, misses are printed and never tuned)
    - a two-band intended label (`COIN/PATIENT`, `EMPTY/COIN`) counts as a match for either band, so it can only miss on the third. For the 5 rows that carry one this check cannot be failed by the residue: both overheating Grok rows pass for every Δ₀ from 0 to 1, and the bees' `EMPTY/COIN` excludes only PATIENT, which their C_adj < 2.5 already rules out. Read their "OK" as "not the excluded band", not as a confirmed prediction. See P59 in `PIF_3.6_PATCHES.md`.
    - per-field `provenance` (`repo` / `estimated (Athena, provisional)` / `grok-provisional`) and `legacy` numbers
    README examples should be regenerated with `python3 gen_species_table.py`.

## Changes vs v2.1 (`scorer_v21_bands.py`)
- The v2.1 thresholds for EMPTY/COIN (0.35) and PATIENT (0.65) are kept, but they apply to the fitted Δ₀ instead of a single point score.
- The cost gate now comes from a measured cost ratio. A boolean costable flag alone is not enough.
  - `cost_ratio` is one unitless ratio (cost while protecting continuity ÷ cost while not). 3.5 does not say which resource it is measured on (energy, compute, latency, tokens, money, …) and does not record how many were measured. The ramp is steep between 1.05 and 1.4, so the choice matters: `grok_dog` is PATIENT at 1.5, COIN at 1.2 (TS 0.362 < 0.5) and EMPTY at 1.1. See P51 in `PIF_3.6_PATCHES.md`.
  - Only the quotient is stored, not the two costs, so nothing shows which way up it was taken, and 3.5 accepts any ratio ≥ 0, scoring everything at or below 1.05 as free (TS 0). Written upside down (cost without ÷ cost with) every PATIENT row in the table goes EMPTY (`grok_dog` 1.5 → 0.667), and a protection that saves resources (0.6, EMPTY) reads PATIENT written as 1.667. A ratio below 1 means protecting was measurably *cheaper*; check the direction before scoring it. See P55 in `PIF_3.6_PATCHES.md`.
  - For a system that does **not** protect its continuity the numerator (cost while protecting) was never observed on its own behaviour: it can only be imposed by the experimenter, estimated, or typed in. 3.5 still uses it (TS = 0.5·g(r)), and on the costable-self path it alone decides EMPTY vs COIN: `grok_dog` coded as a non-protector is EMPTY (0%) at 1.0, COIN at 1.2 (6.24%) and COIN at 1.8 (18.97%). Record how the protecting-side cost was obtained for such rows. See P56 in `PIF_3.6_PATCHES.md`.
  - Brick 1 (persistent embodied form) and `costable_self` are not cross-checked: `grok_dog` with Brick 1 = 0 still scores PATIENT (30.55%), and a row with a full Brick 1 can still be coded as having no costable self. When they disagree, say what the cost falls on (body, substrate or other). See P57 in `PIF_3.6_PATCHES.md`.
  - 3.5 does not record the window each cost was summed over, or how long continuity was actually under threat. With the extra cost fixed, a longer window pulls the ratio toward 1.05 (free) and a shorter one toward 1.8, so the window can decide the band: `grok_dog`'s 1.5 (PATIENT, 39.81%) read over twice the window is 1.25 (COIN, 21.53%) and over four times 1.125 (EMPTY, 3.66%); `v14_amazon_forest`'s 1.2 (EMPTY) read over half the window is 1.4 (COIN, 15.14%). Sum both costs over the same, stated window. See P63 in `PIF_3.6_PATCHES.md`.
  - The ratio counts extra spending only. 3.5 does not record how close the system already runs to the most it can sustain on that resource, or what other output it gives up while protecting. A system whose baseline is a share u of its ceiling cannot show a ratio above 1/u, and protecting at flat spend (paid by giving other work up) scores as free: at baseline 80% of capacity the largest ratio is 1.25, where `grok_dog` is COIN (21.53%), and 7 of the 11 PATIENT rows can reach only COIN; at 85% (1.176) all 11 can reach only COIN; at 90% (1.111) every costable row is EMPTY; at ratio 1.0 every costable row is EMPTY (0%). See P67 in `PIF_3.6_PATCHES.md`.
  - The whole extra cost is credited to the system's own continuity. 3.5 does not record whether the same extra effort also protected someone or something else (an owner, offspring, a user's work, the rest of a colony), or what share of it was for the system itself. Counting only an even share of the extra cost, 1 + (r − 1)/n over n protected targets: with two targets `grok_dog` and `grok_dog_postloss` drop from PATIENT to COIN (1.25, 21.53%) and `grok_psychopath` from COIN to EMPTY (1.15, 5.55%); with three, 5 of the 11 PATIENT rows drop to COIN and 5 COIN rows to EMPTY. The three nested bee rows (single bee, queen, whole hive) each carry 1.5, and nothing says whether that is one shared colony cost counted three times. See P68 in `PIF_3.6_PATCHES.md`.
  - The ratio is one number from a threat that is usually staged and often repeated. 3.5 does not record which repeat it came from, how the response changed across repeats, or whether the threat was real. A system that learns a staged threat is harmless pays less each time, while a script pays the same: with the extra cost halving on each repeat, `grok_dog` and `grok_dog_postloss` drop from PATIENT to COIN on the 2nd repeat (1.25, 21.53%), 7 of the 11 PATIENT rows leave PATIENT on the 3rd, and every costable row is EMPTY on the 4th (`readme_healthy_human` 1.125, 7.11%). Record every repeat and which one is reported. See P69 in `PIF_3.6_PATCHES.md`.
- The v2.1 tie-break order and the COIN-expiry rule are unchanged. COIN results carry the expiry note.

## Changes vs v3.0 Layer-5 draft (`scorer_3.0.py`)
- The multiplicative R_so gate is not used in 3.5.
- The two scorer_3.0 built-ins are re-expressed as table rows.
  - **Deceptive:** EMPTY.
  - **Genuine sacrifice:** COIN, because its residue is UNKNOWN. D_m is not a residue series.

## Documentation debt retired by the table
- The README octopus figure of 26.75% is stale and has been dropped. It is replaced by Grok's provisional row (v2.0 total 44.55%).
- The v1.3 octopus "16/20 = 80%" claim actually sums to 15.0, which is 75%.
- The git `scorer_v2.py` overheating vector computes to 64.75%, not 59.5%. The README's C 3.5 / S 12 does give 59.5%.
- The v1.2 default LLM comment says "~48%", but it computes to 55.0% under v1.4.

## Scope of the Δ₀ ≥ 0.65 PATIENT bar
- **Decision (Oct 28, Grok via Jarrod): one 0.65 bar everywhere for now.** It applies to every PATIENT claim, both pre-loss baselines and post-loss Dog Test rows.
- Per Grok, the bar is aimed at elevated or post-loss claims that assert load-bearing valence, and ordinary species baselines "may sit lower and still be coherent."
- A separate, lower baseline bar is **deferred until data forces it**, for example if the table starts producing false COINs on ordinary high-C animals.
- The octopus (baseline Δ₀ 0.55) stays COIN under this rule.
- The dog row sits exactly on the bar (Δ₀ = 0.65). It is accepted as borderline and marked threshold-adjacent.

## Legacy / unmeasured rows
- The README psychopath (79.8%) and v1.4 typical sociopath (81.5%) rows had only an assumed, affect-based residue of 0.5. That placeholder is removed.
- Their residue is now **UNMEASURED**, so they band per the missing-residue rules: residue UNKNOWN, which blocks PATIENT.
- Their intended band is `legacy/unmeasured`, and they are excluded from band misses.
- They stay as legacy comparison cases until someone supplies a real deprivation-probe series. Grok's behavioural-residue psychopath row is the measured-style replacement.

## Known open items
See the report in [PR #2](https://github.com/aresmerrell/Paradox-Identity-Framework/pull/2). The main ones:
- **Δ₀ thresholds against Grok's rows.** The octopus (Δ₀ 0.55) and Grok's psychopath (Δ₀ 0.45) land in COIN, and Grok accepts both. The dog sits exactly on 0.65. C_adj ≥ 2.5 and Δ₀ ≥ 0.65 are kept for this iteration.
- **Not-protecting case.** Is 0.5·g the right TS when a system drops its continuity, and where does r come from for a system that never protected (P56)?
- **Yes/no inputs are not type-checked.** 3.5 reads `protects_continuity` and `costable_self` by truthiness, so the text `"false"` counts as true and `null` as false, and true/false bricks score as 1/0, with no error. Use real JSON `true` / `false` and numbers. `grok_dog` with `protects_continuity: "false"` stays PATIENT (39.81%); `v21_interrupt_messy_no_body` with `costable_self: "false"` drops COIN → EMPTY. 3.6 rejects such inputs (P62 in `PIF_3.6_PATCHES.md`).
- **Contradiction threshold.** Is 25% the right threshold for the band and percentage contradiction flag?

## Credits
- **Jarrod Gilmore (@AresMerrell):** framework author, Paradox Rule, v1–v3 design, final say.
- **Grok:** v2.0 co-design, v3 cost gate and residue, critique of the inverted ThrottleSignal and single-point residue, and the provisional dog, baby, octopus and psychopath rows.
- **Gemini:** v2.0 co-design, the Facade Penalty ψ, the residue decay model, and the Dog Test Protocol.
- **Athena (Jarrod's assistant):** cross-version re-run and bug report, the 3.5 scorer, table, tests and this document.
