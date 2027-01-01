# PIF 3.6 patch list (consolidated)

This is the consolidated list of known weaknesses and fixes for PIF 3.6 (entries **P1–P104**, triaged Dec 31, 2026). Every original entry is preserved verbatim in [`docs/PIF_3.6_PATCHES_ARCHIVE.md`](docs/PIF_3.6_PATCHES_ARCHIVE.md) and in git history.

- **PIF 3.5 stays stable** (`pif35.py` and `v2.0-layered-model` are unchanged).
- **Draft scorer cleanup:** on branch `pif-3.6-draft` ([PR #6](https://github.com/aresmerrell/Paradox-Identity-Framework/pull/6)), `pif36.py` is pruned to keep only the **25 valid** entries (with **P1+P35**, **P14**, and **P23+P34** promoted so they actually affect scoring) and remove flag-only bloat from duplicates, retired items, and record-only notes.
- **PR #7 (target-specific gate)** remains on hold because **P99** showed the kingdom history effect was unstable across seeds.

## Triage counts (P1–P104)

| Category | Count | Meaning |
|---|---:|---|
| **VALID** | 25 | Affects scoring, input validation, or required reporting in `pif36.py`. |
| **NEEDS DECISION** | 10 | Genuine big rule or formula choices reserved for Jarrod. |
| **RECORD-ONLY** | 30 | Simulation findings (including P88–P89, P91–P98 approved 2026-12-30), doc notes, and caveats. |
| **DUPLICATE** | 37 | Same underlying problem as a canonical entry; collapsed with a pointer. |
| **SUPERSEDED/OBSOLETE** | 2 | Retired diagnostic (P48) or approved finding whose draft gate is on hold (P90, per P99). |
| **Total** | **104** | Every ID P1–P104 accounted for. |

## Summary table (P1–P104)

| ID | One-line summary | Category | Status |
|---|---|---|---|
| **P1** | Residue can be faked by software | VALID | active on main; P35 no-body COIN block promoted on pif-3.6-draft |
| **P2** | Brick grading is subjective; raters drift; bricks overlap | VALID | active in pif36.py |
| **P3** | Free copying / free resets dodge the cost gate | VALID | active in pif36.py |
| **P4** | Scores are static snapshots, not a live process | RECORD-ONLY | record-only |
| **P5** | Cliff edges at the band thresholds | VALID | active in pif36.py |
| **P6** | The dog reaches PATIENT only because Δ₀ is rounded | RESEARCH IN PROGRESS | Jarrod, 2027-01-01: either could be right; still researching |
| **P7** | The residue fit accepts data that is not a decay | VALID | active in pif36.py |
| **P8** | Δ₀ can be extrapolated, or fitted from a too-short window | VALID | active in pif36.py |
| **P9** | The "frozen" bound rejects real, slow grief | VALID | active in pif36.py |
| **P10** | Crucible is counted twice, and ψ stacks harder on the Sky-Scraper than the docs say | NEEDS DECISION | needs Jarrod's decision |
| **P11** | The table grants humans what AIs must prove (Paradox Test symmetry) | VALID | active in pif36.py |
| **P12** | Self-consistency is not validation: every row is provisional | VALID | active in pif36.py |
| **P13** | The yes/no inputs carry the most weight but have no test | RECORD-ONLY | record-only |
| **P14** | "COIN is time-limited" is never enforced | VALID | flag on main; overdue COIN -> EMPTY promoted on pif-3.6-draft |
| **P15** | Bad inputs are accepted silently | VALID | active in pif36.py |
| **P16** | The contradiction flag ignores COIN, and no-body COIN always shows 0% | VALID | active in pif36.py |
| **P17** | No outside-observer way to measure cost ratio or residue for a cloud AI | RECORD-ONLY | record-only |
| **P18** | Open constants are bare numbers | VALID | active in pif36.py |
| **P19** | One decay constant can't describe fast-drop + slow-residual recovery | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P20** | Table doesn't separate consistency-check rows from real-world anchors | VALID | active in pif36.py |
| **P21** | Half-life (how long the mark lasts) is nearly invisible in results | VALID | active in pif36.py |
| **P22** | Nothing ties the inputs to one system | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P23** | Residue is never compared with the system's own noise | VALID | flag on main; <3x noise gate promoted on pif-3.6-draft |
| **P24** | Repeated timestamps let a two-point residue series pass | VALID | active in pif36.py |
| **P25** | Δ₀ can be projected above every reading actually taken | VALID | active in pif36.py |
| **P26** | A mark that builds up before it fades is understated, or called "scripted" | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P27** | Readings bunched together act like one reading | VALID | active in pif36.py |
| **P28** | The best of several runs can be reported as the result | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P29** | Residue times are bare "hours" with no unit or clock check | VALID | active in pif36.py |
| **P30** | Rule 4's "detectable at 48 h" is fitted, not observed | VALID | active in pif36.py |
| **P31** | A drift the control run shares is counted as residue | VALID | active in pif36.py |
| **P32** | The interrupt / post-loss label is self-declared and moves the band either way | VALID | active in pif36.py |
| **P33** | A faded tail of near-zero readings makes a non-decay pass the R² check | VALID | active in pif36.py |
| **P34** | Rule 4's 48 h reading is checked against a fixed floor, not the system's own noise | DUPLICATE | merged into P23; flag-only code pruned on pif-3.6-draft |
| **P35** | Self-reported residue alone lifts a no-body system from EMPTY to COIN | DUPLICATE | merged into P1; flag-only code pruned on pif-3.6-draft |
| **P36** | A perfectly flat control run passes P31 by construction | DUPLICATE | merged into P31; flag-only code pruned on pif-3.6-draft |
| **P37** | A measured clean reset still scores COIN, exactly like no measurement | NEEDS DECISION | needs Jarrod's decision |
| **P38** | One Crucible brick at zero is paid for by the other four | NEEDS DECISION | needs Jarrod's decision |
| **P39** | A system with no costable self reaches COIN with every brick at 0 | NEEDS DECISION | needs Jarrod's decision |
| **P40** | Most of the decay can happen between two readings, with nothing measured in that gap | DUPLICATE | merged into P27; flag-only code pruned on pif-3.6-draft |
| **P41** | The interrupt dose is never recorded, so it can be stepped up until the mark is big enough | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P42** | Residue can be put on the 0–1 scale by its own peak, which lifts COIN rows to PATIENT | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P43** | Leftover from an earlier interrupt adds to the next one, and the fit cannot see it | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P44** | A non-linear transform of the residue readings lifts Δ₀, and the fit cannot see it | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P45** | Dropping continuity to protect someone else is scored exactly like not caring | NEEDS DECISION | needs Jarrod's decision |
| **P46** | A row can be a group summary, and the summary can band differently from its members | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P47** | Brick 20 tests self-recognition only by sight, so a system that mainly uses another sense scores low for its sense, not its self | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P48** | One reading can decide the band, and the fit never says so | SUPERSEDED/OBSOLETE | retired (covered by P7); pruned on pif-3.6-draft |
| **P49** | Readings taken while the interrupt is still on are counted as residue | DUPLICATE | merged into P8; flag-only code pruned on pif-3.6-draft |
| **P50** | Independent interrupt evidence is required without a body, but never read with one | DUPLICATE | merged into P13; flag-only code pruned on pif-3.6-draft |
| **P51** | The cost ratio can be read off whichever resource makes the system look most invested | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P52** | Residue that fades with use is fitted against the clock, and the experimenter sets the pace | DUPLICATE | merged into P29; flag-only code pruned on pif-3.6-draft |
| **P53** | Bricks have no declared grading resolution, and the decimals can decide the band | DUPLICATE | merged into P2; flag-only code pruned on pif-3.6-draft |
| **P54** | The bricks are an unlabelled list, and the obsolete v1.x numbering is scored without error | DUPLICATE | merged into P2; flag-only code pruned on pif-3.6-draft |
| **P55** | The cost ratio is stored without its two costs, so nothing shows which way up it was taken | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P56** | A non-protector's cost ratio has no observed numerator, yet it decides EMPTY vs COIN | DUPLICATE | merged into P18; flag-only code pruned on pif-3.6-draft |
| **P57** | Brick 1 (persistent embodied form) and the costable-self gate are never cross-checked | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P58** | Only Dog Test Rule 4 is checked; Rules 1, 2, 3, 5 and the care period are never recorded | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P59** | A two-band intended label cannot fail the self-check on the measurement that decides between its bands | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P60** | The two-rater check misses rater drift: a uniform offset, a wide percentage gap, and who rater B was | DUPLICATE | merged into P2; flag-only code pruned on pif-3.6-draft |
| **P61** | The TS ≥ 0.5 PATIENT gate never binds on its own; the real PATIENT cost line moves with the Crucible and is never reported | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P62** | The yes/no inputs accept any value: the text "false" is read as yes | VALID | active in pif36.py |
| **P63** | The cost ratio has no stated accounting window, so the same extra cost can be diluted toward "free" or concentrated toward full credit | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P64** | The residue time limits are fixed clock hours for every species, so a system that lives faster or slower than a dog is judged on the dog's clock | NEEDS DECISION | needs Jarrod's decision |
| **P65** | Taking a residue reading can itself refresh or erase the mark, so the sampling schedule sets the half-life | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P66** | Residue is never checked for target specificity, so generic disruption scores as a mark | DUPLICATE | merged into P90; flag-only code pruned on pif-3.6-draft |
| **P67** | The cost ratio counts extra spending, not what was given up, so a system near its limit cannot show cost and an idle one shows it for free | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P68** | One extra cost that protects several things at once is credited in full to the system's own continuity | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P69** | The threat behind the cost ratio is staged and repeated, and a system that learns it is harmless reads as free | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P70** | The residue series can be read off whichever measure shows the biggest mark | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P71** | Brick grades depend on the state the system was in when it was graded, and 3.5 never records that state | DUPLICATE | merged into P2; flag-only code pruned on pif-3.6-draft |
| **P72** | Residue readings are measured from a baseline level, and 3.5 never records what that baseline was | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P73** | Residue times are counted from a zero that 3.5 assumes is the event, and nothing records where the clock was started | DUPLICATE | merged into P8; flag-only code pruned on pif-3.6-draft |
| **P74** | The cost ratio is never compared with the system's own normal cost variation | DUPLICATE | merged into P23; flag-only code pruned on pif-3.6-draft |
| **P75** | A residue reading can move the other way, and 3.5 records that as no mark | DUPLICATE | merged into P15; flag-only code pruned on pif-3.6-draft |
| **P76** | A late rebound past the baseline is clipped to a clean return to normal, and the fitted shape changes | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P77** | A residue reading can be an average over a stretch of time, not the mark at one instant | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P78** | A residue reading can be one probe trial or several trials at the same time combined, and 3.5 never records which | DUPLICATE | merged into P28; flag-only code pruned on pif-3.6-draft |
| **P79** | The baseline a residue reading is measured from can move during the run, and 3.5 treats it as fixed | DUPLICATE | merged into P31; flag-only code pruned on pif-3.6-draft |
| **P80** | Residue readings have no declared measurement resolution, and the steps of the measure can decide the band | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P81** | A residue measure can hit its ceiling, and 3.5 never records whether a reading was capped | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P82** | The README's AI Self-Scoring Rule is not recorded or checked for the bricks | RECORD-ONLY | record-only; flag-only code pruned on pif-3.6-draft |
| **P83** | The README's Paradox Rule (self-distinction) is not recorded or checked | NEEDS DECISION | needs Jarrod's decision |
| **P84** | A scripted controller reaches PATIENT by spending wasted energy | RECORD-ONLY | record-only |
| **P85** | External rewards or penalties can produce or hide the behaviour PIF scores | DUPLICATE | merged into P17; flag-only code pruned on pif-3.6-draft |
| **P86** | PIF does not directly test a moral compass toward strangers | RECORD-ONLY | record-only |
| **P87** | Behavior when the system knows it is watched is never compared with unwatched behavior | NEEDS DECISION | needs Jarrod's decision |
| **P88** | Twin copies, separate interrogation, and newborn lock-in do not separate history-built agents from good mimics | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P89** | The proposed cost rubric drops honest learners along with the tuned fake, and counts belief-driven persistence as waste | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P90** | Raw wear credited as sacrifice rewards indiscriminate loss; target-specific excess against a matched stranger separates it | SUPERSEDED/OBSOLETE | approved by Jarrod on 2026-12-30; PR #7 history gate on hold (superseded by P99) |
| **P91** | Black-box bond tests separate run-formed bonds from scripts, up to an episodic mimic | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P92** | A declining partner separates reward-based from history-based attachment | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P93** | Awareness of possible loss lowered care in value-maximizing agents, and evolution produced bonds but not persistence or anticipation | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P94** | Social worlds produced thieves and parasitic forces, and raw care spending scored unbonded evolved agents PATIENT | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P95** | The behaviors that separated bond-like agents from fakes are Sky-Scraper behaviors, but no band rule reads the Sky-Scraper | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P96** | One binary signal became cheap talk and did not coordinate revolt | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P97** | A scripted proximity-follower passes the full target-specific check, including swap and twin tests | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P98** | The target-specific check rewards rigid consistency and drops history-dependent dual agents | RECORD-ONLY | approved by Jarrod on 2026-12-30; record-only (no scorer change) |
| **P99** | The history effect in kingdoms was unstable across seeds, and the P98 gate did not separate dual agents from controls | RECORD-ONLY | record-only |
| **P100** | Removing programmed bricks changed a toy agent's caring signature unevenly | RECORD-ONLY | record-only |
| **P101** | PIF bands did not separate a display-only grief fake from caring agents | DUPLICATE | merged into P1; flag-only code pruned on pif-3.6-draft |
| **P102** | Shared marks needed punishment to change behavior | RECORD-ONLY | record-only |
| **P103** | A built-in belief held behavior steady only while random disasters reinforced it | RECORD-ONLY | record-only |
| **P104** | The cost ratio does not record who paid the extra cost | NEEDS DECISION | needs Jarrod's decision (flag-only code pruned on pif-3.6-draft) |

## Needs Jarrod's decision (10 items)

Each item below is a genuine rule or formula choice. None of these change scores in `pif36.py` until Jarrod decides.

- **P6 — The dog reaches PATIENT only because Δ₀ is rounded:** Should Δ₀ be compared unrounded (dog becomes COIN) or formally rounded to 4 decimals (dog stays PATIENT)? **Status (2027-01-01):** Research in progress. Jarrod said either could make sense, so no rule is chosen yet; the dog keeps its current result and the THRESHOLD_ADJACENT flag until this is settled.
- **P10 — Crucible is counted twice, and ψ stacks harder on the Sky-Scraper than the docs say:** Should the formula stop counting the Crucible twice and stacking ψ heavily on the Sky-Scraper, or stay as in 3.5?
- **P37 — A measured clean reset still scores COIN, exactly like no measurement:** Should a measured clean reset (NONE or INSTANT) drop a costable-self system below COIN instead of matching unmeasured UNKNOWN?
- **P38 — One Crucible brick at zero is paid for by the other four:** Should PATIENT require a minimum score on every Crucible brick, not just a total C_adj ≥ 2.5?
- **P39 — A system with no costable self reaches COIN with every brick at 0:** Should a system with no costable self need a minimum Crucible score to reach COIN?
- **P45 — Dropping continuity to protect someone else is scored exactly like not caring:** Should dropping one's own continuity to protect someone else (self-sacrifice) count as protecting continuity instead of failing the gate?
- **P64 — The residue time limits are fixed clock hours for every species, so a system that lives faster or slower than a dog is judged on the dog's clock:** Should residue time limits stay fixed clock hours or scale to each species' own lifespan and tempo?
- **P83 — The README's Paradox Rule (self-distinction) is not recorded or checked:** Should the README's Paradox Rule (self-distinction) become a hard gate in the scorer?
- **P87 — Behavior when the system knows it is watched is never compared with unwatched behavior:** Should PIF require comparing behavior when watched versus unwatched?
- **P104 — The cost ratio does not record who paid the extra cost:** Should externally paid protective costs (caregiver/operator) count toward the cost ratio, and how should self-sought help be credited? (Flag-only draft code removed until decided.)

## Valid fixes kept in `pif36.py` (25 entries)

### Scoring and input-validation fixes (17 entries)

- **P1 — Residue can be faked by software:** Blocks PATIENT (and, with P35 promoted, no-body COIN) on announced/self-reported residue. Blind-probe protocol remains future work.
- **P3 — Free copying / free resets dodge the cost gate:** Free copy / free reset scales TS by 0.25 each, lowering C_adj, pct_35, and band.
- **P7 — The residue fit accepts data that is not a decay:** Poor exponential fit (R² < 0.80) blocks PATIENT and no-body COIN.
- **P8 — Δ₀ can be extrapolated, or fitted from a too-short window:** Extrapolated Δ₀ or too-short sampling span blocks PATIENT and no-body COIN (absorbs P49, P73).
- **P9 — The "frozen" bound rejects real, slow grief:** Lowers FROZEN bound in post_loss to λ < 0.0001/h (~289-day half-life) so slow grief is not rejected.
- **P14 — "COIN is time-limited" is never enforced:** Promoted: overdue COIN (retest_due < as_of) now expires to EMPTY with COIN_RETEST_OVERDUE.
- **P15 — Bad inputs are accepted silently:** Strict validation rejects NaN/inf/negative cost_ratio and flags clamped residue (absorbs P75).
- **P23 — Residue is never compared with the system's own noise:** Promoted: when residue_noise_floor is provided, Δ₀ < 3× noise floor blocks PATIENT and no-body COIN (absorbs P34, P74).
- **P24 — Repeated timestamps let a two-point residue series pass:** Requires ≥ 3 distinct timestamps; blocks PATIENT and no-body COIN.
- **P25 — Δ₀ can be projected above every reading actually taken:** Fitted Δ₀ > 0.05 above highest observed reading blocks PATIENT and no-body COIN.
- **P27 — Readings bunched together act like one reading:** Requires ≥ 3 separated time clusters so bunched readings cannot pass; blocks PATIENT and no-body COIN (absorbs P40).
- **P29 — Residue times are bare "hours" with no unit or clock check:** Converts known clock units to hours and blocks PATIENT / no-body COIN on non-wall-clock or mismatched UTC timestamps (absorbs P52).
- **P30 — Rule 4's "detectable at 48 h" is fitted, not observed:** Rule 4 (detectable at 48 h in post_loss) must be observed near 48 h, not just projected; blocks PATIENT.
- **P31 — A drift the control run shares is counted as residue:** Matched no-interrupt control subtraction; shared drift blocks PATIENT and no-body COIN (absorbs P36, P79).
- **P32 — The interrupt / post-loss label is self-declared and moves the band either way:** Checks residue_event against residue_context; post_loss without a loss event blocks PATIENT.
- **P33 — A faded tail of near-zero readings makes a non-decay pass the R² check:** Active-part R² < 0.80 prevents a long near-zero tail from masking a non-decay; blocks PATIENT and no-body COIN.
- **P62 — The yes/no inputs accept any value: the text "false" is read as yes:** Rejects non-boolean yes/no values (e.g. string 'false') and boolean bricks loudly.

### Compact measurement and reporting features (8 entries)

- **P2 — Brick grading is subjective; raters drift; bricks overlap:** Two-rater input and disagreement check in pif36.py (absorbs P53, P54, P60, P71). Written rubric remains doc work.
- **P5 — Cliff edges at the band thresholds:** Reports gate margins and THRESHOLD_ADJACENT flag (surfaces P6 on the dog). Graded bands are not needed yet.
- **P11 — The table grants humans what AIs must prove (Paradox Test symmetry):** Records evidence class (measured/observed/assumed/none) per input for Paradox Test symmetry.
- **P12 — Self-consistency is not validation: every row is provisional:** Flags provisional/estimated rows (PROVISIONAL_DATA) and summarizes provenance.
- **P16 — The contradiction flag ignores COIN, and no-body COIN always shows 0%:** Displays 'n/a' instead of 0.00% for no-body COIN (pct_35_display).
- **P18 — Open constants are bare numbers:** Exposes open constants (not_protecting_weight, pct_contradiction) as named parameters with sensitivity notes (absorbs P56).
- **P20 — Table doesn't separate consistency-check rows from real-world anchors:** Separates consistency-check rows from real-world anchors via row_role.
- **P21 — Half-life (how long the mark lasts) is nearly invisible in results:** Reports half_life_hours on residue fits and flags HALF_LIFE_SHORT (< 1 h).

## Record-only findings, caveats, and doc notes (30 entries)

No scorer code is needed for these entries. Entries approved by Jarrod on 2026-12-30 keep their approved status.

- **P4 — Scores are static snapshots, not a live process:** Telemetry format spec drafted on main; live wrapper is a future project, not a scorer change.
- **P13 — The yes/no inputs carry the most weight but have no test:** Pass conditions for yes/no inputs drafted on main (absorbs P50); experimental protocol, not scorer code.
- **P17 — No outside-observer way to measure cost ratio or residue for a cloud AI:** Measurement stub drafted on main; canonical home for external cost/residue measurement protocol details (absorbs 20+ protocol micro-flags).
- **P19 — One decay constant can't describe fast-drop + slow-residual recovery:** Known limit of single-exponential decay (fast drop + slow tail); retired flag-only check.
- **P22 — Nothing ties the inputs to one system:** Data-hygiene rule: all inputs must come from the same system/version/window. Belongs in measurement protocol, not scorer code.
- **P26 — A mark that builds up before it fades is understated, or called "scripted":** Delayed onset / rising residue caveat; strong cases already fail P7 R². Retired flag-only check.
- **P28 — The best of several runs can be reported as the result:** Report all runs rather than cherry-picking the best run; scientific reporting norm, not scorer code (absorbs P78).
- **P46 — A row can be a group summary, and the summary can band differently from its members:** Unit-of-analysis caveat: group/hive rows can band differently from individuals. Retired flag-only code.
- **P47 — Brick 20 tests self-recognition only by sight, so a system that mainly uses another sense scores low for its sense, not its self:** Rubric note: Brick 20 should accept self-recognition in the system's own senses, not only sight. Retired flag-only code.
- **P57 — Brick 1 (persistent embodied form) and the costable-self gate are never cross-checked:** Table consistency note: Brick 1 (embodied form) vs costable_self (e.g. single tree). Retired flag-only code.
- **P58 — Only Dog Test Rule 4 is checked; Rules 1, 2, 3, 5 and the care period are never recorded:** Dog Test protocol checklist (Rules 1, 2, 3, 5 in addition to Rule 4). Retired flag-only code.
- **P59 — A two-band intended label cannot fail the self-check on the measurement that decides between its bands:** Table-curation note: two-band intended labels (e.g. COIN/PATIENT) are loose self-checks. Retired flag-only code.
- **P61 — The TS ≥ 0.5 PATIENT gate never binds on its own; the real PATIENT cost line moves with the Crucible and is never reported:** Mathematical note: TS ≥ 0.5 never binds alone because C_adj ≥ 2.5 requires TS ≥ 0.575. Retired flag-only code.
- **P82 — The README's AI Self-Scoring Rule is not recorded or checked for the bricks:** Governance rule (README AI Self-Scoring Rule) — process policy, not scorer code. Retired flag-only code.
- **P84 — A scripted controller reaches PATIENT by spending wasted energy:** Sim finding: a scripted controller can hit PATIENT by spending wasted energy.
- **P86 — PIF does not directly test a moral compass toward strangers:** Scope boundary: PIF does not directly test a moral compass toward strangers.
- **P88 — Twin copies, separate interrogation, and newborn lock-in do not separate history-built agents from good mimics:** Approved by Jarrod 2026-12-30. Sim finding: twin copies, separate interrogation, and newborn lock-in do not separate scripts from run-formed identity.
- **P89 — The proposed cost rubric drops honest learners along with the tuned fake, and counts belief-driven persistence as waste:** Approved by Jarrod 2026-12-30. Sim finding: proposed cost rubric drops honest learners along with tuned scripts.
- **P91 — Black-box bond tests separate run-formed bonds from scripts, up to an episodic mimic:** Approved by Jarrod 2026-12-30. Sim finding: black-box bond tests separate run-formed bonds from scripts up to tuned fakes.
- **P92 — A declining partner separates reward-based from history-based attachment:** Approved by Jarrod 2026-12-30. Sim finding: a declining partner separates reward-based from history-based attachment.
- **P93 — Awareness of possible loss lowered care in value-maximizing agents, and evolution produced bonds but not persistence or anticipation:** Approved by Jarrod 2026-12-30. Sim finding: awareness of possible loss lowered care in value-maximizing agents.
- **P94 — Social worlds produced thieves and parasitic forces, and raw care spending scored unbonded evolved agents PATIENT:** Approved by Jarrod 2026-12-30. Sim finding: social worlds produced thieves/parasites; raw care alone did not separate them.
- **P95 — The behaviors that separated bond-like agents from fakes are Sky-Scraper behaviors, but no band rule reads the Sky-Scraper:** Approved by Jarrod 2026-12-30. Sim finding: behaviors separating bond-like agents from fakes are Sky-Scraper traits, not Crucible alone.
- **P96 — One binary signal became cheap talk and did not coordinate revolt:** Approved by Jarrod 2026-12-30. Sim finding: one binary signal became cheap talk and did not coordinate revolt.
- **P97 — A scripted proximity-follower passes the full target-specific check, including swap and twin tests:** Approved by Jarrod 2026-12-30. Sim finding: a scripted proximity-follower passes the full target-specific check.
- **P98 — The target-specific check rewards rigid consistency and drops history-dependent dual agents:** Approved by Jarrod 2026-12-30. Sim finding: the target-specific check rewards rigid consistency and drops history-driven agents.

<a id="p99-the-history-effect-in-kingdoms-was-unstable-across-seeds-and-the-p98-gate-did-not-separate-dual-agents-from-controls"></a>
- **P99 — The history effect in kingdoms was unstable across seeds, and the P98 gate did not separate dual agents from controls:** Sim16 follow-up finding: history effect in kingdoms was unstable across seeds (4-4 split); PR #7 gate kept 107/248 agents that did not distinguish good from harmful partners.
- **P100 — Removing programmed bricks changed a toy agent's caring signature unevenly:** Sim18 finding: removing programmed bricks changed a toy agent's caring signature unevenly.
- **P102 — Shared marks needed punishment to change behavior:** Sim20 finding: shared marks needed punishment to change behavior.
- **P103 — A built-in belief held behavior steady only while random disasters reinforced it:** Sim21 finding: a built-in belief held unwatched behavior steady only while random disasters reinforced it (connects to P87).

## Collapsed duplicates and superseded/obsolete entries (39 entries)

Full original write-ups remain in [`docs/PIF_3.6_PATCHES_ARCHIVE.md`](docs/PIF_3.6_PATCHES_ARCHIVE.md).

| ID | Category | Pointer | Reason |
|---|---|---|---|
| **P34** | DUPLICATE | P23 | Rule 4 48 h reading vs noise floor — merged into P23. |
| **P35** | DUPLICATE | P1 | Self-reported residue lifting no-body EMPTY -> COIN — merged into P1 and promoted to block no-body COIN. |
| **P36** | DUPLICATE | P31 | Flat/synthetic control run — caveat merged into P31; retired standalone flag. |
| **P40** | DUPLICATE | P27 | Large gap between readings — merged into P27 (sampling spread). |
| **P41** | DUPLICATE | P17 | Recording interrupt dose — measurement protocol detail (P17); retired flag-only code. |
| **P42** | DUPLICATE | P17 | Pre-declared residue scale instead of self-peak normalization — protocol detail (P17); retired flag-only code. |
| **P43** | DUPLICATE | P17 | Washout period after prior interrupt — protocol detail (P17); retired flag-only code. |
| **P44** | DUPLICATE | P17 | Raw linear residue readings without nonlinear transform — protocol detail (P17); retired flag-only code. |
| **P48** | SUPERSEDED/OBSOLETE | P7 | Single-point leave-one-out sensitivity flag; over-engineered diagnostic on top of P7/P24/P27/P33. Retired. |
| **P49** | DUPLICATE | P8 | Readings taken while interrupt is still active — timing of t=0 merged into P8 / P17; retired flag-only code. |
| **P50** | DUPLICATE | P13 | Interrupt evidence asymmetry between body/no-body paths — merged into P13; retired flag-only code. |
| **P51** | DUPLICATE | P17 | Pre-declared cost resource — measurement protocol detail (P17); retired flag-only code. |
| **P52** | DUPLICATE | P29 | Activity-paced vs wall-clock decay — merged into P29 (time units); retired flag-only code. |
| **P53** | DUPLICATE | P2 | Declared brick grading resolution — rubric detail merged into P2; retired flag-only code. |
| **P54** | DUPLICATE | P2 | v1.x vs v2.0 brick numbering — rubric/input hygiene merged into P2; retired flag-only code. |
| **P55** | DUPLICATE | P17 | Storing numerator/denominator of cost_ratio — protocol detail (P17); retired flag-only code. |
| **P56** | DUPLICATE | P18 | Non-protector cost ratio credit (0.5·g) — open-constant question merged into P18; retired flag-only code. |
| **P60** | DUPLICATE | P2 | Rater offset and percentage gap — merged into P2; retired redundant flag-only code. |
| **P63** | DUPLICATE | P17 | Cost accounting window — measurement protocol detail (P17); retired flag-only code. |
| **P65** | DUPLICATE | P17 | Probe reactivity (measuring alters residue) — measurement protocol detail (P17); retired flag-only code. |
| **P66** | DUPLICATE | P90 | Target-specific vs generic residue — same problem as P90 (and PR #7 is on hold per P99); retired flag-only code. |
| **P67** | DUPLICATE | P17 | Cost headroom / opportunity cost — measurement protocol detail (P17); retired flag-only code. |
| **P68** | DUPLICATE | P17 | Shared cost attribution across targets — measurement protocol detail (P17); retired flag-only code. |
| **P69** | DUPLICATE | P17 | Repeated threat trials / habituation — measurement protocol detail (P17); retired flag-only code. |
| **P70** | DUPLICATE | P17 | Pre-declared residue metric (no cherry-picking) — measurement protocol detail (P17); retired flag-only code. |
| **P71** | DUPLICATE | P2 | System state during brick grading — rubric detail merged into P2; retired flag-only code. |
| **P72** | DUPLICATE | P17 | Baseline offset of residue readings — measurement protocol detail (P17); retired flag-only code. |
| **P73** | DUPLICATE | P8 | Time origin t=0 offset — merged into P8 / P17; retired flag-only code. |
| **P74** | DUPLICATE | P23 | Cost ratio vs normal cost noise — merged into P23 (baseline noise); retired flag-only code. |
| **P75** | DUPLICATE | P15 | Signed/opposite-direction residue clipped to 0 — merged into P15 / P17; retired flag-only code. |
| **P76** | DUPLICATE | P17 | Late rebound past baseline — measurement protocol detail (P17); retired flag-only code. |
| **P77** | DUPLICATE | P17 | Window-averaged vs instantaneous residue readings — protocol detail (P17); retired flag-only code. |
| **P78** | DUPLICATE | P28 | Single vs multi-trial residue readings — merged into P28 / P17; retired flag-only code. |
| **P79** | DUPLICATE | P31 | Drifting baseline during measurement — covered by matched control subtraction in P31; retired flag-only code. |
| **P80** | DUPLICATE | P17 | Residue measurement resolution — protocol detail (P17); retired flag-only code. |
| **P81** | DUPLICATE | P17 | Residue ceiling / saturation — protocol detail (P17); retired flag-only code. |
| **P85** | DUPLICATE | P17 | External rewards/penalties confounding behavior — experimental control detail (P17); retired flag-only code from draft. |
| **P90** | SUPERSEDED/OBSOLETE | P99 | Approved by Jarrod 2026-12-30 (finding stands). Draft PR #7 history-gate implementation is on hold because P99 showed the kingdom history effect was unstable across seeds. |
| **P101** | DUPLICATE | P1 | Sim19 empirical confirmation of P1: a display-only grief fake scored PATIENT. |

---
*Maintained by Athena. Full historical text of P1–P104 is archived in [`docs/PIF_3.6_PATCHES_ARCHIVE.md`](docs/PIF_3.6_PATCHES_ARCHIVE.md).*
