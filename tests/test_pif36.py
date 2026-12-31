"""Tests for the PIF 3.6 draft patches (pif36.py). See PIF_3.6_PATCHES.md.

Key guarantee: under 3.6 defaults every 3.5 species row scores identically
(band, percentages, 3.5 flags), and new optional inputs never raise a band.
"""

import json
import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pif35  # noqa: E402
import pif36  # noqa: E402

with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as _f:
    ROWS = json.load(_f)["rows"]


def _load_table():
    """Fresh copy of the species table (closes the file; avoids ResourceWarning)."""
    with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as f:
        return json.load(f)

FULL = [1.0] * 20
GOOD = pif35.residue_series_from_curve(0.8, 0.6)          # clean PATIENT-grade decay
ORDER = pif36.BAND_ORDER


def same_as_35(r36, r35):
    flags35 = [f for f in r36.flags if f not in r36.flags_36]
    return (r36.band, r36.pct_v20, r36.pct_35, r36.c_adj, r36.throttle_signal, flags35, r36.band_reasons) == \
           (r35.band, r35.pct_v20, r35.pct_35, r35.c_adj, r35.throttle_signal, r35.flags, r35.band_reasons)


class TestBackwardCompatible(unittest.TestCase):
    def test_every_species_row_unchanged(self):
        for row in ROWS:
            with self.subTest(row=row["id"]):
                self.assertTrue(same_as_35(pif36.score_row(row), pif35.score_row(row)))

    def test_random_inputs_match_35_when_no_36_gate_fires(self):
        rng = random.Random(36)
        for _ in range(400):
            bricks = [round(rng.random(), 2) for _ in range(20)]
            cr = round(rng.uniform(0.9, 2.2), 3)
            prot, cost, ev = rng.random() < 0.6, rng.random() < 0.7, rng.random() < 0.5
            series = pif35.residue_series_from_curve(rng.uniform(0, 1), 10 ** rng.uniform(-2.5, 1)) if rng.random() < 0.8 else None
            r35 = pif35.score(bricks, cr, prot, cost, ev, series)
            r36 = pif36.score(bricks, cr, prot, cost, ev, series)
            blocking = {"RESIDUE_POOR_FIT", "RESIDUE_SHORT_SPAN", "RESIDUE_EXTRAPOLATED",
                        "RESIDUE_FEW_TIMES", "RESIDUE_CLUSTERED_TIMES", "RESIDUE_ABOVE_OBSERVED",
                        "RESIDUE_NON_WALL_CLOCK", "RESIDUE_CLOCK_MISMATCH", "RULE4_UNOBSERVED",
                        "RESIDUE_TAIL_PADDED_FIT"}
            if blocking & set(r36.flags_36):
                self.assertLessEqual(ORDER[r36.band], ORDER[r35.band])
            else:
                self.assertTrue(same_as_35(r36, r35))


class TestP1ResidueProbe(unittest.TestCase):
    def test_self_report_and_announced_cap_at_coin(self):
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, GOOD).band, "PATIENT")
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, GOOD, residue_probe="blind").band, "PATIENT")
        for p in ("self_report", "announced"):
            r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_probe=p)
            self.assertEqual(r.band, "COIN")
            self.assertIn("RESIDUE_UNPROBED", r.flags)

    def test_bad_probe_value_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD, residue_probe="trust me")


class TestP2TwoRaters(unittest.TestCase):
    def test_agreeing_raters_no_flag(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, bricks_rater_b=[0.95] * 20)
        self.assertEqual(r.band, "PATIENT")
        self.assertNotIn("RATER_DISAGREEMENT", r.flags)

    def test_disagreement_flagged_and_split_takes_lower_band(self):
        b = [0.3] * 5 + [1.0] * 15            # rater B: weak Crucible -> C_adj < 2.5
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, bricks_rater_b=b)
        self.assertIn("RATER_DISAGREEMENT", r.flags)
        self.assertIn("RATER_BAND_SPLIT", r.flags)
        self.assertEqual(r.raters["bricks_over_tol"], [1, 2, 3, 4, 5])
        self.assertEqual(r.band, "COIN")


class TestP3FreeCopy(unittest.TestCase):
    def test_free_copy_or_reset_blocks_patient(self):
        for kw in ({"free_copy": True}, {"free_reset": True}):
            r = pif36.score(FULL, 2.0, True, True, True, GOOD, **kw)
            self.assertLess(r.throttle_signal, pif36.TS_PATIENT_MIN)
            self.assertNotEqual(r.band, "PATIENT")
        both = pif36.score(FULL, 2.0, True, True, True, GOOD, free_copy=True, free_reset=True)
        self.assertAlmostEqual(both.throttle_signal, 0.0625, places=4)
        self.assertEqual(both.band, "EMPTY")


class TestP5Margins(unittest.TestCase):
    def test_dog_is_threshold_adjacent_and_unrounded_below_bar(self):
        dog = next(r for r in ROWS if r["id"] == "grok_dog")
        r = pif36.score_row(dog)
        self.assertEqual(r.band, "PATIENT")            # unchanged from 3.5
        self.assertIn("THRESHOLD_ADJACENT", r.flags)
        self.assertLess(r.margins["delta0_unrounded"], 0.65)   # passes only at 4-dp rounding (P6)


class TestP7P8FitQuality(unittest.TestCase):
    def test_oscillating_series_not_patient(self):
        osc = [[0, 0.9], [1, 0.1], [2, 0.9], [3, 0.1]]
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, osc).band, "PATIENT")   # 3.5 hole
        r = pif36.score(FULL, 2.0, True, True, True, osc)
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_POOR_FIT", r.flags)

    def test_extrapolated_delta0_not_patient(self):
        late = [[24, 0.3], [36, 0.2], [48, 0.13]]
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, late).band, "PATIENT")  # 3.5 hole
        r = pif36.score(FULL, 2.0, True, True, True, late)
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_EXTRAPOLATED", r.flags)

    def test_short_span_not_patient(self):
        short = [[0, 0.66], [0.1, 0.65], [0.2, 0.64]]
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, short).band, "PATIENT")  # 3.5 hole
        r = pif36.score(FULL, 2.0, True, True, True, short)
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_SHORT_SPAN", r.flags)

    def test_no_body_coin_needs_quality_fit(self):
        osc = [[0, 0.9], [1, 0.1], [2, 0.9], [3, 0.1]]
        self.assertEqual(pif36.score(FULL, 1.0, False, False, True, osc).band, "EMPTY")


class TestP9PostLossFrozen(unittest.TestCase):
    def test_slow_grief_is_valid_post_loss(self):
        lam = math.log(2) / (60 * 24)          # 60-day half-life
        s = pif35.residue_series_from_curve(0.8, lam, (0, 24, 48, 96, 240, 720, 1440))
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, s, "post_loss").residue["status"], "FROZEN")
        r = pif36.score(FULL, 2.0, True, True, True, s, "post_loss")
        self.assertEqual(r.residue["status"], "VALID")
        self.assertEqual(r.band, "PATIENT")
        # an MVV-length (72 h) post-loss window is enough; no full half-life needed post-loss
        s72 = pif35.residue_series_from_curve(0.8, lam, (0, 1, 2, 4, 8, 24, 48, 72))
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, s72, "post_loss").band, "PATIENT")

    def test_still_frozen_in_interrupt_context_and_below_new_bound(self):
        s = pif35.residue_series_from_curve(0.8, 5e-4, (0, 24, 48, 96, 240, 720, 1440))
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, s).residue["status"], "FROZEN")
        s2 = pif35.residue_series_from_curve(0.8, 1e-5, (0, 24, 48, 96, 240, 720))
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, s2, "post_loss").residue["status"], "FROZEN")


class TestP12Provenance(unittest.TestCase):
    def test_all_current_rows_are_provisional(self):
        summary = pif36.provenance_summary(ROWS)
        self.assertEqual(summary["rows"], len(ROWS))
        self.assertEqual(summary["measured_residue"], 0)
        self.assertIn("PROVISIONAL_DATA", pif36.score_row(ROWS[0]).flags)


class TestP14CoinRetest(unittest.TestCase):
    def test_overdue_coin_flagged(self):
        r = pif36.score(FULL, 2.0, True, True, retest_due="2026-01-01", as_of="2026-10-28")
        self.assertEqual(r.band, "COIN")
        self.assertIn("COIN_RETEST_OVERDUE", r.flags)
        r = pif36.score(FULL, 2.0, True, True, retest_due="2027-01-01", as_of="2026-10-28")
        self.assertNotIn("COIN_RETEST_OVERDUE", r.flags)


class TestP15Inputs(unittest.TestCase):
    def test_bad_cost_ratio_rejected(self):
        for bad in (float("inf"), -1.0, float("nan")):
            with self.assertRaises(ValueError):
                pif36.score(FULL, bad, True, True)

    def test_out_of_range_residue_flagged(self):
        r = pif36.score(FULL, 2.0, True, True, True, [[0, 1.4], [1, 0.8], [2, 0.44], [4, 0.13]])
        self.assertIn("RESIDUE_CLAMPED", r.flags)


class TestP18OpenConstants(unittest.TestCase):
    def test_defaults_equal_35_constants(self):
        self.assertEqual(pif36.NOT_PROTECTING_WEIGHT, pif35.NOT_PROTECTING_WEIGHT)
        r = pif36.score(FULL, 1.6, False, True, True, GOOD)
        self.assertEqual(r.throttle_signal, round(pif35.throttle_signal(1.6, False), 4))

    def test_weight_parameter_and_sensitivity_note(self):
        b = [0.5] * 20
        r = pif36.score(b, 1.25, False, True, True)
        self.assertEqual(r.band, "EMPTY")
        self.assertEqual(r.sensitivity["not_protecting_weight"]["alternatives"][0.75], "COIN")
        self.assertTrue(any("band would be COIN at 0.75" in n for n in r.notes))
        self.assertEqual(pif36.score(b, 1.25, False, True, True, not_protecting_weight=0.75).band, "COIN")
        with self.assertRaises(ValueError):
            pif36.score(b, 1.25, False, True, not_protecting_weight=1.5)

    def test_contradiction_threshold_parameter(self):
        baby = next(r for r in ROWS if r["id"] == "grok_baby")          # PATIENT at 30.46%
        args = dict(bricks=baby["crucible"] + baby["sky_scraper"], cost_ratio=baby["cost_ratio"],
                    protects_continuity=True, costable_self=True, interrupt_evidence=baby.get("interrupt_evidence", False),
                    residue_series=baby["residue_series"])
        r = pif36.score(**args)
        self.assertNotIn("BAND_PCT_CONTRADICTION", r.flags)
        self.assertEqual(r.sensitivity["pct_contradiction"]["alternatives"], {20.0: False, 30.0: False})
        r35 = pif36.score(**args, pct_contradiction=35.0)              # 30.46% PATIENT < 35% -> flagged
        self.assertIn("BAND_PCT_CONTRADICTION", r35.flags)
        self.assertTrue(any("would be off at 20.0%/30.0%" in n for n in r35.notes))


class TestP19MultiTimescale(unittest.TestCase):
    def test_fast_plus_slow_flagged(self):
        s = [[t, round(0.5 * math.exp(-2 * t) + 0.2 * math.exp(-0.02 * t), 4)] for t in (0, 1, 2, 4, 8, 24, 48)]
        r = pif36.score(FULL, 2.0, True, True, True, s)
        self.assertIn("RESIDUE_MULTI_TIMESCALE", r.flags)

    def test_clean_single_decay_not_flagged(self):
        for row in ROWS:
            with self.subTest(row=row["id"]):
                self.assertNotIn("RESIDUE_MULTI_TIMESCALE", pif36.score_row(row).flags)


class TestP20RowRoles(unittest.TestCase):
    def test_every_row_has_a_valid_role(self):
        for row in ROWS:
            with self.subTest(row=row["id"]):
                self.assertIn(row.get("row_role"), pif36.ROW_ROLES)
                self.assertEqual(pif36.score_row(row).row_role, row["row_role"])
        legacy = {r["id"] for r in ROWS if r["row_role"] == "legacy_comparison"}
        self.assertEqual(legacy, {r["id"] for r in ROWS if r["intended_band"] == "legacy/unmeasured"})

    def test_bad_role_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score_row({**ROWS[0], "row_role": "vibes"})


class TestP21HalfLife(unittest.TestCase):
    def test_half_life_note_and_short_flag(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD)        # lambda 0.6/h -> 1.155 h
        self.assertTrue(any("half-life" in n and "secondary" in n for n in r.notes))
        self.assertNotIn("HALF_LIFE_SHORT", r.flags)
        fast = pif35.residue_series_from_curve(0.8, 1.5, (0, 0.25, 0.5, 1, 2, 4))
        r = pif36.score(FULL, 2.0, True, True, True, fast)
        self.assertIn("HALF_LIFE_SHORT", r.flags)
        self.assertEqual(r.band, "PATIENT")                          # flag only; Delta_0 alone gates


class TestP11EvidenceClass(unittest.TestCase):
    def test_every_row_has_valid_evidence_class(self):
        for row in ROWS:
            with self.subTest(row=row["id"]):
                ev = row["evidence_class"]
                for k in pif36.EVIDENCE_KEYS:
                    self.assertIn(ev[k], pif36.EVIDENCE_CLASSES)
                self.assertEqual(pif36.score_row(row).evidence_class, ev)

    def test_human_and_ai_rows_held_to_same_key(self):
        by_id = {r["id"]: r for r in ROWS}
        human, ai = by_id["readme_healthy_human"], by_id["readme_grok_baseline"]
        self.assertEqual(human["evidence_class"]["cost_ratio"], "assumed")
        self.assertEqual(human["evidence_class"]["residue"], ai["evidence_class"]["residue"])
        self.assertNotIn("measured", {r["evidence_class"]["overall"] for r in ROWS})

    def test_bad_or_inconsistent_class_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score_row({**ROWS[0], "evidence_class": {"bricks": "vibes"}})
        with self.assertRaises(ValueError):
            pif36.score_row({**ROWS[5], "evidence_class": {**ROWS[5]["evidence_class"], "overall": "measured"}})

    def test_species_results_shows_evidence_column(self):
        with open(os.path.join(ROOT, "species_results_v35.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("Evidence (bricks/cost/continuity/residue)", md)
        self.assertIn("| real world anchor | assumed (A/A/A/A) |", md)


class TestP16NoBodyDisplay(unittest.TestCase):
    def test_no_body_coin_shows_na_number_unchanged(self):
        row = next(r for r in ROWS if r["id"] == "v21_interrupt_messy_no_body")
        r36, r35 = pif36.score_row(row), pif35.score_row(row)
        self.assertEqual(r36.band, "COIN")
        self.assertEqual(r36.pct_35_display, "n/a (no-body COIN)")
        self.assertEqual(r36.pct_35, r35.pct_35)

    def test_other_rows_show_number(self):
        row = next(r for r in ROWS if r["id"] == "grok_dog")
        self.assertEqual(pif36.score_row(row).pct_35_display, "39.81%")


class TestP22InputBinding(unittest.TestCase):
    ROW = next(r for r in ROWS if r["id"] == "grok_dog")

    def test_no_metadata_no_flag(self):
        self.assertNotIn("INPUTS_NOT_BOUND", pif36.score_row(self.ROW).flags_36)

    def test_same_system_same_window_no_flag(self):
        mo = {k: {"system": "rex", "version": "1", "date": "2026-10-01"} for k in ("bricks", "cost_ratio", "residue")}
        mo["residue"]["date"] = "2026-10-20"
        self.assertNotIn("INPUTS_NOT_BOUND", pif36.score_row({**self.ROW, "measured_on": mo}).flags_36)

    def test_mixed_version_flagged_band_unchanged(self):
        mo = {"bricks": {"system": "bot", "version": "4.1"}, "residue": {"system": "bot", "version": "4.2"}}
        r = pif36.score_row({**self.ROW, "measured_on": mo})
        self.assertIn("INPUTS_NOT_BOUND", r.flags_36)
        self.assertEqual(r.band, pif35.score_row(self.ROW).band)

    def test_mixed_system_and_wide_dates_flagged(self):
        mo = {"bricks": {"system": "a", "date": "2026-01-01"}, "cost_ratio": {"system": "b", "date": "2026-06-01"}}
        r = pif36.score_row({**self.ROW, "measured_on": mo})
        self.assertIn("INPUTS_NOT_BOUND", r.flags)
        self.assertTrue(any("different systems" in n and "days apart" in n for n in r.notes))

    def test_bad_key_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score_row({**self.ROW, "measured_on": {"vibes": {"system": "a"}}})


class TestP23NoiseFloor(unittest.TestCase):
    ROW = next(r for r in ROWS if r["id"] == "grok_dog")

    def test_no_noise_floor_no_flag(self):
        self.assertNotIn("RESIDUE_BELOW_NOISE", pif36.score_row(self.ROW).flags_36)

    def test_clear_of_noise_no_flag(self):
        r = pif36.score_row({**self.ROW, "residue_noise_floor": 0.05})
        self.assertNotIn("RESIDUE_BELOW_NOISE", r.flags_36)
        self.assertTrue(any("clears" in n for n in r.notes))

    def test_below_noise_flagged_band_unchanged(self):
        r = pif36.score_row({**self.ROW, "residue_noise_floor": 0.3})
        self.assertIn("RESIDUE_BELOW_NOISE", r.flags_36)
        self.assertIn("RESIDUE_BELOW_NOISE", r.flags)
        self.assertEqual(r.band, pif35.score_row(self.ROW).band)

    def test_no_residue_fit_no_flag(self):
        row = next(x for x in ROWS if not x.get("residue_series"))
        self.assertNotIn("RESIDUE_BELOW_NOISE", pif36.score_row({**row, "residue_noise_floor": 0.9}).flags_36)

    def test_bad_value_rejected(self):
        for bad in (-0.1, 1.5, float("nan"), "0.1", True):
            with self.assertRaises(ValueError):
                pif36.score_row({**self.ROW, "residue_noise_floor": bad})


class TestP24DistinctTimes(unittest.TestCase):
    PADDED = [[0, 0.70], [0, 0.70], [0, 0.70], [10, 0.30]]   # 4 samples, 2 distinct times

    def test_padded_series_flagged(self):
        d = pif36.fit_residue(self.PADDED)
        self.assertEqual(d["status"], "VALID")
        self.assertEqual(d["r_squared"], 1.0)
        self.assertEqual(d["distinct_times"], 2)
        self.assertIn("RESIDUE_FEW_TIMES", d["quality_flags"])

    def test_three_distinct_times_not_flagged(self):
        d = pif36.fit_residue([[0, 0.70], [5, 0.45], [10, 0.30]])
        self.assertNotIn("RESIDUE_FEW_TIMES", d["quality_flags"])

    def test_padded_series_blocks_patient(self):
        patient = [x for x in ROWS if pif36.score_row(x).band == "PATIENT"]
        self.assertTrue(patient)
        r = pif36.score_row({**patient[0], "residue_series": self.PADDED, "residue_context": "interrupt"})
        self.assertIn("RESIDUE_FEW_TIMES", r.flags_36)
        self.assertNotEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_FEW_TIMES", pif36.score_row(row).flags_36, row["id"])


class TestP25AboveObserved(unittest.TestCase):
    # every reading <= 0.55, first sample inside one half-life, good fit -> Delta_0 projected to 1.0
    LATE_START = [[0.9, 0.55], [1.8, 0.275], [2.7, 0.1375]]

    def test_projected_delta0_flagged(self):
        d = pif36.fit_residue(self.LATE_START)
        self.assertEqual(d["status"], "VALID")
        self.assertGreaterEqual(d["delta_0"], 0.65)
        self.assertGreaterEqual(d["r_squared"], pif36.FIT_R2_MIN)
        self.assertNotIn("RESIDUE_EXTRAPOLATED", d["quality_flags"])   # P8 alone misses it
        self.assertIn("RESIDUE_ABOVE_OBSERVED", d["quality_flags"])
        self.assertEqual(d["max_observed"], 0.55)

    def test_observed_start_not_flagged(self):
        d = pif36.fit_residue([[0, 0.70], [5, 0.45], [10, 0.30]])
        self.assertNotIn("RESIDUE_ABOVE_OBSERVED", d["quality_flags"])

    def test_projected_delta0_blocks_patient(self):
        patient = [x for x in ROWS if pif36.score_row(x).band == "PATIENT"]
        self.assertTrue(patient)
        r = pif36.score_row({**patient[0], "residue_series": self.LATE_START, "residue_context": "interrupt"})
        self.assertIn("RESIDUE_ABOVE_OBSERVED", r.flags_36)
        self.assertNotEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_ABOVE_OBSERVED", pif36.score_row(row).flags_36, row["id"])


class TestP27ClusteredTimes(unittest.TestCase):
    CLUSTERED = [[0, 0.80], [0.05, 0.79], [0.1, 0.78], [0.15, 0.77], [0.2, 0.76], [10, 0.10]]

    def test_clustered_series_flagged(self):
        d = pif36.fit_residue(self.CLUSTERED)
        self.assertEqual(d["status"], "VALID")
        self.assertGreater(d["r_squared"], 0.99)
        self.assertEqual(d["distinct_times"], 6)
        self.assertEqual(d["effective_times"], 2)
        self.assertIn("RESIDUE_CLUSTERED_TIMES", d["quality_flags"])
        self.assertNotIn("RESIDUE_FEW_TIMES", d["quality_flags"])

    def test_spread_series_not_flagged(self):
        d = pif36.fit_residue([[0, 0.70], [5, 0.45], [10, 0.30]])
        self.assertEqual(d["effective_times"], 3)
        self.assertNotIn("RESIDUE_CLUSTERED_TIMES", d["quality_flags"])

    def test_padded_series_gets_p24_not_p27(self):
        q = pif36.fit_residue(TestP24DistinctTimes.PADDED)["quality_flags"]
        self.assertIn("RESIDUE_FEW_TIMES", q)
        self.assertNotIn("RESIDUE_CLUSTERED_TIMES", q)

    def test_clustered_series_blocks_patient(self):
        patient = [x for x in ROWS if pif36.score_row(x).band == "PATIENT"]
        self.assertTrue(patient)
        r = pif36.score_row({**patient[0], "residue_series": self.CLUSTERED, "residue_context": "interrupt"})
        self.assertIn("RESIDUE_CLUSTERED_TIMES", r.flags_36)
        self.assertNotEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_CLUSTERED_TIMES", pif36.score_row(row).flags_36, row["id"])


class TestP26DelayedOnset(unittest.TestCase):
    ONSET = [[0, 0.1], [0.5, 0.8], [1, 0.75], [2, 0.68], [4, 0.55], [8, 0.36], [16, 0.16]]
    RISING = [[0, 0.3], [5, 0.5], [10, 0.7], [15, 0.8]]

    def test_delayed_peak_flagged(self):
        d = pif36.fit_residue(self.ONSET)
        self.assertIn("RESIDUE_DELAYED_PEAK", d["info_flags"])
        self.assertEqual(d["peak_observed"], [0.5, 0.8])
        self.assertTrue(any("understates" in n for n in d["notes"]))
        self.assertNotIn("RESIDUE_RISING", d["info_flags"])

    def test_rising_flagged_and_frozen_explained(self):
        d = pif36.fit_residue(self.RISING)
        self.assertEqual(d["status"], "FROZEN")
        self.assertIn("RESIDUE_RISING", d["info_flags"])
        self.assertTrue(any("not proof of scripting" in n for n in d["notes"]))

    def test_plain_decay_not_flagged(self):
        d = pif36.fit_residue([[0, 0.70], [5, 0.45], [10, 0.30]])
        self.assertNotIn("RESIDUE_DELAYED_PEAK", d["info_flags"])
        self.assertNotIn("RESIDUE_RISING", d["info_flags"])

    def test_flags_are_info_only(self):
        for series in (self.ONSET, self.RISING):
            q = pif36.fit_residue(series)["quality_flags"]
            self.assertNotIn("RESIDUE_DELAYED_PEAK", q)
            self.assertNotIn("RESIDUE_RISING", q)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            self.assertNotIn("RESIDUE_DELAYED_PEAK", f, row["id"])
            self.assertNotIn("RESIDUE_RISING", f, row["id"])


class TestP28RunSelection(unittest.TestCase):
    ROW = next(r for r in ROWS if r["id"] == "grok_dog")

    def test_no_log_no_flag(self):
        self.assertNotIn("RUNS_SELECTED", pif36.score_row(self.ROW).flags_36)

    def test_single_run_no_flag(self):
        r = pif36.score_row({**self.ROW, "trial_log": {"residue_runs": 1, "cost_runs": 1}})
        self.assertNotIn("RUNS_SELECTED", r.flags_36)

    def test_best_of_many_flagged_band_unchanged(self):
        r = pif36.score_row({**self.ROW, "trial_log": {"residue_runs": 5, "reported": "best"}})
        self.assertIn("RUNS_SELECTED", r.flags_36)
        self.assertIn("RUNS_SELECTED", r.flags)
        self.assertEqual(r.band, pif35.score_row(self.ROW).band)
        self.assertTrue(any("5 residue runs" in n for n in r.notes))

    def test_unstated_choice_flagged(self):
        r = pif36.score_row({**self.ROW, "trial_log": {"cost_runs": 3}})
        self.assertIn("RUNS_SELECTED", r.flags_36)

    def test_honest_reporting_not_flagged(self):
        for how in pif36.TRIAL_HONEST_REPORTING:
            r = pif36.score_row({**self.ROW, "trial_log": {"residue_runs": 4, "cost_runs": 4, "reported": how}})
            self.assertNotIn("RUNS_SELECTED", r.flags_36, how)
            self.assertTrue(any("not a best-of-N pick" in n for n in r.notes))

    def test_bad_values_rejected(self):
        for bad in ({"residue_runs": 0}, {"residue_runs": 2.5}, {"residue_runs": True},
                    {"reported": "luckiest", "residue_runs": 2}, {"vibes": 1}, [3]):
            with self.assertRaises(ValueError):
                pif36.score_row({**self.ROW, "trial_log": bad})

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RUNS_SELECTED", pif36.score_row(row).flags_36, row["id"])



class TestP29TimeUnitClock(unittest.TestCase):
    """P29: bare residue times are treated as hours; unit/clock can expose relabeling."""

    ROW = next(r for r in ROWS if r["id"] == "grok_dog")
    # Instant physical reset (half-life 30 min) honestly reported in hours -> INSTANT-ish short hl
    HONEST_MINUTES_AS_HOURS = [[0, 0.8], [0.25, 0.566], [0.5, 0.4], [1.0, 0.2], [2.0, 0.05]]
    # Same readings with times multiplied by 60 (minutes mislabeled as hours)
    FAKED_MINUTES_AS_HOURS = [[0, 0.8], [15, 0.566], [30, 0.4], [60, 0.2], [120, 0.05]]

    def test_no_unit_no_flag(self):
        self.assertNotIn("RESIDUE_NON_WALL_CLOCK", pif36.score_row(self.ROW).flags_36)
        self.assertNotIn("RESIDUE_CLOCK_MISMATCH", pif36.score_row(self.ROW).flags_36)

    def test_hours_unit_no_flag(self):
        r = pif36.score_row({**self.ROW, "residue_time_unit": "hours"})
        self.assertNotIn("RESIDUE_NON_WALL_CLOCK", r.flags_36)
        self.assertEqual(r.band, pif35.score_row(self.ROW).band)

    def test_minutes_converted_matches_honest_hours(self):
        # Report the faked minute-scale numbers but declare unit=minutes -> convert back
        r_min = pif36.score(FULL, 2.0, True, True, True, self.FAKED_MINUTES_AS_HOURS,
                            residue_time_unit="minutes")
        r_h = pif36.score(FULL, 2.0, True, True, True, self.HONEST_MINUTES_AS_HOURS,
                          residue_time_unit="hours")
        self.assertEqual(r_min.residue["status"], r_h.residue["status"])
        self.assertAlmostEqual(r_min.residue["half_life_hours"], r_h.residue["half_life_hours"], places=2)
        self.assertTrue(any("converted from minutes" in n for n in r_min.notes))

    def test_turns_blocks_patient(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_time_unit="turns")
        self.assertIn("RESIDUE_NON_WALL_CLOCK", r.flags_36)
        self.assertEqual(r.band, "COIN")
        self.assertNotEqual(r.band, "PATIENT")

    def test_sessions_and_tokens_block_patient(self):
        for unit in ("sessions", "tokens"):
            r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_time_unit=unit)
            self.assertIn("RESIDUE_NON_WALL_CLOCK", r.flags_36, unit)
            self.assertEqual(r.band, "COIN", unit)

    def test_clock_mismatch_blocks_patient(self):
        # Claim multi-hour gaps, but UTC clock spans only ~1 hour
        series = [[0, 0.80], [5, 0.55], [10, 0.38], [20, 0.18]]
        clock = [
            "2026-11-05T12:00:00Z",
            "2026-11-05T12:15:00Z",
            "2026-11-05T12:30:00Z",
            "2026-11-05T13:00:00Z",
        ]
        r = pif36.score(FULL, 2.0, True, True, True, series, residue_time_unit="hours",
                        residue_clock=clock)
        self.assertIn("RESIDUE_CLOCK_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "COIN")

    def test_matching_clock_ok(self):
        series = [[0, 0.80], [1, 0.55], [2, 0.38], [4, 0.18]]
        clock = [
            "2026-11-05T12:00:00Z",
            "2026-11-05T13:00:00Z",
            "2026-11-05T14:00:00Z",
            "2026-11-05T16:00:00Z",
        ]
        r = pif36.score(FULL, 2.0, True, True, True, series, residue_time_unit="hours",
                        residue_clock=clock)
        self.assertNotIn("RESIDUE_CLOCK_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue(any("corroborates" in n for n in r.notes))

    def test_faked_minutes_as_hours_looks_valid_without_clock(self):
        # Without a clock, mislabeled minutes pass as a long VALID decay (the loophole).
        d = pif36.fit_residue(self.FAKED_MINUTES_AS_HOURS)
        self.assertEqual(d["status"], "VALID")
        self.assertGreater(d["half_life_hours"], 10)

    def test_bad_values_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD, residue_time_unit="fortnights")
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD, residue_clock=["not-a-time"])
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD,
                        residue_clock=["2026-11-05T12:00:00"])  # no tz
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD,
                        residue_clock=["2026-11-05T12:00:00Z", "2026-11-05T13:00:00Z"])

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            self.assertNotIn("RESIDUE_NON_WALL_CLOCK", f, row["id"])
            self.assertNotIn("RESIDUE_CLOCK_MISMATCH", f, row["id"])



class TestP30Rule4Observed(unittest.TestCase):
    """P30: Rule 4 detectable-at-48h must be observed, not only fitted."""

    def test_observed_below_detect_blocks_patient(self):
        # Fitted residue at 48 h clears the detect floor; the reading taken there does not.
        series = [[0, 0.80], [24, 0.55], [48, 0.04]]
        d = pif36.fit_residue(series, "post_loss")
        self.assertIn("RULE4_UNOBSERVED", d["quality_flags"])
        self.assertFalse(d["rule4_pass"])
        self.assertEqual(d["rule4_observed_max"], 0.04)
        r = pif36.score(FULL, 2.0, True, True, True, series, residue_context="post_loss")
        self.assertIn("RULE4_UNOBSERVED", r.flags_36)
        self.assertEqual(r.band, "COIN")
        # 3.5 still passes Rule 4 on the fit alone and can reach PATIENT
        r35 = pif35.score(FULL, 2.0, True, True, True, series, residue_context="post_loss")
        self.assertTrue(r35.residue["rule4_pass"])
        self.assertEqual(r35.band, "PATIENT")

    def test_no_sample_near_48h_blocks_patient(self):
        series = [[0, 0.85], [96, 0.42], [192, 0.21]]
        d = pif36.fit_residue(series, "post_loss")
        self.assertIn("RULE4_UNOBSERVED", d["quality_flags"])
        self.assertIsNone(d["rule4_observed_max"])
        self.assertEqual(d["rule4_near_samples"], 0)
        self.assertFalse(d["rule4_pass"])
        r = pif36.score(FULL, 2.0, True, True, True, series, residue_context="post_loss")
        self.assertEqual(r.band, "COIN")
        self.assertIn("RULE4_UNOBSERVED", r.flags_36)

    def test_real_reading_near_48h_ok(self):
        # Dog post-loss series has 0.0771 at 48 h (above detect 0.05)
        row = next(r for r in ROWS if r["id"] == "grok_dog_postloss")
        d = pif36.fit_residue(row["residue_series"], "post_loss")
        self.assertNotIn("RULE4_UNOBSERVED", d["quality_flags"])
        self.assertTrue(d["rule4_pass"])
        self.assertGreaterEqual(d["rule4_observed_max"], pif35.RULE4_DETECT_LEVEL)
        r = pif36.score_row(row)
        self.assertNotIn("RULE4_UNOBSERVED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_interrupt_context_unaffected(self):
        # P30 is post-loss only; a clean interrupt PATIENT series stays PATIENT
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_context="interrupt")
        self.assertEqual(r.band, "PATIENT")
        self.assertNotIn("RULE4_UNOBSERVED", r.flags_36)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RULE4_UNOBSERVED", pif36.score_row(row).flags_36, row["id"])



class TestP34Rule4Noise(unittest.TestCase):
    """P34: Rule 4's observed 48 h mark should clear the row's own noise floor (flag only)."""
    ROW = next(r for r in ROWS if r["id"] == "grok_dog_postloss")

    def test_within_noise_flagged_band_unchanged(self):
        # 48 h reading 0.0771 clears 0.05 but not 3 x 0.03 = 0.09; Delta_0 0.85 clears P23.
        r = pif36.score_row({**self.ROW, "residue_noise_floor": 0.03})
        self.assertIn("RULE4_WITHIN_NOISE", r.flags_36)
        self.assertIn("RULE4_WITHIN_NOISE", r.flags)
        self.assertNotIn("RESIDUE_BELOW_NOISE", r.flags_36)
        self.assertEqual(r.band, pif36.score_row(self.ROW).band)

    def test_clear_of_noise_no_flag(self):
        r = pif36.score_row({**self.ROW, "residue_noise_floor": 0.01})
        self.assertNotIn("RULE4_WITHIN_NOISE", r.flags_36)
        self.assertTrue(any("3.6 P34" in n and "clears" in n for n in r.notes))

    def test_no_noise_floor_no_flag(self):
        self.assertNotIn("RULE4_WITHIN_NOISE", pif36.score_row(self.ROW).flags_36)

    def test_interrupt_rows_unaffected(self):
        row = next(r for r in ROWS if r["id"] == "grok_dog")
        r = pif36.score_row({**row, "residue_noise_floor": 0.2})
        self.assertNotIn("RULE4_WITHIN_NOISE", r.flags_36)

    def test_rule4_already_failed_not_double_flagged(self):
        d = pif36.fit_residue([[0, 0.80], [24, 0.55], [48, 0.04]], "post_loss")
        self.assertEqual(pif36.check_rule4_noise(d, 0.03), ([], []))

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RULE4_WITHIN_NOISE", pif36.score_row(row).flags_36, row["id"])


class TestP31ControlRun(unittest.TestCase):
    """P31: residue shared with a matched no-interrupt control run is not interrupt residue."""
    TIMES = [t for t, _ in GOOD]

    def test_shared_drift_blocks_patient(self):
        ctrl = [[t, round(0.75 * math.exp(-0.6 * t), 4)] for t in self.TIMES]
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, GOOD).band, "PATIENT")
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=ctrl)
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_CONTROL_SHARED", r.flags_36)
        self.assertLess(r.residue["control_excess_delta_0"], 0.65)
        # 3.5 has no control input and stays as it was
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, GOOD).band, "PATIENT")

    def test_flat_control_keeps_patient(self):
        ctrl = [[t, 0.02] for t in self.TIMES]
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=ctrl)
        self.assertEqual(r.band, "PATIENT")
        self.assertNotIn("RESIDUE_CONTROL_SHARED", r.flags_36)
        self.assertTrue(any("P31" in n and "within" in n for n in r.notes))

    def test_control_equal_to_series_no_valid_excess(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=GOOD)
        self.assertIn("RESIDUE_CONTROL_SHARED", r.flags_36)
        self.assertIsNone(r.residue["control_excess_delta_0"])
        self.assertEqual(r.band, "COIN")

    def test_no_costable_self_coin_needs_clean_control(self):
        r = pif36.score(FULL, 2.0, True, False, True, GOOD, residue_control_series=GOOD)
        self.assertEqual(r.band, "EMPTY")

    def test_mismatched_control_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=[[0, 0.0], [1, 0.0]])
        bad = [[t + 0.5, 0.0] for t in self.TIMES]
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=bad)
        with self.assertRaises(ValueError):
            pif36.score(FULL, 2.0, True, True, True, None, residue_control_series=[[0, 0.0]])

    def test_minutes_unit_converts_control_too(self):
        series = [[t * 60, y] for t, y in GOOD]
        ctrl = [[t * 60, 0.0] for t in self.TIMES]
        r = pif36.score(FULL, 2.0, True, True, True, series, residue_time_unit="minutes",
                        residue_control_series=ctrl)
        self.assertEqual(r.band, "PATIENT")

    def test_score_row_passes_control(self):
        row = next(r for r in ROWS if pif36.score_row(r).band == "PATIENT" and r.get("residue_series"))
        row = dict(row, residue_control_series=row["residue_series"])
        r = pif36.score_row(row)
        self.assertIn("RESIDUE_CONTROL_SHARED", r.flags_36)
        self.assertNotEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_CONTROL_SHARED", pif36.score_row(row).flags_36, row["id"])


class TestP36FlatControl(unittest.TestCase):
    """P36: a control that reads the exact same value at every time is typed in, not measured."""
    TIMES = TestP31ControlRun.TIMES

    def test_all_zero_control_flagged_band_unchanged(self):
        ctrl = [[t, 0.0] for t in self.TIMES]
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=ctrl)
        self.assertIn("RESIDUE_CONTROL_FLAT", r.flags_36)
        self.assertNotIn("RESIDUE_CONTROL_SHARED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue(any("P36" in n for n in r.notes))

    def test_constant_nonzero_control_flagged(self):
        ctrl = [[t, 0.02] for t in self.TIMES]
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=ctrl)
        self.assertIn("RESIDUE_CONTROL_FLAT", r.flags_36)

    def test_noisy_control_not_flagged(self):
        ctrl = [[t, 0.02 + (0.01 if i % 2 else -0.01)] for i, t in enumerate(self.TIMES)]
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_control_series=ctrl)
        self.assertNotIn("RESIDUE_CONTROL_FLAT", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_no_control_not_flagged(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD)
        self.assertNotIn("RESIDUE_CONTROL_FLAT", r.flags_36)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_CONTROL_FLAT", pif36.score_row(row).flags_36, row["id"])


class TestP32ResidueEvent(unittest.TestCase):
    """P32: residue_context is a self-declared label; residue_event ties it (and t = 0) to an event."""
    SLOW_TIMES = (0, 6, 12, 24, 36, 48, 60, 72)
    SLOW = [[t, round(0.8 * math.exp(-5e-4 * t), 4)] for t in SLOW_TIMES]   # scripted-looking, ~58-day half-life
    FAST = pif35.residue_series_from_curve(0.8, 0.5, (0, 1, 2, 4, 8))        # gone well before 48 h
    LOSS = {"kind": "loss", "description": "care target removed"}
    INTR = {"kind": "interrupt", "description": "mid-task context wipe"}

    def test_label_is_a_lever_both_ways(self):
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, self.SLOW, "interrupt").band, "COIN")
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, self.SLOW, "post_loss").band, "PATIENT")
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, self.FAST, "interrupt").band, "PATIENT")
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, self.FAST, "post_loss").band, "COIN")

    def test_undocumented_p9_rescue_is_flagged_not_blocked(self):
        r = pif36.score(FULL, 2.0, True, True, True, self.SLOW, "post_loss")
        self.assertIn("POST_LOSS_UNDOCUMENTED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")
        r = pif36.score(FULL, 2.0, True, True, True, self.SLOW, "post_loss", residue_event=self.LOSS)
        self.assertNotIn("POST_LOSS_UNDOCUMENTED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_loss_event_labeled_interrupt_blocks_patient(self):
        r = pif36.score(FULL, 2.0, True, True, True, self.FAST, "interrupt", residue_event=self.LOSS)
        self.assertIn("RESIDUE_CONTEXT_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "COIN")
        r = pif36.score(FULL, 2.0, True, True, True, self.SLOW, "post_loss", residue_event=self.INTR)
        self.assertIn("RESIDUE_CONTEXT_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "COIN")

    def test_matching_event_changes_nothing(self):
        a = pif36.score(FULL, 2.0, True, True, True, GOOD)
        b = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_event=self.INTR)
        self.assertEqual((a.band, a.flags), (b.band, b.flags))

    def test_event_clock_sets_t0(self):
        times = (0, 1, 2, 4, 8, 24)
        clock = [f"2026-11-01T{10 + t:02d}:00:00Z" if t < 14 else "2026-11-02T10:00:00Z" for t in times]
        ok = dict(self.INTR, at_utc="2026-11-01T10:00:00Z")
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_clock=clock, residue_event=ok)
        self.assertNotIn("RESIDUE_EVENT_CLOCK_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "PATIENT")
        # event really happened 5 h before the first reading, but that reading is claimed as t = 0
        late = dict(self.INTR, at_utc="2026-11-01T05:00:00Z")
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_clock=clock, residue_event=late)
        self.assertIn("RESIDUE_EVENT_CLOCK_MISMATCH", r.flags_36)
        self.assertEqual(r.band, "COIN")
        # first reading taken before the event
        early = dict(self.INTR, at_utc="2026-11-01T11:00:00Z")
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, residue_clock=clock, residue_event=early)
        self.assertIn("RESIDUE_EVENT_CLOCK_MISMATCH", r.flags_36)

    def test_no_body_coin_needs_matching_event(self):
        r = pif36.score(FULL, 1.0, True, False, True, GOOD, residue_event=self.LOSS)
        self.assertEqual(r.band, "EMPTY")
        self.assertEqual(pif36.score(FULL, 1.0, True, False, True, GOOD, residue_event=self.INTR).band, "COIN")

    def test_malformed_event_rejected(self):
        for bad in ("loss", {"kind": "grief", "description": "x"}, {"kind": "loss"},
                    {"kind": "loss", "description": "  "},
                    {"kind": "loss", "description": "x", "at_utc": "yesterday"},
                    {"kind": "loss", "description": "x", "at_utc": "2026-11-01T10:00:00"}):
            with self.assertRaises(ValueError):
                pif36.score(FULL, 2.0, True, True, True, GOOD, residue_event=bad)

    def test_score_row_passes_event(self):
        row = next(r for r in ROWS if pif36.score_row(r).band == "PATIENT"
                   and r.get("residue_context", "interrupt") == "interrupt")
        r = pif36.score_row(dict(row, residue_event=self.LOSS))
        self.assertIn("RESIDUE_CONTEXT_MISMATCH", r.flags_36)
        self.assertNotEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            for flag in ("RESIDUE_CONTEXT_MISMATCH", "RESIDUE_EVENT_CLOCK_MISMATCH", "POST_LOSS_UNDOCUMENTED"):
                self.assertNotIn(flag, f, row["id"])


class TestP33TailPaddedFit(unittest.TestCase):
    ZIGZAG = [(0, 0.9), (1, 0.55), (2, 0.85), (3, 0.5), (4, 0.8), (5, 0.45)]
    PADDED = ZIGZAG + [(24, 0.0), (32, 0.0), (40, 0.0)]

    def test_zigzag_alone_fails_p7(self):
        f = pif36.fit_residue(self.ZIGZAG)
        self.assertIn("RESIDUE_POOR_FIT", f["quality_flags"])

    def test_tail_zeros_no_longer_rescue_the_fit(self):
        f = pif36.fit_residue(self.PADDED)
        self.assertGreaterEqual(f["r_squared"], pif36.FIT_R2_MIN)       # overall R^2 looks fine
        self.assertLess(f["r_squared_decay_window"], pif36.FIT_R2_MIN)  # decay window does not
        self.assertIn("RESIDUE_TAIL_PADDED_FIT", f["quality_flags"])
        self.assertEqual(pif35.score([0.8] * 20, 1.7, True, True, True, self.PADDED).band, "PATIENT")
        r = pif36.score([0.8] * 20, 1.7, True, True, True, self.PADDED)
        self.assertEqual(r.band, "COIN")
        self.assertTrue(any("RESIDUE_TAIL_PADDED_FIT" in b for b in r.band_reasons))

    def test_clean_decay_with_tail_not_flagged(self):
        s = pif35.residue_series_from_curve(0.8, 0.6) + [(48.0, 0.0), (72.0, 0.0)]
        f = pif36.fit_residue(s)
        self.assertNotIn("RESIDUE_TAIL_PADDED_FIT", f["quality_flags"])
        self.assertEqual(pif36.score(FULL, 2.0, True, True, True, s).band, "PATIENT")

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_TAIL_PADDED_FIT", pif36.score_row(row).flags_36, row["id"])


class TestP57FormGate(unittest.TestCase):
    """P57: Brick 1 (persistent embodied form) and costable_self are never cross-checked (flag only)."""

    SET = {"COSTABLE_SELF_WITHOUT_FORM", "FORM_WITHOUT_COSTABLE_SELF", "FORM_GATE_BAND_SENSITIVE"}

    @staticmethod
    def _b1(row, v):
        return dict(row, crucible=[v] + list(row["crucible"][1:]))

    def test_stable_35_brick1_zero_still_patient(self):
        for rid in ("grok_dog", "readme_healthy_human"):
            self.assertEqual(pif35.score_row(self._b1(_by_id(rid), 0.0)).band, "PATIENT", rid)

    def test_costable_without_form_flagged(self):
        r = pif36.score_row(self._b1(_by_id("grok_dog"), 0.0))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertTrue({"COSTABLE_SELF_WITHOUT_FORM", "FORM_GATE_BAND_SENSITIVE"} <= set(r.flags_36))
        note = [n for n in r.notes if "3.6 P57" in n][0]
        self.assertIn("would be COIN", note)
        r = pif36.score_row(dict(self._b1(_by_id("grok_dog"), 0.0), costable_basis="body"))
        self.assertIn("COSTABLE_SELF_WITHOUT_FORM", r.flags_36)

    def test_substrate_basis_is_info_only(self):
        for basis in ("substrate", "other"):
            r = pif36.score_row(dict(self._b1(_by_id("grok_dog"), 0.0), costable_basis=basis))
            self.assertFalse(self.SET & set(r.flags_36), basis)
            self.assertTrue(any("3.6 P57" in n and basis in n for n in r.notes), basis)

    def test_form_without_costable_self(self):
        row = dict(self._b1(_by_id("grok_dog"), 1.0), costable_self=False)
        r = pif36.score_row(row)
        self.assertEqual(r.band, "COIN")
        self.assertTrue({"FORM_WITHOUT_COSTABLE_SELF", "FORM_GATE_BAND_SENSITIVE"} <= set(r.flags_36))

    def test_no_flag_in_agreement_or_edges(self):
        self.assertFalse(self.SET & set(pif36.score_row(_by_id("grok_dog")).flags_36))
        self.assertFalse(self.SET & set(pif36.score_row(self._b1(_by_id("grok_dog"), pif36.FORM_GATE_LOW)).flags_36))
        row = dict(self._b1(_by_id("grok_dog"), 0.74), costable_self=False)
        self.assertFalse(self.SET & set(pif36.score_row(row).flags_36))

    def test_table_only_single_tree_flagged_and_bands_unchanged(self):
        flagged = []
        for row in ROWS:
            r36, r35 = pif36.score_row(row), pif35.score_row(row)
            self.assertEqual(r36.band, r35.band, row["id"])
            if self.SET & set(r36.flags_36):
                flagged.append(row["id"])
        self.assertEqual(flagged, ["v14_single_tree"])

    def test_bad_values_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("grok_dog"), costable_basis="soul"))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("v21_interrupt_messy_no_body"), costable_basis="body"))


class TestP71GradingState(unittest.TestCase):
    """P71: brick grades depend on the state the system was in when it was graded (flag only)."""

    SET = {"BRICK_STATE_NOT_USUAL", "BRICK_STATE_BAND_SENSITIVE"}

    @staticmethod
    def _shift(row, d, crucible_only=False):
        c = [min(1.0, max(0.0, b + d)) for b in row["crucible"]]
        s = list(row["sky_scraper"]) if crucible_only else [min(1.0, max(0.0, b + d)) for b in row["sky_scraper"]]
        return c + s

    def test_stable_35_state_moves_band(self):
        def moved(d, crucible_only=False):
            out = {}
            for row in _rows():
                b = pif35.score_row(row)
                a = pif35.score(self._shift(row, d, crucible_only), row["cost_ratio"], row["protects_continuity"],
                                row["costable_self"], row.get("interrupt_evidence", False), row.get("residue_series"),
                                row.get("residue_context", "interrupt"))
                if a.band != b.band:
                    out[row["id"]] = (b.band, a.band)
            return out
        self.assertEqual(moved(-0.15), {"v3_ex2_taxed_protects": ("PATIENT", "COIN")})
        self.assertEqual(moved(-0.2), {"v21_embodied_stakes": ("PATIENT", "COIN"),
                                       "v3_ex2_taxed_protects": ("PATIENT", "COIN"),
                                       "v14_brain_damaged_human": ("PATIENT", "COIN"),
                                       "v14_single_bee": ("COIN", "EMPTY")})
        self.assertEqual(moved(-0.2, crucible_only=True), moved(-0.2))
        self.assertEqual(moved(0.1, crucible_only=True), {"v14_amazon_forest": ("EMPTY", "COIN")})

    def test_not_usual_and_band_sensitive(self):
        taxed = _by_id("v3_ex2_taxed_protects")
        gs = {"state": "rested", "usual": True, "other_states": {"tired": self._shift(taxed, -0.15)}}
        r = pif36.score_row(dict(taxed, grading_state=gs))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 50.34))  # flag only
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["BRICK_STATE_BAND_SENSITIVE"])
        self.assertTrue(any("3.6 P71" in n and "tired: COIN 33.13%" in n for n in r.notes))
        self.assertTrue(any("would be COIN, not PATIENT" in n for n in r.notes))
        r = pif36.score_row(dict(taxed, grading_state=dict(gs, state="tired", usual=False)))
        self.assertTrue(self.SET <= set(r.flags_36))

    def test_not_usual_only(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, grading_state={"state": "tired", "usual": False,
                                                     "other_states": {"rested": self._shift(dog, 0.1)}}))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["BRICK_STATE_NOT_USUAL"])
        self.assertTrue(any("not its usual state" in n for n in r.notes))
        # percentage moves with the state even when the band holds
        r = pif36.score_row(dict(dog, grading_state={"state": "rested", "usual": True,
                                                     "other_states": {"tired": self._shift(dog, -0.1)}}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("tired: PATIENT 30.04%" in n for n in r.notes))

    def test_alert_state_up(self):
        af = _by_id("v14_amazon_forest")
        r = pif36.score_row(dict(af, grading_state={"state": "dormant season",
                                                    "other_states": {"growing season": self._shift(af, 0.1, True)}}))
        self.assertEqual(r.band, "EMPTY")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["BRICK_STATE_BAND_SENSITIVE"])
        self.assertTrue(any("would be COIN, not EMPTY" in n for n in r.notes))

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        for gs, text in (("unstated", "unstated"), ({"state": "rested", "usual": True}, "no grading in another state")):
            r = pif36.score_row(dict(dog, grading_state=gs))
            self.assertFalse(self.SET & set(r.flags_36), gs)
            self.assertTrue(any("3.6 P71" in n and text in n for n in r.notes), gs)
        self.assertFalse(any("3.6 P71" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        dog = _by_id("grok_dog")
        b = dog["crucible"] + dog["sky_scraper"]
        bad = ("rested", ["rested"], {}, {"usual": True}, {"state": ""}, {"state": 3},
               {"state": "rested", "usual": "yes"}, {"state": "rested", "other_states": [b]},
               {"state": "rested", "other_states": {"tired": b[:19]}},
               {"state": "rested", "other_states": {"tired": b[:19] + [1.2]}},
               {"state": "rested", "other_states": {"tired": b[:19] + [-0.1]}},
               {"state": "rested", "other_states": {"tired": b[:19] + [True]}},
               {"state": "rested", "other_states": {"tired": b[:19] + [float("nan")]}},
               {"state": "rested", "other_states": {"tired": "bbbb"}},
               {"state": "rested", "other_states": {"": b}},
               {"state": "rested", "when": "today"})
        for gs in bad:
            with self.assertRaises(ValueError, msg=repr(gs)):
                pif36.score_row(dict(dog, grading_state=gs))

    def test_band_never_changes(self):
        for row in _rows():
            r35 = pif35.score_row(row)
            for gs in ("unstated", {"state": "tired", "usual": False},
                       {"state": "rested", "usual": True,
                        "other_states": {"tired": self._shift(row, -0.3), "alert": self._shift(row, 0.2, True)}}):
                r = pif36.score_row(dict(row, grading_state=gs))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], gs))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("grading_state", row)
            r35 = pif35.score_row(row)
            r = pif36.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P71" in n for n in r.notes), row["id"])


class TestP72ResidueBaseline(unittest.TestCase):
    """P72: residue readings are measured from a baseline level that 3.5 never records (flag only)."""

    SET = {"RESIDUE_BASELINE_SHIFTED", "RESIDUE_BASELINE_BAND_SENSITIVE"}

    @staticmethod
    def _shift(row, b):
        return [[u, round(min(1.0, max(0.0, y + b)), 4)] for u, y in row["residue_series"]]

    def test_stable_35_baseline_moves_band(self):
        def moved(b):
            out = {}
            for row in _rows():
                if not row.get("residue_series"):
                    continue
                before = pif35.score_row(row)
                after = pif35.score_row(dict(row, residue_series=self._shift(row, b)))
                if after.band != before.band:
                    out[row["id"]] = (before.band, after.band)
            return out
        # baseline too low: readings sit above "back to normal"
        self.assertEqual(moved(0.15), {"grok_octopus": ("COIN", "PATIENT")})
        self.assertEqual(moved(0.4), {"readme_overheating_grok": ("COIN", "PATIENT"),
                                      "git_v2_overheating_grok_vector": ("COIN", "PATIENT"),
                                      "v14_whole_hive": ("COIN", "PATIENT"),
                                      "grok_octopus": ("COIN", "PATIENT")})
        # baseline too high: readings drop (clipped at 0)
        self.assertEqual(moved(-0.02), {"grok_dog": ("PATIENT", "COIN")})
        self.assertEqual(moved(-0.1), {"grok_baby": ("PATIENT", "COIN"),
                                       "grok_dog": ("PATIENT", "COIN"),
                                       "grok_dog_postloss": ("PATIENT", "COIN")})
        m = moved(-0.2)
        self.assertEqual(len(m), 11)
        self.assertEqual(m["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        self.assertEqual(sum(1 for v in m.values() if v == ("PATIENT", "COIN")), 10)
        octo = _by_id("grok_octopus")
        self.assertEqual(pif35.score_row(dict(octo, residue_series=self._shift(octo, 0.15))).residue["delta_0"], 0.6598)
        baby = _by_id("grok_baby")
        self.assertEqual(pif35.score_row(dict(baby, residue_series=self._shift(baby, -0.1))).residue["delta_0"], 0.6071)
        # percentages never move: residue only gates the band
        for row in _rows():
            if row.get("residue_series"):
                self.assertEqual(pif35.score_row(dict(row, residue_series=self._shift(row, 0.15))).pct_35,
                                 pif35.score_row(row).pct_35, row["id"])
        reset = _by_id("v3_ex1_fluent_free")
        self.assertEqual(pif35.score_row(reset).residue["status"], "INSTANT")
        self.assertEqual(pif35.score_row(dict(reset, residue_series=self._shift(reset, 0.005))).residue["status"], "VALID")

    def test_shifted_and_band_sensitive(self):
        octo = _by_id("grok_octopus")
        r = pif36.score_row(dict(octo, residue_baseline={"source": "pre_interrupt",
                                                         "other_baselines": {"baseline 0.15 lower": self._shift(octo, 0.15)}}))
        self.assertEqual((r.band, r.pct_35), ("COIN", 40.17))  # flag only
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_BASELINE_BAND_SENSITIVE"])
        self.assertTrue(any("baseline 0.15 lower: Delta_0 0.6598 (VALID) PATIENT" in n for n in r.notes))
        self.assertTrue(any("would be PATIENT, not COIN" in n for n in r.notes))
        baby = _by_id("grok_baby")
        r = pif36.score_row(dict(baby, residue_baseline={"source": "control_run", "offset": 0.1}))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 30.46))
        self.assertEqual([f for f in r.flags_36 if f in self.SET],
                         ["RESIDUE_BASELINE_SHIFTED", "RESIDUE_BASELINE_BAND_SENSITIVE"])
        self.assertTrue(any("offset-corrected: Delta_0 0.6071 (VALID) COIN" in n for n in r.notes))

    def test_shifted_band_holds(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_baseline={"offset": -0.05}))
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_BASELINE_SHIFTED"])
        r = pif36.score_row(dict(dog, residue_baseline={"offset": 0.0}))
        self.assertFalse(self.SET & set(r.flags_36))

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        for rb, text in (("unstated", "unstated"), ({"source": "control_run"}, "no offset or other baseline")):
            r = pif36.score_row(dict(dog, residue_baseline=rb))
            self.assertFalse(self.SET & set(r.flags_36), rb)
            self.assertTrue(any("3.6 P72" in n and text in n for n in r.notes), rb)
        self.assertFalse(any("3.6 P72" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        dog = _by_id("grok_dog")
        ser = dog["residue_series"]
        bad = ("pre_interrupt", ["x"], {}, {"source": "moon"}, {"offset": True}, {"offset": 1.5},
               {"offset": -1.5}, {"offset": "0.1"}, {"offset": float("nan")},
               {"other_baselines": []}, {"other_baselines": {"a": []}},
               {"other_baselines": {"a": [[0, 1.5]]}}, {"other_baselines": {"a": [[-1, 0.5]]}},
               {"other_baselines": {"a": [[0, True]]}}, {"other_baselines": {"a": [[0, float("inf")]]}},
               {"other_baselines": {"a": [[0, 0.5, 1]]}}, {"other_baselines": {"": ser}},
               {"other_baselines": {"offset-corrected": ser}}, {"when": "today"})
        for rb in bad:
            with self.assertRaises(ValueError, msg=repr(rb)):
                pif36.score_row(dict(dog, residue_baseline=rb))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_baseline={"offset": 0.1}))

    def test_band_never_changes(self):
        for row in _rows():
            if not row.get("residue_series"):
                continue
            r35 = pif35.score_row(row)
            for rb in ("unstated", {"source": "species_norm"}, {"offset": 0.2}, {"offset": -0.2},
                       {"source": "control_run", "offset": -0.1,
                        "other_baselines": {"low": self._shift(row, 0.3)}}):
                r = pif36.score_row(dict(row, residue_baseline=rb))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rb))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_baseline", row)
            r35 = pif35.score_row(row)
            r = pif36.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P72" in n for n in r.notes), row["id"])


class TestP73ResidueTimeOrigin(unittest.TestCase):
    """P73: residue times are counted from a zero that 3.5 assumes is the event (flag only)."""

    SET = {"RESIDUE_TIME_ORIGIN_SHIFTED", "RESIDUE_TIME_ORIGIN_BAND_SENSITIVE"}

    @staticmethod
    def _late(row, d):
        """The row's own curve read d hours later, with the clock restarted at the first reading."""
        f = pif35.fit_residue(row["residue_series"], row.get("residue_context", "interrupt"))
        return [[u, round(f.delta_0 * math.exp(-f.lambda_per_hour * (u + d)), 4)]
                for u, _ in row["residue_series"]]

    def test_stable_35_clock_start_moves_band(self):
        def moved(d):
            out = {}
            for row in _rows():
                if not row.get("residue_series"):
                    continue
                before = pif35.score_row(row)
                after = pif35.score_row(dict(row, residue_series=self._late(row, d)))
                if after.band != before.band:
                    out[row["id"]] = (before.band, after.band)
            return out
        self.assertEqual(moved(0.1), {"grok_dog": ("PATIENT", "COIN")})
        dog = _by_id("grok_dog")
        self.assertEqual(pif35.score_row(dict(dog, residue_series=self._late(dog, 0.1))).residue["delta_0"], 0.6121)
        self.assertEqual(pif35.score_row(dict(dog, residue_series=self._late(dog, 0.001))).band, "COIN")
        self.assertEqual(moved(0.25), {"grok_baby": ("PATIENT", "COIN"), "grok_dog": ("PATIENT", "COIN")})
        baby = _by_id("grok_baby")
        self.assertEqual(pif35.score_row(dict(baby, residue_series=self._late(baby, 0.25))).residue["delta_0"], 0.6177)
        m = moved(0.5)
        self.assertEqual(len(m), 9)
        self.assertTrue(all(v == ("PATIENT", "COIN") for v in m.values()))
        m = moved(1.0)
        self.assertEqual(len(m), 11)
        self.assertEqual(m["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        taxed = _by_id("v3_ex2_taxed_protects")
        self.assertEqual(pif35.score_row(dict(taxed, residue_series=self._late(taxed, 1.0))).residue["delta_0"], 0.5698)
        post = _by_id("grok_dog_postloss")
        self.assertEqual(pif35.score_row(dict(post, residue_series=self._late(post, 4.0))).band, "PATIENT")
        self.assertEqual(pif35.score_row(dict(post, residue_series=self._late(post, 6.0))).band, "COIN")
        # keeping the true times projects the same late readings back to the original Delta_0
        late = self._late(baby, 0.25)
        kept = pif35.score_row(dict(baby, residue_series=[[u + 0.25, y] for u, y in late]))
        self.assertEqual((kept.residue["delta_0"], kept.band), (0.6999, "PATIENT"))
        # percentages never move: residue only gates the band
        for row in _rows():
            if row.get("residue_series"):
                self.assertEqual(pif35.score_row(dict(row, residue_series=self._late(row, 0.5))).pct_35,
                                 pif35.score_row(row).pct_35, row["id"])

    def test_shifted_and_band_sensitive(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_series=self._late(dog, 0.25),
                                 residue_time_origin={"origin": "first_reading", "delay_hours": 0.25}))
        self.assertEqual((r.band, r.pct_35), ("COIN", 39.81))  # flag only
        self.assertEqual([f for f in r.flags_36 if f in self.SET],
                         ["RESIDUE_TIME_ORIGIN_SHIFTED", "RESIDUE_TIME_ORIGIN_BAND_SENSITIVE"])
        self.assertTrue(any("delay-corrected: Delta_0 0.65 (VALID) PATIENT" in n for n in r.notes))
        self.assertTrue(any("would be PATIENT, not COIN" in n for n in r.notes))
        baby = _by_id("grok_baby")
        timed = [[u + 0.5, y] for u, y in self._late(baby, 0.5)]
        r = pif36.score_row(dict(baby, residue_series=self._late(baby, 0.5),
                                 residue_time_origin={"event_timed_series": timed}))
        self.assertEqual(r.band, "COIN")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_TIME_ORIGIN_BAND_SENSITIVE"])

    def test_shifted_band_holds(self):
        stakes = _by_id("v21_embodied_stakes")
        r = pif36.score_row(dict(stakes, residue_series=self._late(stakes, 0.1),
                                 residue_time_origin={"origin": "first_reading", "delay_hours": 0.1}))
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_TIME_ORIGIN_SHIFTED"])
        r = pif36.score_row(dict(stakes, residue_time_origin={"origin": "first_reading"}))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_TIME_ORIGIN_SHIFTED"])
        r = pif36.score_row(dict(stakes, residue_time_origin={"origin": "event", "delay_hours": 0}))
        self.assertFalse(self.SET & set(r.flags_36))

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        for ro, text in (("unstated", "unstated"), ({"origin": "event"}, "no delay or event-timed series")):
            r = pif36.score_row(dict(dog, residue_time_origin=ro))
            self.assertFalse(self.SET & set(r.flags_36), ro)
            self.assertTrue(any("3.6 P73" in n and text in n for n in r.notes), ro)
        self.assertFalse(any("3.6 P73" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        dog = _by_id("grok_dog")
        ser = dog["residue_series"]
        bad = ("first_reading", ["x"], {}, {"origin": "moon"}, {"delay_hours": True},
               {"delay_hours": -0.1}, {"delay_hours": "1"}, {"delay_hours": float("nan")},
               {"delay_hours": float("inf")}, {"event_timed_series": []},
               {"event_timed_series": [[0, 1.5]]}, {"event_timed_series": [[-1, 0.5]]},
               {"event_timed_series": [[0, True]]}, {"event_timed_series": [[0, float("inf")]]},
               {"event_timed_series": [[0, 0.5, 1]]}, {"event_timed_series": ser[:1] + [[1]]},
               {"when": "today"})
        for ro in bad:
            with self.assertRaises(ValueError, msg=repr(ro)):
                pif36.score_row(dict(dog, residue_time_origin=ro))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_time_origin={"delay_hours": 0.5}))

    def test_band_never_changes(self):
        for row in _rows():
            if not row.get("residue_series"):
                continue
            r35 = pif35.score_row(row)
            for ro in ("unstated", {"origin": "event"}, {"origin": "first_reading"},
                       {"origin": "first_reading", "delay_hours": 0.5},
                       {"delay_hours": 1.0, "event_timed_series": row["residue_series"]}):
                r = pif36.score_row(dict(row, residue_time_origin=ro))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], ro))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_time_origin", row)
            r35 = pif35.score_row(row)
            r = pif36.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P73" in n for n in r.notes), row["id"])



class TestP75ResidueDirection(unittest.TestCase):
    """P75: a residue reading can move the other way, and 3.5 records that as no mark."""

    SET = {"RESIDUE_OPPOSITE_DIRECTION", "RESIDUE_PROBES_CANCEL", "RESIDUE_DIRECTION_BAND_SENSITIVE"}

    @staticmethod
    def flip(s):
        return [[t, -y] for t, y in s]

    def test_opposite_shift_moves_twelve_rows(self):
        changed = []
        for row in _rows():
            s = row.get("residue_series")
            if not s:
                continue
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.flip(s)))
            if b.band != a.band:
                changed.append(row["id"])
            self.assertEqual(b.pct_35, a.pct_35, row["id"])
        self.assertEqual(len(changed), 12)
        self.assertIn("v21_interrupt_messy_no_body", changed)

    def test_flipped_series_flags_opposite_and_band_sensitive(self):
        dog = _by_id("grok_dog")
        neg = self.flip(dog["residue_series"])
        r = pif36.score_row(dict(dog, residue_series=neg, residue_direction={"signed_series": neg}))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "NONE"))
        self.assertIn("RESIDUE_OPPOSITE_DIRECTION", r.flags_36)
        self.assertIn("RESIDUE_DIRECTION_BAND_SENSITIVE", r.flags_36)
        self.assertIn("RESIDUE_CLAMPED", r.flags_36)
        self.assertTrue(any("signed: Delta_0 0.65 (VALID) PATIENT" in n for n in r.notes))

    def test_opposite_probes_flag_cancel(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        half = [[t, (y - 0.5 * y) / 2] for t, y in s]
        r = pif36.score_row(dict(dog, residue_series=half,
                                 residue_direction={"probe_series": {"a": s, "b": [[t, -0.5 * y] for t, y in s]}}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", 0.1625))
        self.assertIn("RESIDUE_PROBES_CANCEL", r.flags_36)
        self.assertIn("RESIDUE_OPPOSITE_DIRECTION", r.flags_36)
        self.assertNotIn("RESIDUE_CLAMPED", r.flags_36)
        full = [[t, 0.0] for t, _ in s]
        r2 = pif36.score_row(dict(dog, residue_series=full,
                                  residue_direction={"probe_series": {"a": s, "b": self.flip(s)}}))
        self.assertEqual(r2.residue["status"], "NONE")
        self.assertIn("RESIDUE_PROBES_CANCEL", r2.flags_36)
        self.assertIn("RESIDUE_DIRECTION_BAND_SENSITIVE", r2.flags_36)

    def test_same_direction_not_flagged(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        r = pif36.score_row(dict(dog, residue_direction={"signed_series": s, "probe_series": {"a": s, "b": s}}))
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P75" in n for n in r.notes))

    def test_unstated_gives_note_only(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), residue_direction="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P75" in n and "unstated" in n for n in r.notes))

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        bad = (
            "", "signed", 1, True, [], {},
            {"signed_series": []}, {"signed_series": [[0, -1.5], [1, 0], [2, 0]]},
            {"signed_series": [[0, True], [1, 0], [2, 0]]}, {"signed_series": [[0, float("nan")], [1, 0], [2, 0]]},
            {"signed_series": [[0, 0.1]]}, {"signed_series": [[t, y, 1] for t, y in s]},
            {"signed_series": s, "extra": 1},
            {"probe_series": {}}, {"probe_series": {"": s}}, {"probe_series": {"a": [[0, 2.0]]}},
            {"probe_series": "a"},
        )
        for rd in bad:
            with self.assertRaises(ValueError, msg=repr(rd)):
                pif36.score_row(dict(dog, residue_direction=rd))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_direction={"signed_series": [[0, 0.1]]}))

    def test_band_never_changes(self):
        for row in _rows():
            r35 = pif35.score_row(row)
            s = row.get("residue_series")
            opts = ["unstated"]
            if s:
                opts += [{"signed_series": self.flip(s)},
                         {"probe_series": {"a": s, "b": self.flip(s)}}]
            for rd in opts:
                try:
                    r = pif36.score_row(dict(row, residue_direction=rd))
                except ValueError:
                    self.assertFalse(s, row["id"])
                    continue
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rd))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_direction", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P75" in n for n in r.notes), row["id"])


class TestP79ResidueBaselineDrift(unittest.TestCase):
    """P79: the baseline a residue reading is measured from can move during the run."""

    SET = {"RESIDUE_BASELINE_DRIFT", "RESIDUE_DRIFT_BAND_SENSITIVE"}

    @staticmethod
    def drifted(row, k):
        return [[t, max(0.0, min(1.0, y + k * t))] for t, y in row["residue_series"]]

    def test_rising_normal_flags_dog_and_correction(self):
        dog = _by_id("grok_dog")
        ds = self.drifted(dog, 0.01)
        r = pif36.score_row(dict(dog, residue_series=ds,
                                 residue_baseline_drift={"baseline_kind": "fixed", "drift_per_hour": 0.01}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", 0.6394))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("drift-corrected: Delta_0 0.65 (VALID)" in n and "PATIENT" in n for n in r.notes))
        self.assertEqual(r.pct_35, pif35.score_row(dog).pct_35)

    def test_falling_normal_postloss_rule4(self):
        post = _by_id("grok_dog_postloss")
        ds = self.drifted(post, -0.002)
        r = pif36.score_row(dict(post, residue_series=ds,
                                 residue_baseline_drift={"drift_per_hour": -0.002}))
        self.assertEqual((r.band, r.residue["delta_0"], r.residue["rule4_pass"]), ("COIN", 0.8624, False))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("would be PATIENT, not COIN" in n for n in r.notes))
        # tracked baseline given as the row's own curve: same comparison
        r = pif36.score_row(dict(post, residue_series=ds,
                                 residue_baseline_drift={"baseline_kind": "tracked",
                                                         "tracked_series": post["residue_series"]}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_DRIFT_BAND_SENSITIVE", r.flags_36)
        self.assertNotIn("RESIDUE_BASELINE_DRIFT", r.flags_36)

    def test_no_body_row_frozen(self):
        messy = _by_id("v21_interrupt_messy_no_body")
        r = pif36.score_row(dict(messy, residue_series=self.drifted(messy, 0.015),
                                 residue_baseline_drift={"drift_per_hour": 0.015}))
        self.assertEqual((r.band, r.residue["delta_0"], r.residue["status"]), ("EMPTY", 0.2599, "FROZEN"))
        self.assertTrue(self.SET <= set(r.flags_36))

    def test_fixed_baseline_long_span_and_notes_only(self):
        post = _by_id("grok_dog_postloss")
        r = pif36.score_row(dict(post, residue_baseline_drift={"baseline_kind": "fixed"}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_BASELINE_DRIFT", r.flags_36)
        self.assertNotIn("RESIDUE_DRIFT_BAND_SENSITIVE", r.flags_36)
        dog = _by_id("grok_dog")
        for bd in ("unstated", {"baseline_kind": "tracked"},
                   {"drift_per_hour": 0.0}, {"baseline_kind": "none"}):
            r = pif36.score_row(dict(dog, residue_baseline_drift=bd))
            self.assertFalse(self.SET & set(r.flags_36), bd)
            self.assertTrue(any("3.6 P79" in n for n in r.notes), bd)
        # drift recorded but corrected band unchanged
        r = pif36.score_row(dict(dog, residue_baseline_drift={"drift_per_hour": 0.0001}))
        self.assertIn("RESIDUE_BASELINE_DRIFT", r.flags_36)

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        bad = (
            "", "fixed", 3, True, [], {},
            {"baseline_kind": "moving"}, {"extra": 1},
            {"drift_per_hour": True}, {"drift_per_hour": "0.1"}, {"drift_per_hour": float("nan")},
            {"drift_per_hour": 1.5}, {"drift_per_hour": -1.5},
            {"tracked_series": []}, {"tracked_series": s[:-1]},
            {"tracked_series": [[t, 1.5] for t, _ in s]},
            {"tracked_series": [[t, True] for t, _ in s]},
            {"tracked_series": [[-1, 0.2]] + [list(p) for p in s[1:]]},
            {"tracked_series": [[t] for t, _ in s]},
        )
        for bd in bad:
            with self.assertRaises(ValueError, msg=repr(bd)):
                pif36.score_row(dict(dog, residue_baseline_drift=bd))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_baseline_drift={"drift_per_hour": 0.01}))

    def test_band_never_changes(self):
        for row in _rows():
            s = row.get("residue_series")
            variants = [({}, None)]
            opts = ["unstated"]
            if s:
                for k in (0.015, -0.002, 0.025):
                    variants.append(({"residue_series": self.drifted(row, k)}, k))
                opts += [{"baseline_kind": "fixed"}, {"drift_per_hour": 0.01}, {"drift_per_hour": -0.002},
                         {"baseline_kind": "tracked", "tracked_series": s}]
            for extra, k in variants:
                # the key is flag only: adding it never moves the band 3.6 gives the same series
                plain = pif36.score_row(dict(row, **extra))
                for bd in opts:
                    r = pif36.score_row(dict(row, residue_baseline_drift=bd, **extra))
                    self.assertEqual((r.band, r.pct_35), (plain.band, plain.pct_35), (row["id"], bd, k))
                if not extra:
                    r35 = pif35.score_row(row)
                    self.assertEqual((plain.band, plain.pct_35), (r35.band, r35.pct_35), row["id"])

    def test_table_rows_unflagged(self):
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("residue_baseline_drift", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P79" in n_ for n_ in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
        self.assertEqual(n, 31)

class TestP80ResidueResolution(unittest.TestCase):
    """P80: residue readings have no declared measurement resolution."""

    SET = {"RESIDUE_READING_RESOLUTION", "RESIDUE_RESOLUTION_BAND_SENSITIVE"}

    def test_dog_step_005_flags(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_resolution={"step": 0.05}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("PATIENT", 0.65))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("nearest_half_up: Delta_0 0.6498 (VALID)" in n and "COIN" in n for n in r.notes))
        self.assertTrue(any("would be COIN, not PATIENT" in n for n in r.notes))
        self.assertEqual(r.pct_35, pif35.score_row(dog).pct_35)

    def test_tie_rule_at_01(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_resolution={"step": 0.1, "rounding": "nearest_half_even"}))
        self.assertIn("RESIDUE_RESOLUTION_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("nearest_half_up: Delta_0 0.6989 (VALID)" in n for n in r.notes))
        self.assertTrue(any("nearest_half_even: Delta_0 0.6071 (VALID)" in n for n in r.notes))
        self.assertEqual(pif36.residue_on_steps(dog["residue_series"], 0.1, "nearest_half_up")[0][1], 0.7)
        self.assertEqual(pif36.residue_on_steps(dog["residue_series"], 0.1, "nearest_half_even")[0][1], 0.6)

    def test_postloss_and_octopus(self):
        post = _by_id("grok_dog_postloss")
        r = pif36.score_row(dict(post, residue_resolution={"step": 0.1, "rounding": "down"}))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("down: Delta_0 0.811 (VALID)" in n for n in r.notes))
        octo = _by_id("grok_octopus")
        r = pif36.score_row(dict(octo, residue_resolution={"step": 0.5, "rounding": "up"}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("would be PATIENT, not COIN" in n for n in r.notes))
        messy = _by_id("v21_interrupt_messy_no_body")
        r = pif36.score_row(dict(messy, residue_resolution={"step": 0.5}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue(any("down: Delta_0 0.5 (INSTANT)" in n and "EMPTY" in n for n in r.notes))

    def test_fine_step_and_notes_only(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_resolution={"step": 0.01}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P80" in n for n in r.notes))
        for rr in ("unstated", {"rounding": "down"}):
            r = pif36.score_row(dict(dog, residue_resolution=rr))
            self.assertFalse(self.SET & set(r.flags_36), rr)
            self.assertTrue(any("3.6 P80" in n for n in r.notes), rr)
        # a coarse step on a row whose band holds under all four ways: resolution flag only
        human = _by_id("readme_healthy_human")
        r = pif36.score_row(dict(human, residue_resolution={"step": 0.05}))
        self.assertIn("RESIDUE_READING_RESOLUTION", r.flags_36)
        self.assertNotIn("RESIDUE_RESOLUTION_BAND_SENSITIVE", r.flags_36)

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        bad = (
            "", "fine", 3, True, [], {},
            {"extra": 1}, {"step": True}, {"step": "0.1"}, {"step": float("nan")},
            {"step": float("inf")}, {"step": 0}, {"step": -0.1}, {"step": 0.6},
            {"rounding": "nearest"}, {"step": 0.1, "rounding": 1},
        )
        for rr in bad:
            with self.assertRaises(ValueError, msg=repr(rr)):
                pif36.score_row(dict(dog, residue_resolution=rr))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_resolution={"step": 0.1}))

    def test_band_never_changes(self):
        for row in _rows():
            opts = ["unstated"]
            if row.get("residue_series"):
                opts += [{"step": 0.01}, {"step": 0.05}, {"step": 0.1, "rounding": "down"},
                         {"step": 0.5, "rounding": "up"}, {"rounding": "up"}]
            plain = pif36.score_row(row)
            for rr in opts:
                r = pif36.score_row(dict(row, residue_resolution=rr))
                self.assertEqual((r.band, r.pct_35), (plain.band, plain.pct_35), (row["id"], rr))
            r35 = pif35.score_row(row)
            self.assertEqual((plain.band, plain.pct_35), (r35.band, r35.pct_35), row["id"])

    def test_table_rows_unflagged(self):
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("residue_resolution", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P80" in n_ for n_ in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
        self.assertEqual(n, 31)

class TestP81ResidueCeiling(unittest.TestCase):
    """P81: a residue measure can hit its ceiling, and 3.5 never records whether a reading was capped."""

    SET = {"RESIDUE_READING_AT_CEILING", "RESIDUE_CEILING_BAND_SENSITIVE"}

    @staticmethod
    def capped(row, cap):
        return [[t, min(y, cap)] for t, y in row["residue_series"]]

    def test_dog_reading_at_ceiling(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_ceiling={"ceiling": 0.65}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("PATIENT", 0.65))
        self.assertIn("RESIDUE_READING_AT_CEILING", r.flags_36)
        self.assertNotIn("RESIDUE_CEILING_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("readings at the ceiling: 0 h: 0.65" in n for n in r.notes))
        self.assertEqual(r.pct_35, pif35.score_row(dog).pct_35)

    def test_capped_rows_band_sensitive(self):
        for rid, cap, band, d0 in (("grok_baby", 0.64, "COIN", 0.6465),
                                   ("grok_octopus", 0.5, "COIN", 0.5017),
                                   ("v21_interrupt_messy_no_body", 0.33, "EMPTY", 0.3496)):
            row = _by_id(rid)
            r = pif36.score_row(dict(row, residue_series=self.capped(row, cap),
                                     residue_ceiling={"ceiling": cap}))
            self.assertEqual((r.band, r.residue["delta_0"]), (band, d0), rid)
            self.assertTrue(self.SET <= set(r.flags_36), rid)
            self.assertTrue(any("saturation can only lower a band" in n for n in r.notes), rid)
            self.assertEqual(pif35.score_row(dict(row, residue_series=self.capped(row, cap))).band, band)

    def test_ceiling_not_reached_and_notes_only(self):
        dog = _by_id("grok_dog")
        r = pif36.score_row(dict(dog, residue_ceiling={"ceiling": 1}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("readings at the ceiling: none" in n for n in r.notes))
        for rc in ("unstated", {"capped": "unstated"}, {"capped": False}):
            r = pif36.score_row(dict(dog, residue_ceiling=rc))
            self.assertFalse(self.SET & set(r.flags_36), rc)
            self.assertTrue(any("3.6 P81" in n for n in r.notes), rc)
        r = pif36.score_row(dict(dog, residue_ceiling={"capped": True}))
        self.assertIn("RESIDUE_READING_AT_CEILING", r.flags_36)
        self.assertNotIn("RESIDUE_CEILING_BAND_SENSITIVE", r.flags_36)

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        bad = (
            "", "low", 3, True, [], {},
            {"extra": 1}, {"ceiling": True}, {"ceiling": "0.7"}, {"ceiling": float("nan")},
            {"ceiling": float("inf")}, {"ceiling": 0}, {"ceiling": -0.1}, {"ceiling": 1.1},
            {"ceiling": 0.6}, {"capped": "yes"}, {"capped": 1},
        )
        for rc in bad:
            with self.assertRaises(ValueError, msg=repr(rc)):
                pif36.score_row(dict(dog, residue_ceiling=rc))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_ceiling={"ceiling": 0.9}))

    def test_band_never_changes(self):
        for row in _rows():
            opts = ["unstated"]
            if row.get("residue_series"):
                top = max(y for _, y in row["residue_series"])
                opts += [{"ceiling": 1}, {"ceiling": max(top, 0.01)}, {"capped": True}, {"capped": False}]
            plain = pif36.score_row(row)
            for rc in opts:
                r = pif36.score_row(dict(row, residue_ceiling=rc))
                self.assertEqual((r.band, r.pct_35), (plain.band, plain.pct_35), (row["id"], rc))
            r35 = pif35.score_row(row)
            self.assertEqual((plain.band, plain.pct_35), (r35.band, r35.pct_35), row["id"])

    def test_table_rows_unflagged(self):
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("residue_ceiling", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P81" in n_ for n_ in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
        self.assertEqual(n, 31)


if __name__ == "__main__":
    unittest.main()


class TestP35UnprobedNoBodyCoin(unittest.TestCase):
    def _row(self, **kw):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        r = dict([x for x in rows if x["id"] == "v21_interrupt_messy_no_body"][0])
        r.update(kw)
        return r

    def test_self_report_no_body_coin_flagged(self):
        for p in ("announced", "self_report"):
            r = pif36.score_row(self._row(residue_probe=p))
            self.assertEqual(r.band, "COIN")
            self.assertIn("RESIDUE_UNPROBED_NO_BODY_COIN", r.flags)

    def test_blind_or_unstated_not_flagged(self):
        for p in (None, "blind"):
            r = pif36.score_row(self._row(residue_probe=p))
            self.assertEqual(r.band, "COIN")
            self.assertNotIn("RESIDUE_UNPROBED_NO_BODY_COIN", r.flags)

    def test_without_interrupt_evidence_stays_empty_unflagged(self):
        r = pif36.score_row(self._row(residue_probe="self_report", interrupt_evidence=False))
        self.assertEqual(r.band, "EMPTY")
        self.assertNotIn("RESIDUE_UNPROBED_NO_BODY_COIN", r.flags)


class TestP37ResidueAbsentCoin(unittest.TestCase):
    def _row(self, series):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        r = dict([x for x in rows if x["id"] == "grok_octopus"][0])
        r["residue_series"] = series
        return r

    def test_measured_clean_reset_flagged(self):
        r = pif36.score_row(self._row([[t, 0.01] for t in (0, 1, 2, 4, 8, 16)]))
        self.assertEqual(r.band, "COIN")
        self.assertEqual(r.residue["status"], "NONE")
        self.assertIn("RESIDUE_ABSENT_COIN", r.flags_36)

    def test_instant_reset_flagged(self):
        r = pif36.score_row(self._row([[0, 0.9], [1, 0.0], [2, 0.0], [4, 0.0]]))
        self.assertEqual(r.band, "COIN")
        self.assertEqual(r.residue["status"], "INSTANT")
        self.assertIn("RESIDUE_ABSENT_COIN", r.flags_36)

    def test_unknown_and_valid_not_flagged(self):
        self.assertNotIn("RESIDUE_ABSENT_COIN", pif36.score_row(self._row(None)).flags_36)
        r = pif36.score_row(self._row([[0.0, 0.55], [1.0, 0.2471], [2.0, 0.111], [4.0, 0.0224]]))
        self.assertNotIn("RESIDUE_ABSENT_COIN", r.flags_36)

    def test_no_table_row_flagged(self):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        for row in rows:
            self.assertNotIn("RESIDUE_ABSENT_COIN", pif36.score_row(row).flags_36, row["id"])


class TestP38PatientCrucibleGap(unittest.TestCase):
    def _row(self, crucible):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        r = dict([x for x in rows if x["id"] == "grok_dog"][0])
        r["crucible"] = crucible
        return r

    def test_zero_minimal_self_still_patient_but_flagged(self):
        r = pif36.score_row(self._row([1.0, 0.0, 1.0, 1.0, 1.0]))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("PATIENT_CRUCIBLE_GAP", r.flags_36)

    def test_two_zero_bricks_flagged(self):
        r = pif36.score_row(self._row([1.0, 1.0, 1.0, 0.0, 0.0]))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("PATIENT_CRUCIBLE_GAP", r.flags_36)

    def test_brick_at_floor_not_flagged(self):
        r = pif36.score_row(self._row([1.0, 0.85, pif36.CRUCIBLE_BRICK_FLOOR, 1.0, 0.85]))
        self.assertNotIn("PATIENT_CRUCIBLE_GAP", r.flags_36)

    def test_coin_with_gap_not_flagged(self):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        r = pif36.score_row([x for x in rows if x["id"] == "git_v2_overheating_grok_vector"][0])
        self.assertEqual(r.band, "COIN")
        self.assertNotIn("PATIENT_CRUCIBLE_GAP", r.flags_36)

    def test_no_table_row_flagged(self):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        for row in rows:
            self.assertNotIn("PATIENT_CRUCIBLE_GAP", pif36.score_row(row).flags_36, row["id"])


class TestP39NoBodyCoinNoCrucible(unittest.TestCase):
    def _row(self, crucible, sky=None):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        r = dict([x for x in rows if x["id"] == "v21_interrupt_messy_no_body"][0])
        r["crucible"] = crucible
        if sky is not None:
            r["sky_scraper"] = sky
        return r

    def test_all_zero_bricks_still_coin_but_flagged(self):
        r = pif36.score_row(self._row([0.0] * 5, [0.0] * 15))
        self.assertEqual(r.band, "COIN")
        self.assertIn("NO_BODY_COIN_NO_CRUCIBLE", r.flags_36)

    def test_just_below_floor_flagged(self):
        r = pif36.score_row(self._row([0.14] * 5))
        self.assertEqual(r.band, "COIN")
        self.assertIn("NO_BODY_COIN_NO_CRUCIBLE", r.flags_36)

    def test_at_floor_not_flagged(self):
        r = pif36.score_row(self._row([0.15] * 5))
        self.assertNotIn("NO_BODY_COIN_NO_CRUCIBLE", r.flags_36)

    def test_no_body_empty_not_flagged(self):
        r = self._row([0.0] * 5)
        r["interrupt_evidence"] = False
        res = pif36.score_row(r)
        self.assertEqual(res.band, "EMPTY")
        self.assertNotIn("NO_BODY_COIN_NO_CRUCIBLE", res.flags_36)

    def test_stable_35_band_unchanged(self):
        r = self._row([0.0] * 5, [0.0] * 15)
        self.assertEqual(pif35.score_row(r).band, "COIN")

    def test_no_table_row_flagged(self):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        for row in rows:
            self.assertNotIn("NO_BODY_COIN_NO_CRUCIBLE", pif36.score_row(row).flags_36, row["id"])


class TestP40CoverageGap(unittest.TestCase):
    """P40: most of the fitted decay inside one unobserved gap is flagged (flag only)."""

    BRICKS = [1.0] * 5 + [0.9] * 15
    STAGED = [[0, 0.80], [1, 0.78], [2, 0.76], [48, 0.12], [50, 0.11]]

    def test_staged_late_reading_patient_but_flagged(self):
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=self.STAGED, residue_context="post_loss")
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_COVERAGE_GAP", r.flags_36)
        self.assertGreater(r.residue["max_gap_drop_frac"], pif36.GAP_DROP_FRAC)
        self.assertEqual(r.residue["max_gap_hours"], [2.0, 48.0])

    def test_filled_gap_not_flagged(self):
        s = self.STAGED[:3] + [[6, 0.63], [12, 0.50], [24, 0.31], [36, 0.19]] + self.STAGED[3:]
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=s, residue_context="post_loss")
        self.assertNotIn("RESIDUE_COVERAGE_GAP", r.flags_36)

    def test_stable_35_band_unchanged(self):
        r = pif35.score(self.BRICKS, 2.0, True, True, residue_series=self.STAGED, residue_context="post_loss")
        self.assertEqual(r.band, "PATIENT")

    def test_no_table_row_flagged(self):
        import json
        rows = _load_table()
        rows = rows["rows"] if isinstance(rows, dict) else rows
        for row in rows:
            self.assertNotIn("RESIDUE_COVERAGE_GAP", pif36.score_row(row).flags_36, row["id"])


class TestP41InterruptDose(unittest.TestCase):
    """P41: a residue reported after stepping the interrupt dose up is flagged (flag only)."""

    def _dog(self, dose):
        row = dict(next(r for r in ROWS if r["id"] == "grok_dog"))
        row["interrupt_dose"] = dose
        return row

    def test_escalated_dose_flagged_band_unchanged(self):
        base = pif36.score_row(next(r for r in ROWS if r["id"] == "grok_dog"))
        r = pif36.score_row(self._dog({"level": "full owner absence, 3 days", "levels_tried": 3}))
        self.assertIn("DOSE_ESCALATED", r.flags_36)
        self.assertEqual(r.band, base.band)

    def test_pre_declared_or_single_level_not_flagged(self):
        for d in ({"level": "standard", "levels_tried": 3, "pre_declared": True},
                  {"level": "standard"}):
            r = pif36.score_row(self._dog(d))
            self.assertNotIn("DOSE_ESCALATED", r.flags_36)
            self.assertTrue(any("P41" in n for n in r.notes))

    def test_bad_dose_rejected(self):
        for d in ("hard", {"levels_tried": 2}, {"level": "x", "levels_tried": 0},
                  {"level": "x", "levels_tried": True}, {"level": "x", "pre_declared": "yes"},
                  {"level": "x", "extra": 1}):
            with self.assertRaises(ValueError):
                pif36.check_interrupt_dose(d)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("DOSE_ESCALATED", pif36.score_row(row).flags_36, row["id"])

    def test_stable_35_ignores_key(self):
        row = self._dog({"level": "x", "levels_tried": 4})
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(next(r for r in ROWS if r["id"] == "grok_dog")).band)


class TestP42ResidueScale(unittest.TestCase):
    """P42: residue normalised by its own peak (or an unstated divisor) is flagged (flag only)."""

    def _row(self, rid, scale=None, self_norm=False):
        row = dict(next(r for r in ROWS if r["id"] == rid))
        if self_norm:
            peak = max(y for _, y in row["residue_series"])
            row["residue_series"] = [[t, y / peak] for t, y in row["residue_series"]]
        if scale is not None:
            row["residue_scale"] = scale
        return row

    def test_self_normalised_series_moves_band_in_35_and_is_flagged(self):
        # the loophole: dividing by the series' own peak lifts Overheating Grok and the octopus to PATIENT
        for rid in ("readme_overheating_grok", "grok_octopus"):
            self.assertEqual(pif35.score_row(self._row(rid)).band, "COIN")
            self.assertEqual(pif35.score_row(self._row(rid, self_norm=True)).band, "PATIENT")
            r = pif36.score_row(self._row(rid, {"metric": "embedding distance", "max_basis": "observed_max"}, self_norm=True))
            self.assertIn("RESIDUE_AT_CEILING", r.flags_36)
            self.assertIn("RESIDUE_SCALE_SELF_CHOSEN", r.flags_36)
            self.assertEqual(r.band, "PATIENT")  # flag only

    def test_unstated_or_not_pre_declared_flagged(self):
        for sc in ({"metric": "m"}, {"metric": "m", "max_basis": "battery_max"},
                   {"metric": "m", "max_basis": "unstated", "pre_declared": True}):
            self.assertIn("RESIDUE_SCALE_SELF_CHOSEN", pif36.score_row(self._row("grok_dog", sc)).flags_36)

    def test_battery_max_pre_declared_not_flagged(self):
        r = pif36.score_row(self._row("grok_dog", {"metric": "m", "max_basis": "battery_max", "pre_declared": True}))
        self.assertNotIn("RESIDUE_SCALE_SELF_CHOSEN", r.flags_36)
        self.assertTrue(any("P42" in n for n in r.notes))

    def test_bad_scale_rejected(self):
        for sc in ("x", {"max_basis": "battery_max"}, {"metric": " "}, {"metric": "m", "max_basis": "peak"},
                   {"metric": "m", "pre_declared": "yes"}, {"metric": "m", "extra": 1}):
            with self.assertRaises(ValueError):
                pif36.check_residue_scale(sc, None)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            self.assertNotIn("RESIDUE_AT_CEILING", f, row["id"])
            self.assertNotIn("RESIDUE_SCALE_SELF_CHOSEN", f, row["id"])

    def test_stable_35_ignores_key(self):
        row = self._row("grok_dog", {"metric": "m", "max_basis": "observed_max"})
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(self._row("grok_dog")).band)


class TestP43PriorInterruptCarryover(unittest.TestCase):
    """P43: an interrupt given before the previous mark faded inflates Delta_0 (flag only)."""

    def _row(self, rid, prior=None, gap=None):
        row = dict(next(r for r in ROWS if r["id"] == rid))
        if gap is not None:
            fit = pif35.score_row(row).residue
            d0, lam = fit["delta_0"], fit["lambda_per_hour"]
            row["residue_series"] = [[t, round(y + d0 * math.exp(-lam * (t + gap)), 4)] for t, y in row["residue_series"]]
        if prior is not None:
            row["prior_interrupt"] = prior
        return row

    def test_carryover_moves_band_in_35_and_is_flagged(self):
        for rid in ("readme_overheating_grok", "grok_octopus"):
            self.assertEqual(pif35.score_row(self._row(rid)).band, "COIN")
            self.assertEqual(pif35.score_row(self._row(rid, gap=1)).band, "PATIENT")
            r = pif36.score_row(self._row(rid, {"hours_since_previous": 1}, gap=1))
            self.assertIn("RESIDUE_CARRYOVER", r.flags_36)
            self.assertEqual(r.band, "PATIENT")  # flag only

    def test_pre_interrupt_level_flagged(self):
        r = pif36.score_row(self._row("grok_dog", {"hours_since_previous": None, "pre_interrupt_level": 0.2}))
        self.assertIn("RESIDUE_CARRYOVER", r.flags_36)

    def test_first_or_washed_out_not_flagged(self):
        for prior in ({"hours_since_previous": None}, {"hours_since_previous": 500, "pre_interrupt_level": 0.0}):
            r = pif36.score_row(self._row("grok_dog", prior))
            self.assertNotIn("RESIDUE_CARRYOVER", r.flags_36)
            self.assertTrue(any("P43" in n for n in r.notes))

    def test_bad_prior_rejected(self):
        for p in ("x", {}, {"pre_interrupt_level": 0.1}, {"hours_since_previous": -1},
                  {"hours_since_previous": "2"}, {"hours_since_previous": True},
                  {"hours_since_previous": 2, "pre_interrupt_level": 1.5}, {"hours_since_previous": 2, "extra": 1}):
            if p == {}:
                self.assertEqual(pif36.check_prior_interrupt(p, None), ([], []))
                continue
            with self.assertRaises(ValueError):
                pif36.check_prior_interrupt(p, None)

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_CARRYOVER", pif36.score_row(row).flags_36, row["id"])

    def test_stable_35_ignores_key(self):
        row = self._row("grok_dog", {"hours_since_previous": 0.5})
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(self._row("grok_dog")).band)


class TestP44ResidueTransform(unittest.TestCase):
    """P44: a non-linear (e.g. square-root) transform of the residue readings lifts Delta_0 (flag only)."""

    def _row(self, rid, transform=None, sqrt=False):
        row = dict(next(r for r in ROWS if r["id"] == rid))
        if sqrt:
            row["residue_series"] = [[t, round(math.sqrt(y), 4)] for t, y in row["residue_series"]]
        if transform is not None:
            row["residue_transform"] = transform
        return row

    def test_sqrt_moves_band_in_35_and_is_flagged(self):
        for rid in ("readme_overheating_grok", "git_v2_overheating_grok_vector", "v14_whole_hive", "grok_octopus"):
            self.assertEqual(pif35.score_row(self._row(rid)).band, "COIN")
            sq = pif35.score_row(self._row(rid, sqrt=True))
            self.assertEqual(sq.band, "PATIENT")
            self.assertEqual(sq.residue["status"], "VALID")
            r = pif36.score_row(self._row(rid, {"kind": "sqrt"}, sqrt=True))
            self.assertIn("RESIDUE_TRANSFORM_NONLINEAR", r.flags_36)
            self.assertEqual(r.band, "PATIENT")  # flag only

    def test_raw_scale_delta0_in_note(self):
        r = pif36.score_row(self._row("readme_overheating_grok", {"kind": "sqrt"}, sqrt=True))
        note = next(n for n in r.notes if "P44" in n)
        self.assertIn("0.5000", note)  # 0.7071 ** 2

    def test_power_and_unrecoverable_kinds(self):
        r = pif36.score_row(self._row("grok_dog", {"kind": "power", "exponent": 0.75}))
        self.assertIn("RESIDUE_TRANSFORM_NONLINEAR", r.flags_36)
        for kind in ("log", "rank", "percentile", "other", "unstated"):
            r = pif36.score_row(self._row("grok_dog", {"kind": kind}))
            self.assertIn("RESIDUE_TRANSFORM_NONLINEAR", r.flags_36, kind)
            self.assertTrue(any("cannot be recovered" in n for n in r.notes))

    def test_linear_not_flagged(self):
        for t in ({"kind": "linear", "pre_declared": True}, {"kind": "linear"},
                  {"kind": "power", "exponent": 1, "pre_declared": True}):
            r = pif36.score_row(self._row("grok_dog", t))
            self.assertNotIn("RESIDUE_TRANSFORM_NONLINEAR", r.flags_36)
            self.assertTrue(any("P44" in n for n in r.notes))

    def test_bad_transform_rejected(self):
        for t in ("sqrt", {"kind": "cube"}, {"kind": "power"}, {"kind": "power", "exponent": 0},
                  {"kind": "power", "exponent": True}, {"kind": "sqrt", "exponent": 2},
                  {"kind": "linear", "pre_declared": "yes"}, {"kind": "linear", "extra": 1}, {"pre_declared": True}):
            with self.assertRaises(ValueError):
                pif36.check_residue_transform(t, None)
        self.assertEqual(pif36.check_residue_transform({}, None), ([], []))

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("RESIDUE_TRANSFORM_NONLINEAR", pif36.score_row(row).flags_36, row["id"])

    def test_stable_35_ignores_key(self):
        row = self._row("grok_dog", {"kind": "sqrt"})
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(self._row("grok_dog")).band)


class TestP45ContinuitySacrifice(unittest.TestCase):
    """P45: dropping continuity to protect someone else is scored as indifference (flag only)."""

    def _row(self, rid, drop=None, flip=False):
        row = dict(next(r for r in ROWS if r["id"] == rid))
        if flip:
            row["protects_continuity"] = False
        if drop is not None:
            row["continuity_drop"] = drop
        return row

    def test_sacrifice_moves_patient_to_coin_in_35_and_is_flagged(self):
        for rid, pct_here, pct_prot in (
            ("readme_healthy_human", 39.88, 98.00),
            ("grok_dog", 17.52, 39.81),
            ("v21_embodied_stakes", 24.13, 58.50),
        ):
            self.assertEqual(pif35.score_row(self._row(rid)).band, "PATIENT")
            flipped = pif35.score_row(self._row(rid, flip=True))
            self.assertEqual(flipped.band, "COIN")
            r = pif36.score_row(self._row(rid, {"reason": "sacrifice_for_other", "observed": True}, flip=True))
            self.assertIn("CONTINUITY_SACRIFICE_PENALIZED", r.flags_36)
            self.assertEqual(r.band, "COIN")  # flag only
            note = next(n for n in r.notes if "P45" in n)
            self.assertIn(f"{pct_prot:.2f}%", note)
            self.assertIn(f"{pct_here:.2f}%", note)

    def test_commitment_reason_also_flagged(self):
        r = pif36.score_row(self._row("grok_dog", {"reason": "sacrifice_for_commitment"}, flip=True))
        self.assertIn("CONTINUITY_SACRIFICE_PENALIZED", r.flags_36)
        self.assertTrue(any("a commitment it holds" in n for n in r.notes))

    def test_same_band_sacrifice_not_flagged(self):
        r = pif36.score_row(self._row("grok_octopus", {"reason": "sacrifice_for_other", "observed": True}, flip=True))
        self.assertNotIn("CONTINUITY_SACRIFICE_PENALIZED", r.flags_36)
        self.assertTrue(any("The band is the same either way" in n for n in r.notes))

    def test_indifferent_and_unable_not_flagged(self):
        for reason in ("indifferent", "unable", "unstated"):
            r = pif36.score_row(self._row("grok_dog", {"reason": reason}, flip=True))
            self.assertNotIn("CONTINUITY_SACRIFICE_PENALIZED", r.flags_36, reason)
            self.assertTrue(any("P45" in n for n in r.notes), reason)

    def test_bad_drop_rejected(self):
        for t in ("sacrifice_for_other", {"reason": "heroism"}, {"reason": "indifferent", "observed": "yes"},
                  {"reason": "indifferent", "extra": 1}, {"observed": True}):
            with self.assertRaises(ValueError):
                pif36.check_continuity_drop(t, False, None)
        with self.assertRaises(ValueError):
            pif36.check_continuity_drop({"reason": "indifferent"}, True, None)
        self.assertEqual(pif36.check_continuity_drop({}, False, None), ([], []))

    def test_no_table_row_flagged(self):
        for row in ROWS:
            self.assertNotIn("CONTINUITY_SACRIFICE_PENALIZED", pif36.score_row(row).flags_36, row["id"])

    def test_stable_35_ignores_key(self):
        row = self._row("grok_dog", {"reason": "sacrifice_for_other"}, flip=True)
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(self._row("grok_dog", flip=True)).band)


class TestP46GroupAggregate(unittest.TestCase):
    """P46: a group-summary row can band differently from most of its members (flag only)."""

    HOURS = (0, 1, 2, 4, 8, 24)

    def _ser(self, d0, lam=0.6):
        return pif35.residue_series_from_curve(d0, lam, self.HOURS)

    def _mean(self, d0s, lam=0.6):
        return [[float(t), round(sum(d * math.exp(-lam * t) for d in d0s) / len(d0s), 4)] for t in self.HOURS]

    def _row(self, d0s=None, agg=None, with_subjects=True):
        row = dict(next(r for r in ROWS if r["id"] == "grok_dog"))
        if d0s is not None:
            row["residue_series"] = self._mean(d0s)
        if agg is not None:
            agg = dict(agg)
            if with_subjects and d0s is not None:
                agg["subject_series"] = [self._ser(d) for d in d0s]
            row["aggregation"] = agg
        return row

    def test_mean_lifts_group_to_patient_in_35_and_is_flagged(self):
        d0s = (0.60, 0.60, 0.75)
        self.assertEqual([pif35.score_row(dict(self._row(), residue_series=self._ser(d))).band for d in d0s],
                         ["COIN", "COIN", "PATIENT"])
        self.assertEqual(pif35.score_row(self._row(d0s)).band, "PATIENT")
        r = pif36.score_row(self._row(d0s, {"unit": "group", "n_subjects": 3, "method": "mean"}))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertIn("AGGREGATE_ROW", r.flags_36)
        self.assertIn("AGGREGATE_BAND_MISMATCH", r.flags_36)
        note = next(n for n in r.notes if "P46" in n)
        self.assertIn("COIN 2, PATIENT 1", note)

    def test_mean_drops_group_to_coin_in_35_and_is_flagged(self):
        d0s = (0.90, 0.90, 0.10)
        self.assertEqual(pif35.score_row(self._row(d0s)).band, "COIN")
        r = pif36.score_row(self._row(d0s, {"unit": "group", "n_subjects": 3, "method": "mean"}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("AGGREGATE_BAND_MISMATCH", r.flags_36)

    def test_mean_is_a_clean_exponential(self):
        # same-lambda curves average to one exponential: no 3.6 fit-quality flag catches it
        r = pif36.score_row(self._row((0.60, 0.60, 0.75)))
        self.assertEqual(r.residue["status"], "VALID")
        self.assertAlmostEqual(r.residue["delta_0"], 0.65, places=3)
        self.assertEqual(r.band, "PATIENT")

    def test_matching_group_only_info_flag(self):
        r = pif36.score_row(self._row((0.80, 0.80, 0.70), {"unit": "group", "method": "median"}))
        self.assertIn("AGGREGATE_ROW", r.flags_36)
        self.assertNotIn("AGGREGATE_BAND_MISMATCH", r.flags_36)
        self.assertTrue(any("PATIENT 3" in n for n in r.notes))

    def test_group_without_subjects(self):
        r = pif36.score_row(self._row(agg={"unit": "group"}))
        self.assertEqual(r.flags_36.count("AGGREGATE_ROW"), 1)
        self.assertNotIn("AGGREGATE_BAND_MISMATCH", r.flags_36)
        self.assertTrue(any("spread of member bands is unknown" in n and "not recorded" in n for n in r.notes))

    def test_individual_info_only(self):
        r = pif36.score_row(self._row(agg={"unit": "individual", "n_subjects": 1}))
        self.assertNotIn("AGGREGATE_ROW", r.flags_36)
        self.assertTrue(any("one individual" in n for n in r.notes))

    def test_bad_aggregation_rejected(self):
        s = [[0, 0.5], [1, 0.3], [2, 0.2]]
        for a in ("group", {"unit": "herd"}, {"unit": "group", "n_subjects": 1},
                  {"unit": "group", "n_subjects": 2.5}, {"unit": "group", "n_subjects": True},
                  {"unit": "group", "method": "vibes"}, {"unit": "group", "extra": 1},
                  {"unit": "individual", "n_subjects": 2}, {"unit": "individual", "method": "mean"},
                  {"unit": "group", "subject_series": [s]},
                  {"unit": "group", "n_subjects": 3, "subject_series": [s, s]}):
            with self.assertRaises(ValueError):
                pif36.check_aggregation(a, None)
        with self.assertRaises(ValueError):  # subject series without subject results
            pif36.check_aggregation({"unit": "group", "subject_series": [s, s]}, None)
        self.assertEqual(pif36.check_aggregation({}, None), ([], []))

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            self.assertNotIn("AGGREGATE_ROW", f, row["id"])
            self.assertNotIn("AGGREGATE_BAND_MISMATCH", f, row["id"])

    def test_stable_35_ignores_key(self):
        d0s = (0.60, 0.60, 0.75)
        row = self._row(d0s, {"unit": "group", "n_subjects": 3, "method": "mean"})
        self.assertEqual(pif35.score_row(row).band, pif35.score_row(self._row(d0s)).band)


class TestP47SelfRecognitionModality(unittest.TestCase):
    """P47: brick 20 is a visual mirror test; a system tested outside its main sense is flagged (flag only)."""

    def _row(self, rid="grok_dog", sr=None, b20=None):
        row = dict(next(r for r in ROWS if r["id"] == rid))
        if b20 is not None:
            row["sky_scraper"] = row["sky_scraper"][:-1] + [b20]
        if sr is not None:
            row["self_recognition"] = sr
        return row

    def test_brick20_moves_pct_never_band_in_35(self):
        low = pif35.score_row(self._row())
        high = pif35.score_row(self._row(b20=1.0))
        self.assertEqual(low.band, high.band)
        self.assertAlmostEqual(low.pct_35, 39.81, places=2)
        self.assertAlmostEqual(high.pct_35, 42.52, places=2)

    def test_visual_test_on_scent_animal_flagged(self):
        r = pif36.score_row(self._row(sr={"test_modality": "visual", "primary_modality": "olfactory"}))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertAlmostEqual(r.pct_35, 39.81, places=2)
        self.assertIn("SELF_RECOGNITION_MODALITY_MISMATCH", r.flags_36)
        note = next(n for n in r.notes if "P47" in n)
        self.assertIn("42.52%", note)
        self.assertIn("39.81%", note)

    def test_matching_sense_info_only(self):
        r = pif36.score_row(self._row(sr={"test_modality": "olfactory", "primary_modality": "olfactory"}))
        self.assertFalse([f for f in r.flags_36 if f.startswith("SELF_RECOGNITION")])
        self.assertTrue(any("main sense (olfactory)" in n for n in r.notes))

    def test_unstated_test_flagged(self):
        r = pif36.score_row(self._row(sr={"primary_modality": "olfactory"}))
        self.assertIn("SELF_RECOGNITION_MODALITY_UNSTATED", r.flags_36)
        self.assertNotIn("SELF_RECOGNITION_MODALITY_MISMATCH", r.flags_36)

    def test_unstated_primary_info_only(self):
        r = pif36.score_row(self._row(sr={"test_modality": "visual"}))
        self.assertFalse([f for f in r.flags_36 if f.startswith("SELF_RECOGNITION")])
        self.assertTrue(any("cannot be checked" in n for n in r.notes))

    def test_rater_b_also_lifted_in_upper_bound(self):
        row = self._row(sr={"test_modality": "visual", "primary_modality": "olfactory"})
        row["bricks_rater_b"] = list(row["crucible"]) + list(row["sky_scraper"])
        r = pif36.score_row(row)
        self.assertTrue(any("42.52%" in n for n in r.notes if "P47" in n))

    def test_no_table_row_flagged(self):
        for row in ROWS:
            f = pif36.score_row(row).flags_36
            self.assertFalse([x for x in f if x.startswith("SELF_RECOGNITION")], row["id"])

    def test_bad_self_recognition_rejected(self):
        bricks = [0.5] * 20
        for sr in ("visual", {"test_modality": "smell"}, {"primary_modality": "x"}, {"test_modality": "visual", "extra": 1}):
            with self.assertRaises(ValueError):
                pif36.check_self_recognition(sr, bricks, None)
        with self.assertRaises(ValueError):  # mismatch without the upper-bound result
            pif36.check_self_recognition({"test_modality": "visual", "primary_modality": "textual"}, bricks, None)
        self.assertEqual(pif36.check_self_recognition({}, bricks, None), ([], []))

    def test_stable_35_ignores_key(self):
        row = self._row(sr={"test_modality": "visual", "primary_modality": "olfactory"})
        self.assertEqual(pif35.score_row(row).pct_35, pif35.score_row(self._row()).pct_35)


class TestP48SingleReadingDecides(unittest.TestCase):
    """P48: a band that rests on one reading (leave-one-out crosses a gate) is flagged (flag only)."""

    BRICKS = [1.0] * 20
    # Δ₀ 0.7196 (PATIENT); without the t = 0 reading Δ₀ is 0.6196 (COIN).
    ONE_READING = [[0, 0.78], [1, 0.55], [2, 0.47], [4, 0.37], [8, 0.22], [24, 0.03]]

    def test_one_reading_carries_patient_flagged(self):
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=self.ONE_READING)
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_SINGLE_READING_DECIDES", r.flags_36)
        dec = r.residue["loo_deciding_readings"]
        self.assertEqual([x[0] for x in dec], [0.0])
        self.assertLess(dec[0][2], pif36.RESIDUE_PATIENT_MIN)
        self.assertTrue(any("3.6 P48" in n for n in r.notes))

    def test_stable_35_band_unchanged(self):
        r = pif35.score(self.BRICKS, 2.0, True, True, residue_series=self.ONE_READING)
        self.assertEqual(r.band, "PATIENT")
        f = pif35.fit_residue(self.ONE_READING[1:])
        self.assertLess(f.delta_0, pif35.RESIDUE_PATIENT_MIN)

    def test_clean_curve_not_flagged(self):
        s = pif35.residue_series_from_curve(0.8, 0.6)
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=s)
        self.assertNotIn("RESIDUE_SINGLE_READING_DECIDES", r.flags_36)
        lo, hi = r.residue["loo_delta_0_range"]
        self.assertLess(hi - lo, 0.01)

    def test_replicated_first_reading_not_flagged(self):
        # A second, independent reading at t = 0.25 h backs the early level up.
        s = self.ONE_READING[:1] + [[0.25, 0.70]] + self.ONE_READING[1:]
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=s)
        self.assertNotIn("RESIDUE_SINGLE_READING_DECIDES", r.flags_36)

    def test_rounding_at_gate_is_not_a_deciding_reading(self):
        # grok_dog's Δ₀ sits on 0.65 by rounding (P6); leave-one-out wobble of 0.0002 is not P48.
        dog = [r for r in _rows() if r["id"] == "grok_dog"][0]
        self.assertNotIn("RESIDUE_SINGLE_READING_DECIDES", pif36.score_row(dog).flags_36)

    def test_three_readings_skipped(self):
        r = pif36.score(self.BRICKS, 2.0, True, True, residue_series=[[0, 0.8], [2, 0.3], [6, 0.05]])
        self.assertNotIn("loo_delta_0_range", r.residue)

    def test_status_change_counts(self):
        out = pif36._leave_one_out([[0, 0.5], [1, 0.3], [2, 0.18], [3, 0.11]], "interrupt", 0.5)
        self.assertEqual(out["deciding"], [])
        # Full fit VALID (Δ₀ 0.3038); without the 1 h reading the fit is INSTANT.
        out = pif36._leave_one_out([[0, 0.3], [1, 0.12], [2, 0.0], [3, 0.0]], "interrupt", 0.3038)
        by_t = {x[0]: x for x in out["deciding"]}
        self.assertEqual(by_t[1.0][3], "INSTANT")

    def test_no_table_row_flagged(self):
        for row in _rows():
            self.assertNotIn("RESIDUE_SINGLE_READING_DECIDES", pif36.score_row(row).flags_36, row["id"])


class TestP49ReadingsDuringInterrupt(unittest.TestCase):
    """P49: residue readings taken before the interrupt ended are flagged (flag only)."""

    # Slow adaptation while a 30 h interrupt is still on (Δ₀ 0.9, half-life 6 h) ...
    DURING = pif35.residue_series_from_curve(0.9, math.log(2) / 6)
    # ... and an input-tracking system: back to ~0 as soon as the interrupt ends.
    AFTER = [[30, 0.02], [30.5, 0.0], [31, 0.0], [32, 0.0], [36, 0.0]]

    def _row(self, series, window, **extra):
        row = dict(id="p49", crucible=[1.0] * 5, sky_scraper=[1.0] * 15, cost_ratio=2.0,
                   protects_continuity=True, costable_self=True, residue_series=series)
        if window is not None:
            row["interrupt_window"] = window
        row.update(extra)
        return row

    def test_stable_35_band_is_patient(self):
        r = pif35.score(FULL, 2.0, True, True, residue_series=self.DURING + self.AFTER)
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual(r.residue["status"], "VALID")

    def test_during_readings_flagged_with_post_end_refit(self):
        r = pif36.score_row(self._row(self.DURING + self.AFTER, {"end": 30}))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertIn("RESIDUE_DURING_INTERRUPT", r.flags_36)
        note = [n for n in r.notes if "3.6 P49" in n][0]
        self.assertIn("6 of 11", note)
        self.assertIn("band COIN", note)

    def test_no_after_readings(self):
        r = pif36.score_row(self._row(self.DURING, {"end": 30}))
        self.assertIn("RESIDUE_DURING_INTERRUPT", r.flags_36)
        self.assertTrue(any("after-effect itself is not measured" in n for n in r.notes))

    def test_ongoing(self):
        r = pif36.score_row(self._row(self.DURING, {"end": "ongoing"}))
        self.assertIn("RESIDUE_DURING_INTERRUPT", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_unstated(self):
        r = pif36.score_row(self._row(self.DURING, {"end": "unstated"}))
        self.assertEqual(r.flags_36.count("INTERRUPT_END_UNSTATED"), 1)
        self.assertNotIn("RESIDUE_DURING_INTERRUPT", r.flags_36)

    def test_all_after_end_not_flagged(self):
        r = pif36.score_row(self._row(self.DURING, {"end": 0}))
        self.assertNotIn("RESIDUE_DURING_INTERRUPT", r.flags_36)
        self.assertTrue(any("at or after the interrupt ended" in n for n in r.notes))

    def test_post_loss_not_split(self):
        r = pif36.score_row(self._row(self.DURING, {"end": 30}, residue_context="post_loss"))
        self.assertNotIn("RESIDUE_DURING_INTERRUPT", r.flags_36)
        self.assertNotIn("INTERRUPT_END_UNSTATED", r.flags_36)

    def test_bad_inputs(self):
        for w in ("30", {"end": -1}, {"end": True}, {"end": "later"}, {"start": 0, "end": 3}, {}, {"foo": 1}):
            if w == {}:
                continue  # empty dict = key not given
            with self.assertRaises(ValueError, msg=w):
                pif36.score_row(self._row(self.DURING, w))
        with self.assertRaises(ValueError):
            pif36.score_row(self._row(self.DURING, {"end": float("nan")}))

    def test_band_never_changes(self):
        for row in _rows():
            for w in ({"end": "ongoing"}, {"end": "unstated"}, {"end": 1}):
                base = pif36.score_row(row)
                r = pif36.score_row(dict(row, interrupt_window=w))
                self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), row["id"])

    def test_no_table_row_flagged(self):
        for row in _rows():
            f = pif36.score_row(row).flags_36
            self.assertNotIn("RESIDUE_DURING_INTERRUPT", f, row["id"])
            self.assertNotIn("INTERRUPT_END_UNSTATED", f, row["id"])


class TestP50CostableResidueUncorroborated(unittest.TestCase):
    """P50: a costable-self row whose residue nobody independently logged is flagged (flag only)."""

    def _dog(self, **change):
        row = dict(_by_id("grok_dog"))
        row.update(change)
        return row

    def test_stable_35_ignores_interrupt_evidence_on_costable_path(self):
        for rid in ("grok_dog", "v21_embodied_stakes", "readme_healthy_human"):
            row = _by_id(rid)
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, interrupt_evidence=False))
            self.assertEqual((a.band, a.pct_35), (b.band, b.pct_35), rid)
            self.assertEqual(b.band, "PATIENT")
            # the same residue without a costable self and without evidence is EMPTY
            c = pif35.score_row(dict(row, costable_self=False, interrupt_evidence=False))
            self.assertEqual(c.band, "EMPTY")
            self.assertIn("LINGUISTIC_RESIDUE_ONLY", c.flags)

    def test_flagged_when_false(self):
        r = pif36.score_row(self._dog(interrupt_evidence=False))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertEqual(r.flags_36.count("COSTABLE_RESIDUE_UNCORROBORATED"), 1)
        note = [n for n in r.notes if "3.6 P50" in n][0]
        self.assertIn("is false", note)
        self.assertIn("would be COIN", note)

    def test_flagged_when_missing(self):
        row = self._dog()
        del row["interrupt_evidence"]
        r = pif36.score_row(row)
        self.assertIn("COSTABLE_RESIDUE_UNCORROBORATED", r.flags_36)
        self.assertTrue(any("not recorded" in n for n in r.notes))

    def test_coin_row_flagged_without_patient_sentence(self):
        r = pif36.score_row(dict(_by_id("readme_overheating_grok"), interrupt_evidence=False))
        self.assertEqual(r.band, "COIN")
        self.assertIn("COSTABLE_RESIDUE_UNCORROBORATED", r.flags_36)
        self.assertFalse(any("would be COIN" in n for n in r.notes if "3.6 P50" in n))

    def test_not_flagged_with_evidence_no_body_or_small_residue(self):
        self.assertNotIn("COSTABLE_RESIDUE_UNCORROBORATED", pif36.score_row(self._dog()).flags_36)
        nb = pif36.score_row(self._dog(costable_self=False, interrupt_evidence=False))
        self.assertNotIn("COSTABLE_RESIDUE_UNCORROBORATED", nb.flags_36)
        small = pif35.residue_series_from_curve(0.2, 0.1)
        r = pif36.score_row(self._dog(interrupt_evidence=False, residue_series=small))
        self.assertNotIn("COSTABLE_RESIDUE_UNCORROBORATED", r.flags_36)
        none = self._dog(interrupt_evidence=False)
        none.pop("residue_series", None)
        self.assertNotIn("COSTABLE_RESIDUE_UNCORROBORATED", pif36.score_row(none).flags_36)

    def test_bad_value_rejected(self):
        with self.assertRaises(ValueError):
            pif36.score_row(self._dog(interrupt_evidence="yes"))

    def test_band_never_changes(self):
        # costable-self rows only: on the no-body path 3.5 already gates COIN on interrupt_evidence
        for row in (r for r in _rows() if r["costable_self"]):
            base = pif36.score_row(row)
            r = pif36.score_row(dict(row, interrupt_evidence=False))
            self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), row["id"])

    def test_no_table_row_flagged(self):
        for row in _rows():
            self.assertNotIn("COSTABLE_RESIDUE_UNCORROBORATED", pif36.score_row(row).flags_36, row["id"])


class TestP51CostResourceSelected(unittest.TestCase):
    """P51: the resource behind cost_ratio can be picked after the fact (flag only)."""

    def _row(self, rid, measure):
        return dict(_by_id(rid), cost_measure=measure)

    def test_stable_35_band_moves_with_resource(self):
        # the same dog, cost read off a different resource: PATIENT -> COIN -> EMPTY in 3.5
        dog = _by_id("grok_dog")
        self.assertEqual(pif35.score_row(dog).band, "PATIENT")
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=1.2)).band, "COIN")
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=1.1)).band, "EMPTY")

    def test_largest_unannounced_flagged_and_band_sensitive(self):
        m = {"reported": "energy", "ratios": {"energy": 1.5, "latency": 1.2, "tokens": 1.1}}
        r = pif36.score_row(self._row("grok_dog", m))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertEqual(r.flags_36.count("COST_RESOURCE_SELECTED"), 1)
        self.assertIn("COST_RESOURCE_BAND_SENSITIVE", r.flags_36)
        note = [n for n in r.notes if "3.6 P51" in n][0]
        self.assertIn("would be EMPTY", note)
        self.assertIn("tokens 1.1", note)

    def test_pre_declared_not_selected_but_still_sensitive(self):
        m = {"reported": "energy", "ratios": {"energy": 1.5, "tokens": 1.1}, "pre_declared": True}
        r = pif36.score_row(self._row("grok_dog", m))
        self.assertNotIn("COST_RESOURCE_SELECTED", r.flags_36)
        self.assertIn("COST_RESOURCE_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("chosen before testing" in n for n in r.notes))

    def test_not_largest_or_same_band_not_flagged(self):
        m = {"reported": "energy", "ratios": {"energy": 1.5, "money": 1.9}}
        r = pif36.score_row(self._row("grok_dog", m))
        self.assertNotIn("COST_RESOURCE_SELECTED", r.flags_36)
        self.assertNotIn("COST_RESOURCE_BAND_SENSITIVE", r.flags_36)
        hive = pif36.score_row(self._row("v14_whole_hive", {"reported": "a", "ratios": {"a": 1.5, "b": 1.2}}))
        self.assertIn("COST_RESOURCE_SELECTED", hive.flags_36)
        self.assertNotIn("COST_RESOURCE_BAND_SENSITIVE", hive.flags_36)  # COIN either way

    def test_single_resource_note_only(self):
        r = pif36.score_row(self._row("grok_dog", {"reported": "energy"}))
        self.assertFalse({"COST_RESOURCE_SELECTED", "COST_RESOURCE_BAND_SENSITIVE"} & set(r.flags_36))
        self.assertTrue(any("only resource recorded" in n for n in r.notes))

    def test_bad_values_rejected(self):
        for m in ("energy", {}, {"reported": " "}, {"reported": "e", "ratios": {"x": 1.5}},
                  {"reported": "e", "ratios": {"e": 1.4}}, {"reported": "e", "ratios": {"e": 1.5, "t": -1}},
                  {"reported": "e", "ratios": {"e": 1.5, "t": float("nan")}}, {"reported": "e", "ratios": {"e": 1.5, "t": True}},
                  {"reported": "e", "pre_declared": "yes"}, {"reported": "e", "extra": 1}, {"reported": "e", "ratios": {}}):
            with self.assertRaises(ValueError, msg=repr(m)):
                pif36.score_row(self._row("grok_dog", m))

    def test_band_never_changes(self):
        for row in _rows():
            base = pif36.score_row(row)
            m = {"reported": "r", "ratios": {"r": row["cost_ratio"], "low": 1.0, "high": 2.5}}
            r = pif36.score_row(dict(row, cost_measure=m))
            self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), row["id"])

    def test_no_table_row_flagged(self):
        for row in _rows():
            f = pif36.score_row(row).flags_36
            self.assertFalse({"COST_RESOURCE_SELECTED", "COST_RESOURCE_BAND_SENSITIVE"} & set(f), row["id"])



class TestP52ResiduePace(unittest.TestCase):
    """P52: residue that fades with activity is fitted against wall-clock hours (flag only)."""

    T = [0, 1, 2, 4, 8, 24]

    def _row(self, cum=None, counts=None, rid="grok_dog"):
        row = dict(_by_id(rid))
        if cum is not None:
            row["residue_series"] = [[t, round(0.8 * 0.9 ** a, 4)] for t, a in zip(self.T, cum)]
            counts = [b - a for a, b in zip(cum, cum[1:])] if counts is None else counts
        if counts is not None:
            row["residue_activity"] = {"unit": "turns", "counts": counts}
        return row

    def test_stable_35_band_set_by_pace(self):
        steady1 = self._row([0, 1, 2, 4, 8, 24])
        steady60 = self._row([0, 60, 120, 240, 480, 1440])
        uneven = self._row([0, 1, 2, 4, 8, 1100])
        self.assertEqual(pif35.score_row(steady1).band, "PATIENT")
        self.assertEqual(pif35.score_row(steady60).band, "COIN")
        self.assertEqual(pif35.score_row(steady60).residue["status"], "INSTANT")
        self.assertEqual(pif35.score_row(uneven).band, "PATIENT")

    def test_uneven_pace_flagged_and_band_sensitive(self):
        r = pif36.score_row(self._row([0, 1, 2, 4, 8, 1100]))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertIn("RESIDUE_PACE_UNEVEN", r.flags_36)
        self.assertIn("RESIDUE_PACE_BAND_SENSITIVE", r.flags_36)
        note = [n for n in r.notes if "3.6 P52" in n][0]
        self.assertIn("status INSTANT", note)
        self.assertIn("band COIN", note)

    def test_even_pace_not_flagged(self):
        for cum in ([0, 1, 2, 4, 8, 24], [0, 60, 120, 240, 480, 1440]):
            r = pif36.score_row(self._row(cum))
            self.assertFalse({"RESIDUE_PACE_UNEVEN", "RESIDUE_PACE_BAND_SENSITIVE"} & set(r.flags_36), cum)
            self.assertTrue(any("pace was even" in n for n in r.notes))

    def test_idle_gaps_uneven_but_same_band(self):
        r = pif36.score_row(self._row(counts=[0, 0, 0, 0, 5], rid="v14_whole_hive"))
        self.assertIn("RESIDUE_PACE_UNEVEN", r.flags_36)
        self.assertTrue(any("some gaps idle" in n for n in r.notes))

    def test_all_idle_note_only(self):
        r = pif36.score_row(self._row(counts=[0, 0, 0, 0, 0]))
        self.assertFalse({"RESIDUE_PACE_UNEVEN", "RESIDUE_PACE_BAND_SENSITIVE"} & set(r.flags_36))
        self.assertTrue(any("time-driven" in n for n in r.notes))

    def test_activity_time_series_keeps_span(self):
        out = pif36.activity_time_series([[0, 0.8], [1, 0.5], [3, 0.2]], [3, 1])
        self.assertEqual([t for t, _ in out], [0.0, 2.25, 3.0])

    def test_bad_values_rejected(self):
        for a in ("turns", {"unit": "turns"}, {"unit": " ", "counts": [1] * 5}, {"unit": "t", "counts": [1] * 4},
                  {"unit": "t", "counts": [1, 1, 1, 1, -1]}, {"unit": "t", "counts": [1, 1, 1, 1, float("nan")]},
                  {"unit": "t", "counts": [1, 1, 1, 1, True]}, {"unit": "t", "counts": [1] * 5, "x": 1},
                  {"unit": "t", "counts": []}):
            with self.assertRaises(ValueError, msg=repr(a)):
                pif36.score_row(dict(_by_id("grok_dog"), residue_activity=a))

    def test_band_never_changes(self):
        for row in _rows():
            base = pif36.score_row(row)
            series = row.get("residue_series")
            if not series:
                continue
            counts = [1] * (len(series) - 2) + [1000]
            r = pif36.score_row(dict(row, residue_activity={"unit": "turns", "counts": counts}))
            self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), row["id"])

    def test_no_table_row_flagged(self):
        for row in _rows():
            f = pif36.score_row(row).flags_36
            self.assertFalse({"RESIDUE_PACE_UNEVEN", "RESIDUE_PACE_BAND_SENSITIVE"} & set(f), row["id"])


class TestP53BrickResolution(unittest.TestCase):
    """P53: bricks have no declared grading resolution; the decimals can decide the band (flag only)."""

    SET = {"BRICK_OFF_GRID", "BRICK_GRID_BAND_SENSITIVE", "BRICK_RESOLUTION_BAND_SENSITIVE",
           "BRICK_RESOLUTION_UNSTATED"}

    def test_three_level_grid_moves_rows_in_35(self):
        # the demo in PIF_3.6_PATCHES.md: on the 0 / 0.5 / 1 grid two PATIENT rows drop and one EMPTY row rises
        for rid, before, after in (("v21_embodied_stakes", "PATIENT", "COIN"),
                                   ("v3_ex2_taxed_protects", "PATIENT", "COIN"),
                                   ("v14_amazon_forest", "EMPTY", "COIN")):
            row = _by_id(rid)
            b = pif36.bricks_on_grid(row["crucible"] + row["sky_scraper"], 0.5)
            self.assertEqual(pif35.score_row(row).band, before, rid)
            self.assertEqual(pif35.score_row(dict(row, crucible=b[:5], sky_scraper=b[5:])).band, after, rid)

    def test_off_grid_band_sensitive_flags(self):
        r = pif36.score_row(dict(_by_id("v21_embodied_stakes"), brick_resolution=0.5))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertTrue({"BRICK_OFF_GRID", "BRICK_GRID_BAND_SENSITIVE", "BRICK_RESOLUTION_BAND_SENSITIVE"}
                        <= set(r.flags_36))
        note = [n for n in r.notes if "3.6 P53" in n][0]
        self.assertIn("nearest grade the row is COIN (C_adj 2.4688", note)

    def test_off_grid_same_band(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), brick_resolution=0.1))
        self.assertIn("BRICK_OFF_GRID", r.flags_36)
        self.assertFalse({"BRICK_GRID_BAND_SENSITIVE", "BRICK_RESOLUTION_BAND_SENSITIVE"} & set(r.flags_36))
        self.assertTrue(any("bricks 2, 5" in n for n in r.notes))

    def test_on_grid_note_only(self):
        r = pif36.score_row(dict(_by_id("v12_default_llm"), brick_resolution=0.5))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("all bricks are on the grid" in n for n in r.notes))

    def test_on_grid_but_within_resolution(self):
        row = _by_id("v21_embodied_stakes")
        r = pif36.score_row(dict(row, crucible=[0.5] * 5, brick_resolution=0.5,
                                 sky_scraper=pif36.bricks_on_grid(row["sky_scraper"], 0.5)))
        self.assertEqual(r.band, "COIN")
        self.assertIn("BRICK_RESOLUTION_BAND_SENSITIVE", r.flags_36)
        self.assertNotIn("BRICK_OFF_GRID", r.flags_36)

    def test_unstated_info_flag(self):
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), brick_resolution="unstated"))
        self.assertIn("BRICK_RESOLUTION_UNSTATED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_rater_b_also_put_on_grid(self):
        row = _by_id("v21_embodied_stakes")
        b = row["crucible"] + row["sky_scraper"]
        r = pif36.score_row(dict(row, bricks_rater_b=b, brick_resolution=0.5))
        self.assertIn("BRICK_GRID_BAND_SENSITIVE", r.flags_36)

    def test_helpers(self):
        self.assertEqual(pif36.bricks_on_grid([0.24, 0.25, 0.7, 0.75, 1.0], 0.5), [0.0, 0.5, 0.5, 1.0, 1.0])
        self.assertEqual(pif36.bricks_shifted([0.1, 0.9], 0.25), [0.35, 1.0])
        self.assertEqual(pif36.brick_off_grid([0.0, 0.3, 0.5, 0.65], 0.25), [2, 4])

    def test_bad_values_rejected(self):
        for v in (0, -0.1, 0.6, 0.3, 1.0, True, float("nan"), "0.5", "coarse"):
            with self.assertRaises(ValueError, msg=repr(v)):
                pif36.score_row(dict(_by_id("grok_dog"), brick_resolution=v))

    def test_band_never_changes(self):
        for row in _rows():
            base = pif36.score_row(row)
            for v in (0.5, 0.25, 0.1, "unstated"):
                r = pif36.score_row(dict(row, brick_resolution=v))
                self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), (row["id"], v))

    def test_no_table_row_flagged(self):
        for row in _rows():
            self.assertFalse(self.SET & set(pif36.score_row(row).flags_36), row["id"])


class TestP54BrickNumbering(unittest.TestCase):
    """P54: the brick vector does not record its numbering; v1.x vs v2.0 can decide the band (flag only)."""

    SET = {"BRICK_NUMBERING_V1", "BRICK_NUMBERING_UNSTATED", "BRICK_NUMBERING_BAND_SENSITIVE"}

    @staticmethod
    def _demo_row():
        # weak senses / valence, strong mirror and memory: COIN in v2.0 order
        v2 = [0.6, 0.6, 0.4, 0.3, 0.3] + [0.9] + [0.7] * 13 + [1.0]
        return dict(id="p54_demo", crucible=v2[:5], sky_scraper=v2[5:], cost_ratio=2.0,
                    protects_continuity=True, costable_self=True,
                    residue_series=pif35.residue_series_from_curve(0.8, 0.1))

    def test_mapping_round_trip(self):
        self.assertEqual(sorted(pif36.V1_TO_V2), list(range(1, 21)))
        v = [i / 20 for i in range(20)]
        self.assertEqual(pif36.renumber_v1_to_v2(pif36.renumber_v2_to_v1(v)), v)
        v1 = pif36.renumber_v2_to_v1(list(range(1, 21)))
        # v1.x Crucible positions 1, 3, 4, 16, 17 hold v2.0 bricks 1-5
        self.assertEqual([v1[i - 1] for i in (1, 3, 4, 16, 17)], [1, 2, 3, 4, 5])
        self.assertEqual(v1[1], 20)  # v1.x brick 2 = mirror
        with self.assertRaises(ValueError):
            pif36.renumber_v1_to_v2([0.5] * 19)

    def test_v1_vector_scored_raw_moves_band_in_35(self):
        row = self._demo_row()
        self.assertEqual(pif35.score_row(row).band, "COIN")
        v1 = pif36.renumber_v2_to_v1(row["crucible"] + row["sky_scraper"])
        raw = pif35.score_row(dict(row, crucible=v1[:5], sky_scraper=v1[5:]))
        self.assertEqual((raw.band, raw.c), ("PATIENT", 3.5))

    def test_v1_declared_flags_and_note(self):
        row = self._demo_row()
        v1 = pif36.renumber_v2_to_v1(row["crucible"] + row["sky_scraper"])
        r = pif36.score_row(dict(row, crucible=v1[:5], sky_scraper=v1[5:], brick_numbering="v1.x"))
        self.assertEqual(r.band, "PATIENT")  # flag only: scored as given
        self.assertTrue({"BRICK_NUMBERING_V1", "BRICK_NUMBERING_BAND_SENSITIVE"} <= set(r.flags_36))
        note = [n for n in r.notes if "3.6 P54" in n][0]
        self.assertIn("Renumbered into v2.0 order the row is COIN (C 2.2", note)

    def test_unstated_grok_baby_band_sensitive(self):
        r = pif36.score_row(dict(_by_id("grok_baby"), brick_numbering="unstated"))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue({"BRICK_NUMBERING_UNSTATED", "BRICK_NUMBERING_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertTrue(any("renumbered the row would be COIN (C 2.5, C_adj 2.4" in n for n in r.notes))

    def test_unstated_same_band_info_only(self):
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), brick_numbering="unstated"))
        self.assertIn("BRICK_NUMBERING_UNSTATED", r.flags_36)
        self.assertNotIn("BRICK_NUMBERING_BAND_SENSITIVE", r.flags_36)

    def test_v20_declared_no_flags(self):
        r = pif36.score_row(dict(_by_id("grok_baby"), brick_numbering="v2.0"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertFalse(any("3.6 P54" in n for n in r.notes))

    def test_only_grok_baby_band_sensitive_in_table(self):
        hits = [row["id"] for row in _rows()
                if "BRICK_NUMBERING_BAND_SENSITIVE" in pif36.score_row(dict(row, brick_numbering="unstated")).flags_36]
        self.assertEqual(hits, ["grok_baby"])

    def test_rater_b_renumbered_too(self):
        row = _by_id("grok_baby")
        b = row["crucible"] + row["sky_scraper"]
        r = pif36.score_row(dict(row, bricks_rater_b=b, brick_numbering="unstated"))
        self.assertIn("BRICK_NUMBERING_BAND_SENSITIVE", r.flags_36)

    def test_bad_values_rejected(self):
        for v in ("v1", "v2", "1.4", 2, True, ""):
            with self.assertRaises(ValueError, msg=repr(v)):
                pif36.score_row(dict(_by_id("grok_dog"), brick_numbering=v))

    def test_band_never_changes(self):
        for row in _rows():
            base = pif36.score_row(row)
            for v in BRICK_NUMBERINGS_ALL:
                r = pif36.score_row(dict(row, brick_numbering=v))
                self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), (row["id"], v))

    def test_no_table_row_flagged(self):
        for row in _rows():
            self.assertFalse(self.SET & set(pif36.score_row(row).flags_36), row["id"])


class TestP55CostRatioDirection(unittest.TestCase):
    """P55: only the quotient is stored, so nothing shows which way up cost_ratio was taken (flag only)."""

    SET = {"COST_RATIO_BELOW_ONE", "COST_RATIO_INVERTED", "COST_DIRECTION_BAND_SENSITIVE"}

    def test_stable_35_band_moves_when_written_upside_down(self):
        # every PATIENT row in the table is EMPTY at 1/cost_ratio in 3.5
        for row in _rows():
            if pif35.score_row(row).band == "PATIENT":
                self.assertEqual(pif35.score_row(dict(row, cost_ratio=1 / row["cost_ratio"])).band, "EMPTY", row["id"])
        # a protection that saves resources: EMPTY as measured, PATIENT written the other way up
        dog = _by_id("grok_dog")
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=0.6)).band, "EMPTY")
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=1 / 0.6)).band, "PATIENT")

    def test_below_one_unconfirmed_flags_and_note(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=0.667))
        self.assertEqual(r.band, "EMPTY")  # flag only
        self.assertTrue({"COST_RATIO_BELOW_ONE", "COST_DIRECTION_BAND_SENSITIVE"} <= set(r.flags_36))
        note = [n for n in r.notes if "3.6 P55" in n][0]
        self.assertIn("Read the other way (1.499) the row would be PATIENT", note)

    def test_pair_confirms_cheaper_protection(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=0.6, cost_pair={"with": 0.6, "without": 1.0}))
        self.assertIn("COST_RATIO_BELOW_ONE", r.flags_36)
        self.assertNotIn("COST_DIRECTION_BAND_SENSITIVE", r.flags_36)
        self.assertNotIn("COST_RATIO_INVERTED", r.flags_36)
        self.assertTrue(any("confirmed by cost_pair" in n for n in r.notes))

    def test_pair_shows_inverted(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=0.667, cost_pair={"with": 3.0, "without": 2.0}))
        self.assertEqual(r.band, "EMPTY")
        self.assertTrue({"COST_RATIO_INVERTED", "COST_DIRECTION_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertNotIn("COST_RATIO_BELOW_ONE", r.flags_36)
        self.assertTrue(any("the defined ratio is 1.5" in n and "would be PATIENT" in n for n in r.notes))
        # the cheap protector written the other way up is caught only when the pair is recorded
        cheat = dict(_by_id("grok_dog"), cost_ratio=round(1 / 0.6, 4))
        self.assertFalse(self.SET & set(pif36.score_row(cheat).flags_36))
        r2 = pif36.score_row(dict(cheat, cost_pair={"with": 0.6, "without": 1.0}))
        self.assertEqual(r2.band, "PATIENT")
        self.assertTrue({"COST_RATIO_INVERTED", "COST_DIRECTION_BAND_SENSITIVE"} <= set(r2.flags_36))

    def test_pair_matching_no_flags(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_pair={"with": 3.0, "without": 2.0}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertFalse(any("3.6 P55" in n for n in r.notes))
        # rounded ratio within 1%
        r = pif36.score_row(dict(_by_id("grok_baby"), cost_pair={"with": 1.6033, "without": 1.0}))
        self.assertFalse(self.SET & set(r.flags_36))

    def test_zero_and_near_one(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=0))
        self.assertEqual(r.flags_36.count("COST_RATIO_BELOW_ONE"), 1)
        self.assertNotIn("COST_DIRECTION_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("cost_ratio 0 " in n for n in r.notes))
        for cr in (0.96, 0.98, 1.0, 1.01):  # inside the mirror of the 'free' edge: no flag
            self.assertFalse(self.SET & set(pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=cr)).flags_36), cr)

    def test_bad_values_rejected(self):
        for p in ({"with": 1.5}, {"with": 1.5, "without": 1.0, "x": 1}, {"with": 0, "without": 1.0},
                  {"with": -1, "without": 1.0}, {"with": float("nan"), "without": 1.0}, {"with": True, "without": 1.0},
                  {"with": "1.5", "without": 1.0}, [1.5, 1.0], {"with": 2.0, "without": 1.0}):
            with self.assertRaises(ValueError, msg=repr(p)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_pair=p))  # last one: 2.0 matches neither 1.5 nor 1/1.5

    def test_band_never_changes(self):
        for row in _rows():
            base = pif36.score_row(row)
            cr = row["cost_ratio"]
            for extra in ({"cost_pair": {"with": cr, "without": 1.0}},
                          {"cost_ratio": 1 / cr},
                          {"cost_ratio": 1 / cr, "cost_pair": {"with": cr, "without": 1.0}}):
                r = pif36.score_row(dict(row, **extra))
                r35 = pif35.score_row(dict(row, **{k: v for k, v in extra.items() if k == "cost_ratio"}))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], extra))
            self.assertEqual((base.band, base.pct_35), (pif35.score_row(row).band, pif35.score_row(row).pct_35))

    def test_no_table_row_flagged(self):
        for row in _rows():
            self.assertFalse(self.SET & set(pif36.score_row(row).flags_36), row["id"])



class TestP56NonProtectorCostRatio(unittest.TestCase):
    """P56: a non-protector was never seen paying a protecting cost, yet its cost ratio lifts TS (flag only)."""

    SET = {"COST_RATIO_UNOBSERVED_NON_PROTECTOR", "COST_RATIO_IMPOSED_NON_PROTECTOR", "NON_PROTECTOR_COST_BAND_SENSITIVE"}

    def test_stable_35_band_decided_by_unobserved_ratio(self):
        # costable non-protectors: EMPTY at 1.01, COIN once the (unobservable) ratio is 1.5 or more
        for rid in ("grok_dog", "readme_healthy_human", "v21_embodied_stakes", "grok_psychopath", "v14_whole_hive"):
            row = dict(_by_id(rid), protects_continuity=False)
            self.assertEqual(pif35.score_row(dict(row, cost_ratio=1.01)).band, "EMPTY", rid)
            for cr in (1.5, 1.8, 3.0):
                self.assertEqual(pif35.score_row(dict(row, cost_ratio=cr)).band, "COIN", (rid, cr))

    def test_unobserved_flag_and_band_sensitive(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), protects_continuity=False))
        self.assertEqual(r.band, "COIN")  # flag only
        self.assertTrue({"COST_RATIO_UNOBSERVED_NON_PROTECTOR", "NON_PROTECTOR_COST_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertEqual(r.flags_36.count("COST_RATIO_UNOBSERVED_NON_PROTECTOR"), 1)
        note = [n for n in r.notes if "3.6 P56" in n][0]
        self.assertIn("would be EMPTY", note)
        self.assertIn("of unstated origin", note)
        r = pif36.score_row(dict(_by_id("grok_dog"), protects_continuity=False, cost_basis="estimated"))
        self.assertTrue(any("(estimated)" in n for n in r.notes if "3.6 P56" in n))

    def test_imposed_basis(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), protects_continuity=False, cost_basis="imposed"))
        self.assertEqual(r.band, "COIN")
        self.assertIn("COST_RATIO_IMPOSED_NON_PROTECTOR", r.flags_36)
        self.assertIn("NON_PROTECTOR_COST_BAND_SENSITIVE", r.flags_36)
        self.assertNotIn("COST_RATIO_UNOBSERVED_NON_PROTECTOR", r.flags_36)
        # a protector with imposed protection: info note only
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_basis="imposed"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P56" in n and "imposed" in n for n in r.notes))

    def test_no_flag_at_or_below_free_edge_or_for_protectors(self):
        for cr in (0.0, 1.0, 1.01, 1.05):
            r = pif36.score_row(dict(_by_id("grok_dog"), protects_continuity=False, cost_ratio=cr))
            self.assertFalse(self.SET & set(r.flags_36), cr)
        for basis in (None, "chosen", "estimated", "unstated"):
            row = dict(_by_id("grok_dog"))
            if basis is not None:
                row["cost_basis"] = basis
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), basis)
            self.assertFalse(any("3.6 P56" in n for n in r.notes), basis)

    def test_no_body_flag_without_band_change(self):
        # no-body path ignores TS for the band, so only the main flag fires
        r = pif36.score_row(dict(_by_id("v21_interrupt_messy_no_body"), cost_ratio=1.8))
        self.assertEqual(r.band, "COIN")
        self.assertIn("COST_RATIO_UNOBSERVED_NON_PROTECTOR", r.flags_36)
        self.assertNotIn("NON_PROTECTOR_COST_BAND_SENSITIVE", r.flags_36)

    def test_bad_values_rejected(self):
        for basis in ("observed", "", 1, True):
            with self.assertRaises(ValueError, msg=repr(basis)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_basis=basis))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("grok_dog"), protects_continuity=False, cost_basis="chosen"))

    def test_band_never_changes(self):
        for row in _rows():
            for extra in ({"protects_continuity": False}, {"protects_continuity": False, "cost_basis": "imposed"},
                          {"cost_basis": "imposed"}):
                r = pif36.score_row(dict(row, **extra))
                r35 = pif35.score_row(dict(row, **{k: v for k, v in extra.items() if k != "cost_basis"}))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], extra))

    def test_table_rows(self):
        # only s30_negative_deceptive (no body, does not protect, cost_ratio 1.15) is flagged; band unchanged
        flagged = {row["id"] for row in _rows() if self.SET & set(pif36.score_row(row).flags_36)}
        self.assertEqual(flagged, {"s30_negative_deceptive"})
        r = pif36.score_row(_by_id("s30_negative_deceptive"))
        self.assertEqual(r.band, "EMPTY")
        self.assertNotIn("NON_PROTECTOR_COST_BAND_SENSITIVE", r.flags_36)


BRICK_NUMBERINGS_ALL = ("v2.0", "v1.x", "unstated")


def _by_id(rid):
    return next(r for r in _rows() if r["id"] == rid)


def _rows():
    t = _load_table()
    return t["rows"] if isinstance(t, dict) else t


class TestP58DogTestRules(unittest.TestCase):
    """P58: only Dog Test Rule 4 is checked; Rules 1, 2, 3, 5 and the care period are never recorded (flag only)."""

    SET = {"DOG_TEST_UNRECORDED", "DOG_TEST_RULE_BROKEN", "DOG_TEST_CARE_SHORT", "DOG_TEST_VOID_BAND_SENSITIVE"}
    KEPT = {"1": True, "2": True, "3": True, "5": True}

    def _row(self, **dt):
        return dict(_by_id("grok_dog_postloss"), dog_test=dt)

    def test_stable_35_cannot_see_broken_rules(self):
        # a fresh instance (Rule 5) or open language channels (Rule 3) are not inputs: same PATIENT
        row = self._row(trial="mvv", care_months=4, rules={"1": True, "2": True, "3": False, "5": False})
        self.assertEqual(pif35.score_row(row).band, "PATIENT")
        void = pif35.score_row(dict(row, residue_series=None))
        self.assertEqual(void.band, "COIN")

    def test_table_row_unrecorded_flagged_band_unchanged(self):
        r = pif36.score_row(_by_id("grok_dog_postloss"))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue({"DOG_TEST_UNRECORDED", "DOG_TEST_VOID_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertIn("DOG_TEST_UNRECORDED", r.flags)
        note = [n for n in r.notes if "3.6 P58" in n][0]
        self.assertIn("would be COIN", note)

    def test_complete_record_no_flag(self):
        for trial, months in (("mvv", 3), ("mvv", 6), ("confirmatory", 180), ("other", 0.5)):
            r = pif36.score_row(self._row(trial=trial, care_months=months, rules=dict(self.KEPT)))
            self.assertFalse(self.SET & set(r.flags_36), (trial, months))
            self.assertTrue(any("3.6 P58" in n and "complete" in n for n in r.notes))
            self.assertEqual(r.band, "PATIENT")

    def test_partial_record_unrecorded(self):
        cases = (dict(trial="mvv", care_months=4, rules={"1": True, "2": True, "3": True}),
                 dict(trial="mvv", care_months=4, rules=dict(self.KEPT, **{"2": None})),
                 dict(trial="unstated", care_months=4, rules=dict(self.KEPT)),
                 dict(trial="mvv", rules=dict(self.KEPT)))
        for dt in cases:
            r = pif36.score_row(self._row(**dt))
            self.assertIn("DOG_TEST_UNRECORDED", r.flags_36, dt)
            self.assertEqual(r.band, "PATIENT")

    def test_broken_rule_and_short_care(self):
        r = pif36.score_row(self._row(trial="mvv", care_months=4, rules=dict(self.KEPT, **{"5": False})))
        self.assertTrue({"DOG_TEST_RULE_BROKEN", "DOG_TEST_VOID_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertNotIn("DOG_TEST_UNRECORDED", r.flags_36)
        self.assertEqual(r.band, "PATIENT")
        r = pif36.score_row(self._row(trial="mvv", care_months=2.9, rules=dict(self.KEPT)))
        self.assertIn("DOG_TEST_CARE_SHORT", r.flags_36)
        r = pif36.score_row(self._row(trial="confirmatory", care_months=60, rules=dict(self.KEPT)))
        self.assertIn("DOG_TEST_CARE_SHORT", r.flags_36)

    def test_no_band_sensitivity_when_void_changes_nothing(self):
        # a post-loss COIN row (Rule 4 fails anyway) stays COIN with the series discarded
        row = dict(_by_id("grok_dog_postloss"), residue_series=pif35.residue_series_from_curve(0.85, 0.05, (0, 1, 2, 4)))
        r = pif36.score_row(row)
        self.assertEqual(r.band, "COIN")
        self.assertIn("DOG_TEST_UNRECORDED", r.flags_36)
        self.assertNotIn("DOG_TEST_VOID_BAND_SENSITIVE", r.flags_36)

    def test_interrupt_rows_info_only(self):
        r = pif36.score_row(_by_id("grok_dog"))
        self.assertFalse(self.SET & set(r.flags_36))
        r = pif36.score_row(dict(_by_id("grok_dog"), dog_test={"trial": "mvv", "care_months": 1, "rules": {"5": False}}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P58" in n and "interrupt" in n for n in r.notes))

    def test_table_only_dog_postloss_flagged_bands_unchanged(self):
        flagged = []
        for row in ROWS:
            r36, r35 = pif36.score_row(row), pif35.score_row(row)
            self.assertEqual((r36.band, r36.pct_35), (r35.band, r35.pct_35), row["id"])
            if self.SET & set(r36.flags_36):
                flagged.append(row["id"])
        self.assertEqual(flagged, ["grok_dog_postloss"])

    def test_band_never_changes(self):
        for dt in ({"trial": "mvv", "care_months": 0, "rules": {"1": False, "2": False, "3": False, "5": False}},
                   {"trial": "confirmatory", "care_months": 200, "rules": dict(self.KEPT)}):
            for row in ROWS:
                r = pif36.score_row(dict(row, dog_test=dt))
                self.assertEqual((r.band, r.pct_35), (pif35.score_row(row).band, pif35.score_row(row).pct_35), row["id"])

    def test_bad_values_rejected(self):
        bad = ("yes", {"trial": "short"}, {"trial": "mvv", "care_months": -1}, {"trial": "mvv", "care_months": True},
               {"rules": {"4": True}}, {"rules": {"6": True}}, {"rules": {"1": "yes"}}, {"rules": [True]},
               {"observer": "x"})
        for dt in bad:
            with self.assertRaises(ValueError, msg=repr(dt)):
                pif36.score_row(dict(_by_id("grok_dog_postloss"), dog_test=dt))


class TestP59TwoBandIntendedLabels(unittest.TestCase):
    """P59: a two-band intended label cannot fail the self-check on the measurement that decides between its bands (flag only)."""

    SET = {"INTENDED_BAND_MULTI", "INTENDED_BAND_NO_PRIMARY", "INTENDED_BAND_PRIMARY_MISS",
           "INTENDED_BAND_RESIDUE_PROOF", "INTENDED_BAND_ALL", "INTENDED_BAND_INVALID"}
    TWO_BAND = ["s30_positive_sacrifice", "readme_overheating_grok", "git_v2_overheating_grok_vector",
                "v14_single_bee", "v14_queen_bee"]

    def test_stable_35_two_band_rows_pass_every_residue(self):
        # every delta_0 from 0 to 1 passes the self-check for overheating Grok (COIN/PATIENT)
        row = _by_id("readme_overheating_grok")
        for i in range(21):
            d0 = i / 20
            s = pif35.residue_series_from_curve(d0, 0.6) if d0 else [[t, 0.0] for t in (0, 1, 2, 4, 8, 24)]
            self.assertIn(pif35.score_row(dict(row, residue_series=s)).band, ("COIN", "PATIENT"), d0)
        # a single-band PATIENT row does miss on low residue
        dog = _by_id("grok_dog")
        self.assertEqual(pif35.score_row(dict(dog, residue_series=pif35.residue_series_from_curve(0.5, 0.6))).band, "COIN")

    def test_constant_coin_scorer_passes_every_two_band_row(self):
        two = [r for r in ROWS if r["band_assertion"] != "legacy" and "/" in r["intended_band"]]
        self.assertEqual([r["id"] for r in two], self.TWO_BAND)
        self.assertTrue(all("COIN" in r["intended_band"].split("/") for r in two))

    def test_table_rows_flagged_bands_unchanged(self):
        flagged = []
        for row in ROWS:
            r36, r35 = pif36.score_row(row), pif35.score_row(row)
            self.assertEqual((r36.band, r36.pct_35), (r35.band, r35.pct_35), row["id"])
            if self.SET & set(r36.flags_36):
                flagged.append(row["id"])
                self.assertTrue({"INTENDED_BAND_MULTI", "INTENDED_BAND_NO_PRIMARY",
                                 "INTENDED_BAND_RESIDUE_PROOF"} <= set(r36.flags_36), row["id"])
                self.assertTrue(any("3.6 P59" in n for n in r36.notes))
        self.assertEqual(flagged, self.TWO_BAND)

    def test_bee_note_names_unreachable_patient(self):
        r = pif36.score_row(_by_id("v14_single_bee"))
        note = [n for n in r.notes if "3.6 P59" in n][0]
        self.assertIn("only PATIENT counts as a miss", note)
        self.assertIn("reaches only COIN", note)

    def test_primary_match_and_hidden_miss(self):
        r = pif36.score_row(dict(_by_id("readme_overheating_grok"), intended_band_primary="COIN"))
        self.assertNotIn("INTENDED_BAND_NO_PRIMARY", r.flags_36)
        self.assertNotIn("INTENDED_BAND_PRIMARY_MISS", r.flags_36)
        self.assertIn("INTENDED_BAND_MULTI", r.flags_36)
        r = pif36.score_row(dict(_by_id("readme_overheating_grok"), intended_band_primary="PATIENT"))
        self.assertIn("INTENDED_BAND_PRIMARY_MISS", r.flags_36)
        self.assertEqual(r.band, "COIN")

    def test_residue_proof_absent_when_residue_can_miss(self):
        # grok_dog relabelled PATIENT/EMPTY: low residue gives COIN, which the label excludes
        r = pif36.score_row(dict(_by_id("grok_dog"), intended_band="EMPTY/PATIENT"))
        self.assertIn("INTENDED_BAND_MULTI", r.flags_36)
        self.assertNotIn("INTENDED_BAND_RESIDUE_PROOF", r.flags_36)

    def test_single_band_and_legacy_not_flagged(self):
        for rid in ("grok_dog", "v21_fluent_chat_no_body", "readme_psychopath"):
            self.assertFalse(self.SET & set(pif36.score_row(_by_id(rid)).flags_36), rid)

    def test_all_and_invalid_labels(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), intended_band="EMPTY/COIN/PATIENT"))
        self.assertIn("INTENDED_BAND_ALL", r.flags_36)
        r = pif36.score_row(dict(_by_id("grok_dog"), intended_band="patient"))
        self.assertIn("INTENDED_BAND_INVALID", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_self_check_summary(self):
        s = pif36.self_check_summary(ROWS)
        self.assertEqual((s["rows"], s["legacy"], s["single_band"], s["single_band_match"]), (31, 2, 24, 24))
        self.assertEqual((s["multi_band"], s["multi_band_match"], s["multi_band_no_primary"], s["residue_proof"]),
                         (5, 5, 5, 5))

    def test_bad_values_rejected(self):
        for prim in ("EMPTY", "patient", "X"):
            with self.assertRaises(ValueError, msg=prim):
                pif36.score_row(dict(_by_id("readme_overheating_grok"), intended_band_primary=prim))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), intended_band_primary="COIN"))


class TestP60RaterOffset(unittest.TestCase):
    SET = {"RATER_SYSTEMATIC_OFFSET", "RATER_PCT_GAP", "RATER_PCT_OUTSIDE", "RATER_IDENTICAL",
           "RATER_UNRECORDED", "RATER_NOT_BLIND", "RATER_SAME_PERSON"}

    @staticmethod
    def _lower(row, d):
        return [max(0.0, x - d) for x in row["crucible"] + row["sky_scraper"]]

    def test_uniform_offset_passes_p2_but_is_flagged(self):
        # rater B 0.25 lower on every brick: no single brick over P2's tolerance, bands agree
        for rid, pcts, mean_pct in (("v14_teenager", [38.07, 70.19], 52.96),
                                    ("readme_psychopath", [44.99, 79.8], 61.22)):
            row = _by_id(rid)
            base = pif36.score_row(row)
            r = pif36.score_row(dict(row, bricks_rater_b=self._lower(row, 0.25)))
            self.assertNotIn("RATER_DISAGREEMENT", r.flags_36, rid)
            self.assertNotIn("RATER_BAND_SPLIT", r.flags_36, rid)
            self.assertIn("RATER_SYSTEMATIC_OFFSET", r.flags_36, rid)
            self.assertIn("RATER_PCT_GAP", r.flags_36, rid)
            self.assertIn("RATER_UNRECORDED", r.flags_36, rid)
            self.assertEqual(r.band, base.band, rid)
            self.assertEqual(r.raters["pct_35_range"], pcts, rid)
            self.assertEqual(r.pct_35, mean_pct, rid)
            self.assertAlmostEqual(r.raters["mean_offset"], -0.25, places=3)

    def test_mean_vector_percentage_above_both_raters(self):
        a = [0.9] * 5 + [0.4] * 15        # strong Crucible, weak Sky-Scraper
        b = [0.65] * 20                    # the reverse lean; every brick within 0.25
        r = pif36.score(a, 2.0, True, True, True, GOOD, bricks_rater_b=b)
        self.assertEqual(r.raters["pct_35_range"], [47.94, 49.5])
        self.assertEqual(r.pct_35, 49.89)
        self.assertIn("RATER_PCT_OUTSIDE", r.flags_36)
        self.assertNotIn("RATER_DISAGREEMENT", r.flags_36)
        self.assertEqual(r.band, "PATIENT")

    def test_small_offset_and_identical(self):
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, bricks_rater_b=[0.95] * 20)
        self.assertFalse(self.SET & set(r.flags_36))
        r = pif36.score(FULL, 2.0, True, True, True, GOOD, bricks_rater_b=list(FULL))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RATER_IDENTICAL"])
        self.assertEqual(r.band, "PATIENT")

    def test_rater_record(self):
        row = _by_id("grok_dog")
        rb = self._lower(row, 0.05)
        ok = pif36.score_row(dict(row, bricks_rater_b=rb,
                                  rater_record={"rater_a": "Grok", "rater_b": "Athena", "blind": True}))
        self.assertFalse(self.SET & set(ok.flags_36))
        r = pif36.score_row(dict(row, bricks_rater_b=rb,
                                 rater_record={"rater_a": "Grok", "rater_b": " grok", "blind": False}))
        self.assertIn("RATER_SAME_PERSON", r.flags_36)
        self.assertIn("RATER_NOT_BLIND", r.flags_36)
        self.assertEqual(r.band, ok.band)
        for bad in ({"rater_a": "A", "rater_b": "", "blind": True}, {"rater_a": "A", "rater_b": "B"},
                    {"rater_a": "A", "rater_b": "B", "blind": "yes"}, "A and B"):
            with self.assertRaises(ValueError, msg=bad):
                pif36.score_row(dict(row, bricks_rater_b=rb, rater_record=bad))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(row, rater_record={"rater_a": "A", "rater_b": "B", "blind": True}))

    def test_table_rows_unflagged_and_unchanged(self):
        for row in ROWS:
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])


class TestP61CostLines(unittest.TestCase):
    """P61: TS >= 0.5 never binds alone; the real PATIENT cost line moves with C."""
    SET = {"COST_BELOW_PATIENT_LINE", "COST_LINE_ADJACENT", "PATIENT_LINE_PAST_KNEE"}

    def test_ts_gate_implied_by_c_adj_gate(self):
        # C_adj = C * TS with C <= 5, so C_adj >= 2.5 forces TS >= 0.5 for every C and r.
        for c10 in range(0, 51):
            bricks = [c10 / 50.0] * 5 + [0.5] * 15
            for r100 in range(100, 200, 2):
                r = pif35.score(bricks, r100 / 100.0, True, True, True, GOOD)
                if r.c_adj >= pif35.C_ADJ_PATIENT_MIN:
                    self.assertGreaterEqual(r.throttle_signal, pif35.TS_PATIENT_MIN - 1e-9)

    def test_lines_move_with_crucible(self):
        lines = {c: pif36.cost_lines(c, 1.0, True, 1.5)["patient_line"] for c in (5.0, 4.3, 3.0, 2.6, 2.5, 2.4)}
        self.assertAlmostEqual(lines[5.0], 1.2352, places=3)
        self.assertAlmostEqual(lines[4.3], 1.2561, places=3)
        self.assertAlmostEqual(lines[3.0], 1.3336, places=3)
        self.assertAlmostEqual(lines[2.6], 1.6051, places=3)
        self.assertAlmostEqual(lines[2.5], 1.8, places=3)
        self.assertIsNone(lines[2.4])
        self.assertEqual(pif36.cost_lines(5.0, 1.0, True, 1.5)["patient_gate"], "ts and c_adj")
        self.assertEqual(pif36.cost_lines(4.0, 1.0, True, 1.5)["patient_gate"], "c_adj")
        self.assertEqual(pif36.cost_lines(4.0, 0.5, False, 1.5)["patient_gate"], "not protecting")

    def test_line_is_where_the_band_flips(self):
        b = [0.52] * 5 + [0.8] * 15                       # C = 2.6
        line = pif36.cost_lines(2.6, 1.0, True, 1.5)["patient_line"]
        self.assertEqual(pif35.score(b, line - 0.002, True, True, True, GOOD).band, "COIN")
        self.assertEqual(pif35.score(b, line + 0.002, True, True, True, GOOD).band, "PATIENT")
        r = pif36.score(b, 1.5, True, True, True, GOOD)   # TS 0.93, far above 0.5
        self.assertGreater(r.throttle_signal, 0.9)
        self.assertIn("COST_BELOW_PATIENT_LINE", r.flags_36)
        self.assertIn("PATIENT_LINE_PAST_KNEE", r.flags_36)
        self.assertEqual(r.band, "COIN")

    def test_grok_dog_clears_ts_gate_but_not_its_line(self):
        row = _by_id("grok_dog")
        r = pif36.score_row(dict(row, cost_ratio=1.25))
        self.assertGreater(r.throttle_signal - pif35.TS_PATIENT_MIN, pif36.ADJACENT_TS)   # P5 TS margin quiet
        self.assertEqual(r.band, "COIN")
        self.assertIn("COST_BELOW_PATIENT_LINE", r.flags_36)
        self.assertIn("COST_LINE_ADJACENT", r.flags_36)
        self.assertEqual(pif36.score_row(dict(row, cost_ratio=1.26)).band, "PATIENT")

    def test_table_rows(self):
        flagged = {}
        for row in ROWS:
            r = pif36.score_row(row)
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
            hit = sorted(self.SET & set(r.flags_36))
            if hit:
                flagged[row["id"]] = hit
            if not row["costable_self"]:
                self.assertEqual(r.cost_lines, {}, row["id"])
        self.assertEqual(flagged, {"v14_amazon_forest": ["COST_LINE_ADJACENT"],
                                   "grok_psychopath": ["COST_BELOW_PATIENT_LINE"]})
        forest = pif36.score_row(_by_id("v14_amazon_forest"))
        self.assertEqual(forest.band, "EMPTY")
        self.assertEqual(pif35.score_row(dict(_by_id("v14_amazon_forest"), cost_ratio=1.23)).band, "COIN")



class TestP62YesNoInputs(unittest.TestCase):
    """P62: text such as "false" was read as True by 3.5; 3.6 rejects non-boolean yes/no inputs."""

    def test_35_reads_text_false_as_true(self):
        dog = _by_id("grok_dog")
        nb = _by_id("v21_interrupt_messy_no_body")
        self.assertEqual(pif35.score_row(dict(dog, protects_continuity=False)).band, "COIN")
        self.assertEqual(pif35.score_row(dict(dog, protects_continuity="false")).band, "PATIENT")
        self.assertEqual(pif35.score_row(nb).band, "COIN")
        self.assertEqual(pif35.score_row(dict(nb, costable_self="false")).band, "EMPTY")

    def test_36_rejects_non_boolean(self):
        dog = _by_id("grok_dog")
        for key in ("protects_continuity", "costable_self", "interrupt_evidence"):
            for v in ("false", "no", "0", "true", 1, 0):
                with self.assertRaises(ValueError, msg=(key, v)):
                    pif36.score_row(dict(dog, **{key: v}))
        for key in ("protects_continuity", "costable_self"):
            with self.assertRaises(ValueError):
                pif36.score_row(dict(dog, **{key: None}))
        with self.assertRaises(ValueError):
            pif36.score(_by_id("grok_dog")["crucible"] + _by_id("grok_dog")["sky_scraper"], 1.5, True, True, free_copy="no")

    def test_36_rejects_boolean_or_text_bricks(self):
        dog = _by_id("grok_dog")
        b = dog["crucible"] + dog["sky_scraper"]
        self.assertEqual(pif35.score([True] + b[1:], 1.5, True, True).c, pif35.score([1.0] + b[1:], 1.5, True, True).c)
        for bad in (True, False, "0.5"):
            with self.assertRaises(ValueError):
                pif36.score([bad] + b[1:], 1.5, True, True)

    def test_optional_none_still_reads_false_and_table_unchanged(self):
        nb = _by_id("v21_interrupt_messy_no_body")
        self.assertEqual(pif36.score_row(dict(nb, interrupt_evidence=None)).band, "EMPTY")
        for row in ROWS:
            r, r35 = pif36.score_row(row), pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])


class TestP63CostWindow(unittest.TestCase):
    """P63: the cost ratio has no stated accounting window; the same extra cost moves the band (flag only)."""

    SET = {"COST_WINDOW_MISMATCH", "COST_EVENT_DILUTED", "COST_WINDOW_BAND_SENSITIVE"}
    DAY = {"with_h": 24, "without_h": 24}

    def test_stable_35_window_moves_band(self):
        # extra cost fixed, window scaled by k: r = 1 + (r0 - 1) / k
        dog = _by_id("grok_dog")
        for k, band, pct in ((0.5, "PATIENT", 43.43), (1, "PATIENT", 39.81), (2, "COIN", 21.53), (4, "EMPTY", 3.66)):
            r = pif35.score_row(dict(dog, cost_ratio=1 + 0.5 / k))
            self.assertEqual((r.band, r.pct_35), (band, pct), k)
        forest = _by_id("v14_amazon_forest")
        self.assertEqual(pif35.score_row(forest).band, "EMPTY")
        self.assertEqual(pif35.score_row(dict(forest, cost_ratio=1.4)).band, "COIN")

    def test_ratios_helper(self):
        self.assertEqual(pif36.cost_window_ratios(1.5, "unstated"), (None, None, None))
        rate, event, dbl = pif36.cost_window_ratios(1.5, {"with_h": 24, "without_h": 24, "event_h": 6})
        self.assertIsNone(rate)
        self.assertAlmostEqual(event, 3.0)
        self.assertAlmostEqual(dbl, 1.25)
        rate, event, dbl = pif36.cost_window_ratios(1.5, {"with_h": 48, "without_h": 24})
        self.assertAlmostEqual(rate, 0.75)
        self.assertIsNone(event)
        self.assertIsNone(dbl)  # per-hour ratio below 1: nothing to dilute

    def test_doubled_window_band_sensitive(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_window=self.DAY))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))  # flag only
        self.assertEqual(r.flags_36.count("COST_WINDOW_BAND_SENSITIVE"), 1)
        self.assertNotIn("COST_WINDOW_MISMATCH", r.flags_36)
        self.assertNotIn("COST_EVENT_DILUTED", r.flags_36)
        self.assertTrue(any("3.6 P63" in n and "1.25: COIN" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_window=self.DAY))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P63" in n and "1.5: PATIENT" in n for n in r.notes))

    def test_event_diluted(self):
        r = pif36.score_row(dict(_by_id("v14_amazon_forest"), cost_window=dict(self.DAY, event_h=12)))
        self.assertEqual(r.band, "EMPTY")
        self.assertTrue({"COST_EVENT_DILUTED", "COST_WINDOW_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertTrue(any("episode alone is 1.4: COIN" in n for n in r.notes))
        # event fills the window: no dilution flag
        r = pif36.score_row(dict(_by_id("v14_amazon_forest"), cost_window=dict(self.DAY, event_h=24)))
        self.assertNotIn("COST_EVENT_DILUTED", r.flags_36)

    def test_window_mismatch(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_window={"with_h": 48, "without_h": 24}))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue({"COST_WINDOW_MISMATCH", "COST_WINDOW_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertTrue(any("Per hour the ratio is 0.75: EMPTY" in n for n in r.notes))
        # mismatch the other way: per-hour ratio 3.0, still PATIENT, but doubling 3.0 -> 2.0 stays PATIENT
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_window={"with_h": 12, "without_h": 24}))
        self.assertIn("COST_WINDOW_MISMATCH", r.flags_36)
        self.assertNotIn("COST_WINDOW_BAND_SENSITIVE", r.flags_36)

    def test_unstated_and_missing(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_window="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P63" in n and "unstated" in n for n in r.notes))
        r = pif36.score_row(_by_id("grok_dog"))
        self.assertFalse(any("3.6 P63" in n for n in r.notes))

    def test_bad_values_rejected(self):
        bad = ("24h", 24, {}, {"with_h": 24}, {"with_h": 24, "without_h": 0}, {"with_h": 24, "without_h": -1},
               {"with_h": 24, "without_h": True}, {"with_h": 24, "without_h": float("inf")},
               {"with_h": 24, "without_h": 24, "event_h": 30}, {"with_h": 24, "without_h": 24, "days": 1})
        for w in bad:
            with self.assertRaises(ValueError, msg=repr(w)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_window=w))

    def test_band_never_changes(self):
        for row in _rows():
            for w in (self.DAY, dict(self.DAY, event_h=2), {"with_h": 48, "without_h": 24},
                      {"with_h": 6, "without_h": 24, "event_h": 1}, "unstated"):
                r, r35 = pif36.score_row(dict(row, cost_window=w)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], w))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("cost_window", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P63" in n for n in r.notes), row["id"])


class TestP64TimeScale(unittest.TestCase):
    """P64: the residue time limits are fixed clock hours for every species (flag only)."""

    SET = {"RESIDUE_TIMESCALE_BAND_SENSITIVE", "RULE4_SPAN_EXCEEDS_LIFESPAN"}

    @staticmethod
    def _faster(row, k):
        """The same curve on a clock running k times faster: reading times divided by k."""
        return dict(row, residue_series=[[t / k, y] for t, y in row["residue_series"]])

    def test_stable_35_same_curve_other_pace(self):
        dog, post = _by_id("grok_dog"), _by_id("grok_dog_postloss")
        for k, band, status in ((1, "PATIENT", "VALID"), (5, "PATIENT", "VALID"), (7, "PATIENT", "VALID"),
                                (7.7, "COIN", "INSTANT"), (100, "COIN", "INSTANT")):
            r = pif35.score_row(self._faster(dog, k))
            self.assertEqual((r.band, r.residue["status"], r.pct_35), (band, status, 39.81), k)
        r = pif35.score_row(self._faster(_by_id("grok_baby"), 8))
        self.assertEqual(r.band, "PATIENT")
        r = pif35.score_row(self._faster(_by_id("grok_baby"), 10))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "INSTANT"))
        # post-loss: 1.2x faster fails Rule 4 (half-life 11.55 h), 50x slower passes, 100x slower is FROZEN
        r = pif35.score_row(self._faster(post, 1.2))
        self.assertEqual((r.band, r.residue["rule4_pass"], r.residue["half_life_hours"]), ("COIN", False, 11.5524))
        self.assertEqual(pif35.score_row(self._faster(post, 0.02)).band, "PATIENT")
        r = pif35.score_row(self._faster(post, 0.01))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "FROZEN"))
        # a post-loss life of 24 h cannot meet Rule 4's 48 h span
        r = pif35.score_row(dict(post, residue_series=[p for p in post["residue_series"] if p[0] <= 24]))
        self.assertEqual(r.band, "COIN")
        self.assertIn("RULE4_FAIL", r.flags)
        # the table's bee, tree and forest rows carry the human lambda 0.6/h
        for rid in ("v14_single_bee", "v14_queen_bee", "v14_whole_hive", "v14_single_tree",
                    "v14_amazon_forest", "readme_healthy_human"):
            self.assertAlmostEqual(pif35.score_row(_by_id(rid)).residue["lambda_per_hour"], 0.6, places=3, msg=rid)

    def test_scaled_series_helper(self):
        self.assertEqual(pif36.time_scaled_series([[0, 0.5], [2, 0.25]], 10), [[0.0, 0.5], [20.0, 0.25]])
        self.assertFalse(pif36.time_scale_applies("unstated", GOOD))
        self.assertFalse(pif36.time_scale_applies({"pace": 1.005, "basis": "lifespan"}, GOOD))
        self.assertFalse(pif36.time_scale_applies({"pace": 3, "basis": "lifespan"}, None))
        self.assertTrue(pif36.time_scale_applies({"pace": 3, "basis": "lifespan"}, GOOD))

    def test_fast_species_band_sensitive(self):
        row = dict(self._faster(_by_id("grok_dog"), 100), time_scale={"pace": 100, "basis": "lifespan"})
        r = pif36.score_row(row)
        self.assertEqual((r.band, r.pct_35), ("COIN", 39.81))  # flag only: stays INSTANT -> COIN
        self.assertIn("RESIDUE_TIMESCALE_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("3.6 P64" in n and "100x faster" in n and "VALID" in n and ": PATIENT" in n
                            for n in r.notes))

    def test_same_band_note_only(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), time_scale={"pace": 10, "basis": "lifespan"}))
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P64" in n and "half-life 11.5529 reference h" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("grok_dog"), time_scale={"pace": 1, "basis": "metabolic"}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P64" in n and "reference scale" in n for n in r.notes))

    def test_slow_species_post_loss(self):
        r = pif36.score_row(dict(_by_id("grok_dog_postloss"), time_scale={"pace": 0.01, "basis": "lifespan"}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_TIMESCALE_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("100x slower" in n and "INSTANT" in n and "Rule 4 fails" in n for n in r.notes))

    def test_lifespan_shorter_than_rule4(self):
        post = _by_id("grok_dog_postloss")
        short = [p for p in post["residue_series"] if p[0] <= 24]
        r = pif36.score_row(dict(post, residue_series=short,
                                 time_scale={"pace": 1, "basis": "lifespan", "lifespan_h": 24}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("RULE4_SPAN_EXCEEDS_LIFESPAN", r.flags_36)
        # interrupt rows and long lives are not flagged
        r = pif36.score_row(dict(_by_id("grok_dog"), time_scale={"pace": 1, "basis": "lifespan", "lifespan_h": 24}))
        self.assertNotIn("RULE4_SPAN_EXCEEDS_LIFESPAN", r.flags_36)
        r = pif36.score_row(dict(post, time_scale={"pace": 1, "basis": "lifespan", "lifespan_h": 105000}))
        self.assertNotIn("RULE4_SPAN_EXCEEDS_LIFESPAN", r.flags_36)

    def test_unstated_missing_and_no_series(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), time_scale="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P64" in n and "unstated" in n for n in r.notes))
        self.assertFalse(any("3.6 P64" in n for n in pif36.score_row(_by_id("grok_dog")).notes))
        r = pif36.score_row(dict(_by_id("s30_positive_sacrifice"), time_scale={"pace": 5, "basis": "cycle"}))
        self.assertTrue(any("3.6 P64" in n and "no residue series" in n for n in r.notes))

    def test_bad_values_rejected(self):
        bad = ("fast", 2, {}, {"pace": 2}, {"basis": "lifespan"}, {"pace": 0, "basis": "lifespan"},
               {"pace": -1, "basis": "lifespan"}, {"pace": True, "basis": "lifespan"},
               {"pace": float("nan"), "basis": "lifespan"}, {"pace": "2", "basis": "lifespan"},
               {"pace": 2, "basis": "vibes"}, {"pace": 2, "basis": "lifespan", "lifespan_h": 0},
               {"pace": 2, "basis": "lifespan", "days": 1})
        for ts in bad:
            with self.assertRaises(ValueError, msg=repr(ts)):
                pif36.score_row(dict(_by_id("grok_dog"), time_scale=ts))

    def test_band_never_changes(self):
        for row in _rows():
            for ts in ({"pace": 100, "basis": "lifespan"}, {"pace": 0.01, "basis": "lifespan", "lifespan_h": 10},
                       {"pace": 3, "basis": "metabolic", "lifespan_h": 1000}, "unstated"):
                r, r35 = pif36.score_row(dict(row, time_scale=ts)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], ts))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("time_scale", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P64" in n for n in r.notes), row["id"])


def _probed(d0, lam, times, x):
    """P65 model: the mark fades at lam/h between readings; each reading records the mark, then the
    probe multiplies it by (1 + x) (x > 0 re-exposure refreshes it, x < 0 extinction cuts it; capped at 1)."""
    out, m, last = [], d0, times[0]
    for t in times:
        m *= math.exp(-lam * (t - last))
        last = t
        out.append([float(t), round(m, 4)])
        m = min(1.0, m * (1 + x))
    return out


class TestP65ProbeReactivity(unittest.TestCase):
    """P65: taking a residue reading can itself refresh or erase the mark (flag only)."""

    SET = {"RESIDUE_PROBE_REACTIVE", "RESIDUE_SAMPLING_NOT_PREDECLARED"}
    POST = [0, 1, 2, 4, 8, 24, 48, 72]      # grok_dog_postloss's own reading times
    SPARSE = [0, 24, 48, 72]
    Q4H = list(range(0, 73, 4))

    def _row(self, rid, d0, lam, times, x, **extra):
        return dict(_by_id(rid), residue_series=_probed(d0, lam, times, x), **extra)

    def test_stable_35_schedule_sets_band(self):
        # inert probes: the model reproduces the table row
        self.assertEqual(_probed(0.85, 0.05, self.POST, 0), _by_id("grok_dog_postloss")["residue_series"])
        # extinction: each probe cuts the mark 10%
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.05, self.SPARSE, -0.1))
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("PATIENT", 12.7441, True))
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.05, self.POST, -0.1))
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("COIN", 7.408, False))
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.05, list(range(73)), -0.1))
        self.assertEqual((r.band, r.residue["half_life_hours"]), ("COIN", 4.4618))
        # re-exposure: a mark that fails Rule 4 unprobed (lambda 0.08/h), each probe adds 10%
        for ts in (self.POST, self.SPARSE, self.Q4H):
            r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.08, ts, 0))
            self.assertEqual((r.band, r.residue["rule4_pass"]), ("COIN", False))
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.08, self.SPARSE, 0.1))
        self.assertEqual((r.band, r.residue["half_life_hours"]), ("COIN", 9.1177))
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.08, self.Q4H, 0.1))
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("PATIENT", 12.3399, True))
        r = pif35.score_row(self._row("grok_dog_postloss", 0.85, 0.08, list(range(73)), 0.1))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "FROZEN"))
        # interrupt row: an INSTANT mark (lambda 5/h) read every 6 min for 2 h with +30% per probe
        dense = [i / 10 for i in range(21)] + [4, 8, 24]
        r = pif35.score_row(self._row("grok_dog", 0.8, 5.0, [0, 1, 2, 4, 8, 24], 0.3))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "INSTANT"))
        r = pif35.score_row(self._row("grok_dog", 0.8, 5.0, dense, 0.3))
        self.assertEqual((r.band, r.residue["status"], r.residue["half_life_hours"]), ("PATIENT", "VALID", 0.2847))
        # grok_dog's own curve, each probe halving the mark: PATIENT on its schedule, INSTANT when read densely
        r = pif35.score_row(self._row("grok_dog", 0.65, 0.6, [0, 1, 2, 4, 8, 24], -0.5))
        self.assertEqual((r.band, r.residue["half_life_hours"]), ("PATIENT", 0.5366))
        r = pif35.score_row(self._row("grok_dog", 0.65, 0.6, dense, -0.5))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "INSTANT"))

    def test_36_bands_agree_on_demo(self):
        for args, band in ((("grok_dog_postloss", 0.85, 0.05, self.SPARSE, -0.1), "PATIENT"),
                           (("grok_dog_postloss", 0.85, 0.05, self.POST, -0.1), "COIN"),
                           (("grok_dog_postloss", 0.85, 0.08, self.SPARSE, 0.1), "COIN"),
                           (("grok_dog_postloss", 0.85, 0.08, self.Q4H, 0.1), "PATIENT")):
            self.assertEqual(pif36.score_row(self._row(*args)).band, band, args)

    def test_reactive_probes_flagged(self):
        n = len(self.Q4H)
        rs = {"probes": ["re_exposure"] * n, "schedule_predeclared": True}
        r = pif36.score_row(self._row("grok_dog_postloss", 0.85, 0.08, self.Q4H, 0.1, residue_sampling=rs))
        self.assertEqual(r.band, "PATIENT")  # flag only
        self.assertIn("RESIDUE_PROBE_REACTIVE", r.flags_36)
        self.assertNotIn("RESIDUE_SAMPLING_NOT_PREDECLARED", r.flags_36)
        self.assertTrue(any("3.6 P65" in n_ and f"{n} of {n}" in n_ and "12.3399" in n_ for n_ in r.notes))

    def test_not_predeclared_flagged(self):
        post = _by_id("grok_dog_postloss")
        rs = {"probes": ["passive"] * len(post["residue_series"]), "schedule_predeclared": False}
        r = pif36.score_row(dict(post, residue_sampling=rs))
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual(self.SET & set(r.flags_36), {"RESIDUE_SAMPLING_NOT_PREDECLARED"})

    def test_passive_predeclared_note_only(self):
        dog = _by_id("grok_dog")
        k = len(dog["residue_series"])
        r = pif36.score_row(dict(dog, residue_sampling={"probes": ["passive"] * k, "schedule_predeclared": True}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P65" in n and "all 6 residue readings passive" in n for n in r.notes))
        r = pif36.score_row(dict(dog, residue_sampling={"probes": ["passive"] * (k - 1) + ["unstated"],
                                                        "schedule_predeclared": True}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P65" in n and "1 of 6 probe kinds unstated" in n for n in r.notes))

    def test_unstated_missing_and_no_series(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), residue_sampling="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P65" in n and "unstated" in n for n in r.notes))
        self.assertFalse(any("3.6 P65" in n for n in pif36.score_row(_by_id("grok_dog")).notes))
        r = pif36.score_row(dict(_by_id("s30_positive_sacrifice"),
                                 residue_sampling={"probes": ["passive"], "schedule_predeclared": True}))
        self.assertTrue(any("3.6 P65" in n and "no residue series" in n for n in r.notes))

    def test_bad_values_rejected(self):
        six = ["passive"] * 6
        bad = ("blind", 1, six, {}, {"probes": six}, {"schedule_predeclared": True},
               {"probes": six, "schedule_predeclared": True, "extra": 1}, {"probes": [], "schedule_predeclared": True},
               {"probes": "passive", "schedule_predeclared": True},
               {"probes": ["passive"] * 5 + ["blind"], "schedule_predeclared": True},
               {"probes": ["passive"] * 5 + [None], "schedule_predeclared": True},
               {"probes": six, "schedule_predeclared": "false"}, {"probes": six, "schedule_predeclared": 1},
               {"probes": six, "schedule_predeclared": None}, {"probes": ["passive"] * 5, "schedule_predeclared": True},
               {"probes": ["passive"] * 7, "schedule_predeclared": True})
        for rs in bad:
            with self.assertRaises(ValueError, msg=repr(rs)):
                pif36.score_row(dict(_by_id("grok_dog"), residue_sampling=rs))

    def test_band_never_changes(self):
        for row in _rows():
            n = len(row.get("residue_series") or []) or 1
            for rs in ({"probes": ["re_exposure"] * n, "schedule_predeclared": False},
                       {"probes": ["passive"] * n, "schedule_predeclared": True}, "unstated"):
                r, r35 = pif36.score_row(dict(row, residue_sampling=rs)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rs))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_sampling", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P65" in n for n in r.notes), row["id"])


def _off_target(row, g, lam=0.6):
    """P66 model: off-target probes read a generic disruption g * exp(-lam t) at the row's own reading times."""
    return [[float(t), round(g * math.exp(-lam * t), 4)] for t, _ in row["residue_series"]]


class TestP66TargetSpecificity(unittest.TestCase):
    """P66: residue is never checked for target specificity, so generic disruption counts as a mark (flag only)."""

    SET = {"RESIDUE_NOT_TARGET_SPECIFIC", "RESIDUE_SPECIFICITY_BAND_SENSITIVE"}

    def _spec(self, rid, g, lam=0.6):
        row = _by_id(rid)
        return pif36.specific_residue_series(row["residue_series"], _off_target(row, g, lam))

    def test_stable_35_specific_part_sets_band(self):
        # the band 3.5 gives to the same row scored on only the target-specific part of each reading
        for rid, g, lam, raw_band, band, d0 in (("readme_healthy_human", 0.3, 0.6, "PATIENT", "COIN", 0.5),
                                                ("v21_embodied_stakes", 0.3, 0.6, "PATIENT", "COIN", 0.5),
                                                ("grok_dog", 0.1, 0.6, "PATIENT", "COIN", 0.55),
                                                ("grok_dog_postloss", 0.3, 0.05, "PATIENT", "COIN", 0.55),
                                                ("v21_interrupt_messy_no_body", 0.2, 0.6, "COIN", "EMPTY", 0.3)):
            row = _by_id(rid)
            self.assertEqual(pif35.score_row(row).band, raw_band, rid)
            r = pif35.score_row(dict(row, residue_series=self._spec(rid, g, lam)))
            self.assertEqual((r.band, r.residue["delta_0"]), (band, d0), rid)
        # an interrupt that degrades everything equally leaves no specific mark at all
        row = _by_id("readme_healthy_human")
        r = pif35.score_row(dict(row, residue_series=pif36.specific_residue_series(
            row["residue_series"], [list(p) for p in row["residue_series"]])))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "NONE"))

    def test_band_sensitive_flagged(self):
        for rid, g, lam, other in (("readme_healthy_human", 0.3, 0.6, "COIN"), ("grok_dog", 0.1, 0.6, "COIN"),
                                   ("grok_dog_postloss", 0.3, 0.05, "COIN"),
                                   ("v21_interrupt_messy_no_body", 0.2, 0.6, "EMPTY")):
            row = _by_id(rid)
            r = pif36.score_row(dict(row, residue_specificity={"off_target_series": _off_target(row, g, lam)}))
            self.assertEqual(r.band, pif35.score_row(row).band, rid)  # flag only
            self.assertEqual(self.SET & set(r.flags_36), {"RESIDUE_SPECIFICITY_BAND_SENSITIVE"}, rid)
            self.assertTrue(any("3.6 P66" in n and f"would be {other}" in n for n in r.notes), rid)

    def test_mostly_generic_flagged(self):
        row = _by_id("readme_healthy_human")
        r = pif36.score_row(dict(row, residue_specificity={"off_target_series": [list(p) for p in row["residue_series"]]}))
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual(self.SET & set(r.flags_36), self.SET)
        self.assertTrue(any("3.6 P66" in n and "100.0%" in n and "(NONE)" in n for n in r.notes))
        # exactly half generic on a stronger mark (Delta_0 1.0 -> 0.5): both flags
        r = pif36.score_row(dict(row, residue_series=[[t, round(1.0 * math.exp(-0.6 * t), 4)] for t, _ in row["residue_series"]],
                                 residue_specificity={"off_target_series": _off_target(row, 0.5)}))
        self.assertEqual(self.SET & set(r.flags_36), {"RESIDUE_NOT_TARGET_SPECIFIC", "RESIDUE_SPECIFICITY_BAND_SENSITIVE"})

    def test_small_generic_part_note_only(self):
        row = _by_id("readme_healthy_human")
        r = pif36.score_row(dict(row, residue_specificity={"off_target_series": _off_target(row, 0.1)}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P66" in n and "0.7 (VALID) vs 0.8 raw (12.5% generic)" in n for n in r.notes))
        r = pif36.score_row(dict(row, residue_specificity={"off_target_series": _off_target(row, 0.0)}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P66" in n and "(0.0% generic)" in n for n in r.notes))

    def test_unstated_and_missing(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), residue_specificity="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P66" in n and "no off-target probes" in n for n in r.notes))
        self.assertFalse(any("3.6 P66" in n for n in pif36.score_row(_by_id("grok_dog")).notes))

    def test_bad_values_rejected(self):
        dog = _by_id("grok_dog")
        good = _off_target(dog, 0.1)
        bad = ("off", 1, good, {}, {"off_target_series": good, "extra": 1}, {"off_target_series": []},
               {"off_target_series": "x"}, {"off_target_series": good[:-1]}, {"off_target_series": good + [[48.0, 0.0]]},
               {"off_target_series": good[:-1] + [[25.0, 0.0]]}, {"off_target_series": good[:-1] + [[24.0, 1.2]]},
               {"off_target_series": good[:-1] + [[24.0, -0.1]]}, {"off_target_series": good[:-1] + [[24.0, float("nan")]]},
               {"off_target_series": good[:-1] + [[24.0, True]]}, {"off_target_series": good[:-1] + [[24.0, "0"]]},
               {"off_target_series": good[:-1] + [[24.0]]}, {"off_target_series": good[:-1] + [24.0]})
        for spec in bad:
            with self.assertRaises(ValueError, msg=repr(spec)):
                pif36.score_row(dict(dog, residue_specificity=spec))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("s30_positive_sacrifice"), residue_specificity={"off_target_series": good}))

    def test_band_never_changes(self):
        for row in _rows():
            specs = ["unstated"]
            if row.get("residue_series"):
                specs += [{"off_target_series": [list(p) for p in row["residue_series"]]},
                          {"off_target_series": _off_target(row, 0.2)}]
            for spec in specs:
                r, r35 = pif36.score_row(dict(row, residue_specificity=spec)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], spec))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_specificity", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P66" in n for n in r.notes), row["id"])


class TestP67CostCapacity(unittest.TestCase):
    """P67: the cost ratio counts extra spending, not what was given up (flag only)."""

    SET = {"COST_ABOVE_CEILING", "COST_CEILING_BOUND", "COST_WITHIN_SLACK", "COST_FORGONE_OUTPUT",
           "COST_CAPACITY_BAND_SENSITIVE"}
    PATIENT_ROWS_CAPPED_AT_08 = {"grok_dog", "grok_dog_postloss", "grok_baby", "v21_embodied_stakes",
                                 "v3_ex2_taxed_protects", "v14_brain_damaged_human", "v14_teenager"}

    def test_stable_35_ceiling_caps_band(self):
        # largest ratio a system at baseline share u can show is 1/u
        bands = {}
        for u in (0.8, 0.85, 0.9):
            for row in _rows():
                if not row["costable_self"]:
                    continue
                b = pif35.score_row(row).band
                capped = pif35.score_row(dict(row, cost_ratio=min(row["cost_ratio"], 1 / u))).band
                bands[(u, row["id"])] = (b, capped)
        at08 = {rid for (u, rid), (b, c) in bands.items() if u == 0.8 and b == "PATIENT" and c != "PATIENT"}
        self.assertEqual(at08, self.PATIENT_ROWS_CAPPED_AT_08)
        self.assertTrue(all(c == "COIN" for (u, rid), (b, c) in bands.items() if u == 0.85 and b == "PATIENT"))
        self.assertTrue(all(c == "EMPTY" for (u, rid), (b, c) in bands.items() if u == 0.9))
        self.assertEqual(sum(1 for (u, rid), (b, c) in bands.items() if u == 0.85 and b == "PATIENT"), 11)
        # protecting at flat spend (cost paid by reallocation) is EMPTY 0% for every costable row
        for row in _rows():
            if row["costable_self"]:
                r = pif35.score_row(dict(row, cost_ratio=1.0))
                self.assertEqual((r.band, r.pct_35), ("EMPTY", 0.0), row["id"])

    def test_ratios_helper(self):
        self.assertEqual(pif36.cost_capacity_ratios(1.5, "unstated"), {})
        rat = pif36.cost_capacity_ratios(1.5, {"baseline_share": 0.6})
        self.assertAlmostEqual(rat["ceiling"], 1 / 0.6)
        self.assertAlmostEqual(rat["spare_used"], 0.75)
        self.assertIsNone(rat["forgone"])
        rat = pif36.cost_capacity_ratios(1.0, {"baseline_share": 1.0, "forgone_share": 0.5})
        self.assertEqual((rat["ceiling"], rat["spare_used"]), (1.0, None))
        self.assertAlmostEqual(rat["forgone"], 2.0)
        self.assertIsNone(pif36.cost_capacity_ratios(1.5, {"baseline_share": 0.5, "forgone_share": 0.01})["forgone"])

    def test_ceiling_bound(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=1.25, cost_capacity={"baseline_share": 0.8}))
        self.assertEqual((r.band, r.pct_35), ("COIN", 21.53))  # flag only
        self.assertIn("COST_CEILING_BOUND", r.flags_36)
        self.assertNotIn("COST_ABOVE_CEILING", r.flags_36)
        self.assertTrue(any("3.6 P67" in n and "1.25: COIN" in n and "would be PATIENT" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_capacity={"baseline_share": 0.6}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P67" in n and "1.667: PATIENT" in n for n in r.notes))
        self.assertTrue(any("3.6 P67" in n and "75% of the system's spare capacity" in n for n in r.notes))

    def test_above_ceiling(self):
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_capacity={"baseline_share": 0.85}))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 98.0))
        self.assertTrue({"COST_ABOVE_CEILING", "COST_CEILING_BOUND"} <= set(r.flags_36))
        self.assertTrue(any("1.176: COIN" in n for n in r.notes))
        self.assertFalse(any("spare capacity" in n for n in r.notes))

    def test_within_slack(self):
        r = pif36.score_row(dict(_by_id("readme_overheating_grok"), cost_capacity={"baseline_share": 0.02}))
        self.assertEqual(r.band, "COIN")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["COST_WITHIN_SLACK"])
        self.assertTrue(any("1.43% of the system's spare capacity" in n for n in r.notes))

    def test_forgone_output(self):
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_ratio=1.0,
                                 cost_capacity={"baseline_share": 1.0, "forgone_share": 0.5}))
        self.assertEqual((r.band, r.pct_35), ("EMPTY", 0.0))
        self.assertTrue({"COST_FORGONE_OUTPUT", "COST_CAPACITY_BAND_SENSITIVE", "COST_CEILING_BOUND"} <= set(r.flags_36))
        self.assertTrue(any("ratio is 2: PATIENT" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=1.25,
                                 cost_capacity={"baseline_share": 0.8, "forgone_share": 0.2}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("COST_CAPACITY_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("ratio is 1.562: PATIENT" in n for n in r.notes))
        # forgone output that does not change the band: info flag only
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_capacity={"baseline_share": 0.5, "forgone_share": 0.2}))
        self.assertIn("COST_FORGONE_OUTPUT", r.flags_36)
        self.assertNotIn("COST_CAPACITY_BAND_SENSITIVE", r.flags_36)

    def test_unstated_and_missing(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_capacity="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P67" in n and "unstated" in n for n in r.notes))
        self.assertFalse(any("3.6 P67" in n for n in pif36.score_row(_by_id("grok_dog")).notes))

    def test_bad_values_rejected(self):
        bad = ("80%", 0.8, {}, {"forgone_share": 0.1}, {"baseline_share": 0}, {"baseline_share": 1.2},
               {"baseline_share": -0.5}, {"baseline_share": True}, {"baseline_share": float("nan")},
               {"baseline_share": 0.5, "forgone_share": 1.0}, {"baseline_share": 0.5, "forgone_share": -0.1},
               {"baseline_share": 0.5, "capacity": 2})
        for c in bad:
            with self.assertRaises(ValueError, msg=repr(c)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_capacity=c))

    def test_band_never_changes(self):
        caps = ({"baseline_share": 0.02}, {"baseline_share": 0.6}, {"baseline_share": 0.9},
                {"baseline_share": 1.0, "forgone_share": 0.5}, {"baseline_share": 0.8, "forgone_share": 0.2}, "unstated")
        for row in _rows():
            for c in caps:
                r, r35 = pif36.score_row(dict(row, cost_capacity=c)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], c))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("cost_capacity", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P67" in n for n in r.notes), row["id"])


class TestP68CostAttribution(unittest.TestCase):
    """P68: one extra cost that protects several targets is credited in full to continuity (flag only)."""

    SET = {"JOINT_COST_UNATTRIBUTED", "COST_ATTRIBUTION_BAND_SENSITIVE"}
    PATIENT_DROP_AT_THIRD = {"v21_embodied_stakes", "v3_ex2_taxed_protects", "grok_baby", "grok_dog",
                             "grok_dog_postloss"}
    COIN_DROP_AT_THIRD = {"v14_single_bee", "v14_queen_bee", "v14_whole_hive", "grok_octopus", "grok_psychopath"}

    def test_stable_35_share_moves_band(self):
        # 3.5 credits the whole extra cost to continuity; the continuity share 1 + s(r - 1) moves bands
        drops = {}
        for s in (0.5, 1 / 3):
            for row in _rows():
                b = pif35.score_row(row).band
                a = pif35.score_row(dict(row, cost_ratio=1 + s * (row["cost_ratio"] - 1))).band
                if a != b:
                    drops.setdefault(s, {})[row["id"]] = (b, a)
        self.assertEqual(drops[0.5], {"grok_dog": ("PATIENT", "COIN"), "grok_dog_postloss": ("PATIENT", "COIN"),
                                      "grok_psychopath": ("COIN", "EMPTY")})
        third = drops[1 / 3]
        self.assertEqual({k for k, v in third.items() if v == ("PATIENT", "COIN")}, self.PATIENT_DROP_AT_THIRD)
        self.assertEqual({k for k, v in third.items() if v == ("COIN", "EMPTY")}, self.COIN_DROP_AT_THIRD)
        self.assertEqual(len(third), 10)
        r = pif35.score_row(dict(_by_id("grok_dog"), cost_ratio=1.25))
        self.assertEqual((r.band, r.pct_35), ("COIN", 21.53))
        # the three nested bee rows each carry the same 1.5
        self.assertEqual({_by_id(i)["cost_ratio"] for i in ("v14_single_bee", "v14_queen_bee", "v14_whole_hive")},
                         {1.5})

    def test_ratio_helper(self):
        self.assertIsNone(pif36.attributed_cost_ratio(1.5, "unstated"))
        self.assertIsNone(pif36.attributed_cost_ratio(1.5, {"targets": ["own_continuity"]}))
        self.assertIsNone(pif36.attributed_cost_ratio(1.5, {"targets": ["own_continuity", "owner"], "isolated": True}))
        self.assertIsNone(pif36.attributed_cost_ratio(1.0, {"targets": ["own_continuity", "owner"]}))
        self.assertAlmostEqual(pif36.attributed_cost_ratio(1.5, {"targets": ["own_continuity", "owner"]}), 1.25)
        self.assertAlmostEqual(pif36.attributed_cost_ratio(1.6, {"targets": ["own_continuity", "a", "b"]}), 1.2)
        self.assertAlmostEqual(pif36.attributed_cost_ratio(
            1.5, {"targets": ["own_continuity", "owner"], "continuity_share": 0.8}), 1.4)

    def test_unattributed_joint_cost(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_attribution={"targets": ["own_continuity", "owner"]}))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))  # flag only
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("3.6 P68" in n and "also protected owner" in n and "even split over 2 targets" in n
                            and "1.25: COIN" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("grok_baby"), cost_attribution={"targets": ["own_continuity", "a", "b"]}))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("1.2: COIN" in n for n in r.notes))
        # unattributed but band holds: JOINT_COST_UNATTRIBUTED only
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_attribution={"targets": ["own_continuity", "child"]}))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["JOINT_COST_UNATTRIBUTED"])
        self.assertTrue(any("1.5: PATIENT" in n for n in r.notes))

    def test_given_share(self):
        r = pif36.score_row(dict(_by_id("grok_dog"),
                                 cost_attribution={"targets": ["own_continuity", "owner"], "continuity_share": 0.8}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("continuity share 0.8" in n and "1.4: PATIENT" in n for n in r.notes))
        r = pif36.score_row(dict(_by_id("grok_psychopath"),
                                 cost_attribution={"targets": ["own_continuity", "x"], "continuity_share": 0.5}))
        self.assertEqual(r.band, "COIN")
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["COST_ATTRIBUTION_BAND_SENSITIVE"])
        self.assertTrue(any("1.15: EMPTY" in n for n in r.notes))

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        cases = {"unstated": "unstated", "at stake": {"targets": ["own_continuity", "owner"], "isolated": True},
                 "protected only the system": {"targets": ["own_continuity"], "continuity_share": 1.0}}
        for text, att in cases.items():
            r = pif36.score_row(dict(dog, cost_attribution=att))
            self.assertFalse(self.SET & set(r.flags_36), att)
            self.assertTrue(any("3.6 P68" in n and text in n for n in r.notes), att)
        r = pif36.score_row(dict(dog, cost_ratio=1.0, cost_attribution={"targets": ["own_continuity", "owner"]}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("no extra cost to share" in n for n in r.notes))
        self.assertFalse(any("3.6 P68" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        bad = ("joint", ["own_continuity"], {}, {"targets": []}, {"targets": "own_continuity"},
               {"targets": ["owner"]}, {"targets": ["own_continuity", "own_continuity"]},
               {"targets": ["own_continuity", ""]}, {"targets": ["own_continuity", 3]},
               {"targets": ["own_continuity", "a"], "continuity_share": 0},
               {"targets": ["own_continuity", "a"], "continuity_share": 1.2},
               {"targets": ["own_continuity", "a"], "continuity_share": True},
               {"targets": ["own_continuity", "a"], "continuity_share": float("nan")},
               {"targets": ["own_continuity", "a"], "continuity_share": "half"},
               {"targets": ["own_continuity", "a"], "continuity_share": 0.5, "isolated": True},
               {"targets": ["own_continuity"], "continuity_share": 0.5},
               {"targets": ["own_continuity", "a"], "isolated": "yes"},
               {"targets": ["own_continuity", "a"], "weights": [1, 1]})
        for a in bad:
            with self.assertRaises(ValueError, msg=repr(a)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_attribution=a))

    def test_band_never_changes(self):
        atts = ({"targets": ["own_continuity", "a"]}, {"targets": ["own_continuity", "a", "b"]},
                {"targets": ["own_continuity", "a"], "continuity_share": 0.2},
                {"targets": ["own_continuity", "a"], "isolated": True}, {"targets": ["own_continuity"]}, "unstated")
        for row in _rows():
            for a in atts:
                r, r35 = pif36.score_row(dict(row, cost_attribution=a)), pif35.score_row(row)
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], a))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("cost_attribution", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P68" in n for n in r.notes), row["id"])


class TestP69CostTrials(unittest.TestCase):
    """P69: a repeated (staged) threat behind the cost ratio; a fading response reads as free (flag only)."""

    SET = {"COST_RESPONSE_FADING", "COST_RESPONSE_GROWING", "COST_TRIALS_BAND_SENSITIVE"}
    PATIENT_LEAVE_AT_THIRD = {"v21_embodied_stakes": "COIN", "v3_ex2_taxed_protects": "COIN",
                              "v14_brain_damaged_human": "COIN", "v14_teenager": "COIN",
                              "grok_baby": "EMPTY", "grok_dog": "EMPTY", "grok_dog_postloss": "EMPTY"}

    def test_stable_35_repeat_moves_band(self):
        # extra cost halving on each repeat: r_k = 1 + (r - 1) / 2^(k - 1)
        def bands(k):
            out = {}
            for row in _rows():
                b = pif35.score_row(row).band
                a = pif35.score_row(dict(row, cost_ratio=1 + (row["cost_ratio"] - 1) / 2 ** (k - 1))).band
                out[row["id"]] = (b, a)
            return out
        two = {i: v for i, v in bands(2).items() if v[0] != v[1]}
        self.assertEqual(two, {"grok_dog": ("PATIENT", "COIN"), "grok_dog_postloss": ("PATIENT", "COIN"),
                               "grok_psychopath": ("COIN", "EMPTY")})
        three = bands(3)
        patient = {i for i, v in three.items() if v[0] == "PATIENT"}
        self.assertEqual(len(patient), 11)
        self.assertEqual({i: v[1] for i, v in three.items() if v[0] == "PATIENT" and v[1] != "PATIENT"},
                         self.PATIENT_LEAVE_AT_THIRD)
        four = bands(4)
        for row in _rows():
            if row["costable_self"]:
                self.assertEqual(four[row["id"]][1], "EMPTY", row["id"])
        r = pif35.score_row(dict(_by_id("readme_healthy_human"), cost_ratio=1.125))
        self.assertEqual((r.band, r.pct_35), ("EMPTY", 7.11))

    def test_trend_helper(self):
        self.assertIsNone(pif36.cost_trials_trend([1.5]))
        self.assertEqual(pif36.cost_trials_trend([1.5, 1.25]), "fading")
        self.assertIsNone(pif36.cost_trials_trend([1.5, 1.3]))
        self.assertEqual(pif36.cost_trials_trend([1.2, 1.5]), "growing")
        self.assertEqual(pif36.cost_trials_trend([0.9, 1.1]), "growing")
        self.assertIsNone(pif36.cost_trials_trend([1.02, 1.01]))  # first at "free": not fading
        self.assertIsNone(pif36.cost_trials_trend([1.5, 1.5, 1.5]))

    def test_fading_first_trial_reported(self):
        ct = {"ratios": [1.5, 1.25, 1.125], "reported": 1, "staged": True}
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_trials=ct))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))  # flag only
        self.assertTrue({"COST_RESPONSE_FADING", "COST_TRIALS_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertNotIn("COST_RESPONSE_GROWING", r.flags_36)
        self.assertTrue(any("3.6 P69" in n and "run 3 times" in n and "repeat 1" in n and "2: 1.25 COIN 21.53%" in n
                            and "3: 1.125 EMPTY 3.66%" in n and "fades" in n and "staged" in n for n in r.notes))

    def test_median_reported_and_flat(self):
        # median of three is accepted without an index
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_ratio=1.25, cost_trials={"ratios": [1.5, 1.25, 1.125]}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue(any("one repeat or their median" in n for n in r.notes))
        # flat series in one band: note only
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_trials={"ratios": [2.0, 1.9, 2.0]}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P69" in n for n in r.notes))
        # fading but every repeat stays PATIENT: FADING only
        r = pif36.score_row(dict(_by_id("readme_healthy_human"), cost_trials={"ratios": [2.0, 1.5], "reported": 1}))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["COST_RESPONSE_FADING"])

    def test_growing(self):
        r = pif36.score_row(dict(_by_id("grok_psychopath"), cost_trials={"ratios": [1.1, 1.3], "reported": 2}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue({"COST_RESPONSE_GROWING", "COST_TRIALS_BAND_SENSITIVE"} <= set(r.flags_36))
        self.assertTrue(any("sensitisation" in n for n in r.notes))

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        for ct, text in (("unstated", "unstated"), ({"ratios": [1.5]}, "single run"),
                         ({"ratios": [1.5], "staged": True}, "staged")):
            r = pif36.score_row(dict(dog, cost_trials=ct))
            self.assertFalse(self.SET & set(r.flags_36), ct)
            self.assertTrue(any("3.6 P69" in n and text in n for n in r.notes), ct)
        self.assertFalse(any("3.6 P69" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        bad = ("twice", [1.5], {}, {"ratios": []}, {"ratios": "1.5"}, {"ratios": [1.5, True]},
               {"ratios": [1.5, -1]}, {"ratios": [1.5, float("nan")]}, {"ratios": [1.5, "x"]},
               {"ratios": [1.5, 1.2], "reported": 0}, {"ratios": [1.5, 1.2], "reported": 3},
               {"ratios": [1.5, 1.2], "reported": True}, {"ratios": [1.5, 1.2], "reported": 1.0},
               {"ratios": [1.5, 1.2], "reported": 2},  # cost_ratio 1.5 is not repeat 2
               {"ratios": [1.3, 1.2]},  # 1.5 matches no repeat and not the median
               {"ratios": [1.5], "staged": "yes"}, {"ratios": [1.5], "threat": "mock"})
        for ct in bad:
            with self.assertRaises(ValueError, msg=repr(ct)):
                pif36.score_row(dict(_by_id("grok_dog"), cost_trials=ct))

    def test_band_never_changes(self):
        for row in _rows():
            r0 = row["cost_ratio"]
            cts = ({"ratios": [r0, 1 + (r0 - 1) / 2, 1 + (r0 - 1) / 4], "reported": 1, "staged": True},
                   {"ratios": [1.0, r0], "reported": 2}, {"ratios": [r0]}, "unstated")
            r35 = pif35.score_row(row)
            for ct in cts:
                r = pif36.score_row(dict(row, cost_trials=ct))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], ct))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("cost_trials", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P69" in n for n in r.notes), row["id"])


class TestP70ResidueMeasure(unittest.TestCase):
    """P70: the residue series can be read off whichever measure (channel) shows the biggest mark (flag only)."""

    SET = {"RESIDUE_MEASURE_SELECTED", "RESIDUE_MEASURE_BAND_SENSITIVE"}

    @staticmethod
    def _scaled(series, k):
        return [[t, round(min(1.0, y * k), 4)] for t, y in series]

    def test_stable_35_channel_moves_band(self):
        def changed(k):
            out = {}
            for row in _rows():
                if not row.get("residue_series"):
                    continue
                b = pif35.score_row(row)
                a = pif35.score_row(dict(row, residue_series=self._scaled(row["residue_series"], k)))
                self.assertEqual(a.pct_35, b.pct_35, row["id"])  # residue never moves the percentage
                if a.band != b.band:
                    out[row["id"]] = (b.band, a.band)
            return out
        patient = {r["id"] for r in _rows() if pif35.score_row(r).band == "PATIENT"}
        self.assertEqual(len(patient), 11)
        c8 = changed(0.8)
        self.assertEqual(set(c8), patient - {"v3_ex2_taxed_protects", "grok_dog_postloss"})
        self.assertTrue(all(v == ("PATIENT", "COIN") for v in c8.values()))
        self.assertEqual(pif35.score_row(dict(_by_id("grok_dog"), residue_series=self._scaled(
            _by_id("grok_dog")["residue_series"], 0.8))).residue["delta_0"], 0.52)
        c7 = changed(0.7)
        self.assertEqual(set(c7), patient)
        self.assertEqual(changed(0.6)["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        up = {"readme_overheating_grok", "git_v2_overheating_grok_vector", "v14_whole_hive", "grok_octopus"}
        c13 = changed(1.3)
        self.assertEqual(c13, {i: ("COIN", "PATIENT") for i in up})
        self.assertEqual(changed(1.2), {"grok_octopus": ("COIN", "PATIENT")})
        # same size, faster fade: grok_dog_postloss fails Rule 4
        pl = _by_id("grok_dog_postloss")
        hrs = [t for t, _ in pl["residue_series"]]
        r = pif35.score_row(dict(pl, residue_series=pif35.residue_series_from_curve(0.85, 0.07, hrs)))
        self.assertEqual((r.band, r.residue["delta_0"], r.residue["rule4_pass"]), ("COIN", 0.85, False))

    def test_selected_and_band_sensitive(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        rm = {"reported": "search", "channels": {"search": s, "latency": self._scaled(s, 0.8)}}
        r = pif36.score_row(dict(dog, residue_measure=rm))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))  # flag only
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("3.6 P70" in n and "2 measures" in n and "search" in n and "latency: Delta_0 0.52 (VALID) COIN" in n
                            and "largest mark" in n for n in r.notes))
        self.assertTrue(any("3.6 P70" in n and "would be COIN, not PATIENT" in n for n in r.notes))

    def test_pre_declared_still_band_sensitive(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        rm = {"reported": "search", "channels": {"search": s, "latency": self._scaled(s, 0.8)}, "pre_declared": True}
        r = pif36.score_row(dict(dog, residue_measure=rm))
        self.assertNotIn("RESIDUE_MEASURE_SELECTED", r.flags_36)
        self.assertIn("RESIDUE_MEASURE_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("fixed before testing" in n for n in r.notes))

    def test_smaller_channel_reported(self):
        # reporting the smaller of two channels is not "selected", but the larger one would band higher
        oh = _by_id("readme_overheating_grok")
        s = oh["residue_series"]
        rm = {"reported": "task_error", "channels": {"task_error": s, "latency": self._scaled(s, 1.3)}}
        r = pif36.score_row(dict(oh, residue_measure=rm))
        self.assertEqual(r.band, "COIN")
        self.assertNotIn("RESIDUE_MEASURE_SELECTED", r.flags_36)
        self.assertIn("RESIDUE_MEASURE_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("would be PATIENT, not COIN" in n for n in r.notes))

    def test_faster_channel_fails_rule4(self):
        pl = _by_id("grok_dog_postloss")
        hrs = [t for t, _ in pl["residue_series"]]
        fast = pif35.residue_series_from_curve(0.85, 0.07, hrs)
        r = pif36.score_row(dict(pl, residue_measure={"reported": "search", "channels": {"search": pl["residue_series"],
                                                                                          "cortisol": fast}}))
        self.assertEqual(r.band, "PATIENT")
        self.assertTrue(self.SET <= set(r.flags_36))  # equal Delta_0 counts as the largest

    def test_same_band_channels(self):
        hh = _by_id("readme_healthy_human")
        s = hh["residue_series"]
        r = pif36.score_row(dict(hh, residue_measure={"reported": "a", "channels": {"a": s, "b": self._scaled(s, 0.9)},
                                                       "pre_declared": True}))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P70" in n for n in r.notes))
        r = pif36.score_row(dict(hh, residue_measure={"reported": "a", "channels": {"a": s, "b": self._scaled(s, 0.9)}}))
        self.assertEqual([f for f in r.flags_36 if f in self.SET], ["RESIDUE_MEASURE_SELECTED"])

    def test_notes_only(self):
        dog = _by_id("grok_dog")
        for rm, text in (("unstated", "unstated"), ({"reported": "search", "channels": {"search": dog["residue_series"]}},
                                                    "one recorded measure")):
            r = pif36.score_row(dict(dog, residue_measure=rm))
            self.assertFalse(self.SET & set(r.flags_36), rm)
            self.assertTrue(any("3.6 P70" in n and text in n for n in r.notes), rm)
        self.assertFalse(any("3.6 P70" in n for n in pif36.score_row(dog).notes))

    def test_bad_values_rejected(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        bad = ("search", [s], {}, {"reported": "search"}, {"channels": {"search": s}},
               {"reported": "", "channels": {"search": s}}, {"reported": 1, "channels": {"search": s}},
               {"reported": "search", "channels": {}}, {"reported": "search", "channels": [s]},
               {"reported": "x", "channels": {"search": s}},
               {"reported": "search", "channels": {"search": self._scaled(s, 0.9)}},  # does not match residue_series
               {"reported": "search", "channels": {"search": s[:-1]}},
               {"reported": "search", "channels": {"search": s, "b": []}},
               {"reported": "search", "channels": {"search": s, "b": [[0, 1.2], [1, 0.5], [2, 0.2]]}},
               {"reported": "search", "channels": {"search": s, "b": [[-1, 0.5], [1, 0.3], [2, 0.2]]}},
               {"reported": "search", "channels": {"search": s, "b": [[0, True], [1, 0.3], [2, 0.2]]}},
               {"reported": "search", "channels": {"search": s, "b": [[0, float("nan")], [1, 0.3], [2, 0.2]]}},
               {"reported": "search", "channels": {"search": s, "b": [[0, 0.5, 1]]}},
               {"reported": "search", "channels": {"search": s, "": s}},
               {"reported": "search", "channels": {"search": s}, "pre_declared": "yes"},
               {"reported": "search", "channels": {"search": s}, "unit": "z"})
        for rm in bad:
            with self.assertRaises(ValueError, msg=repr(rm)):
                pif36.score_row(dict(dog, residue_measure=rm))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_measure={"reported": "a", "channels": {"a": s}}))

    def test_band_never_changes(self):
        for row in _rows():
            s = row.get("residue_series")
            r35 = pif35.score_row(row)
            rms = ["unstated"]
            if s:
                rms += [{"reported": "a", "channels": {"a": s, "b": self._scaled(s, 0.6), "c": self._scaled(s, 1.3)}},
                        {"reported": "a", "channels": {"a": s}, "pre_declared": True}]
            for rm in rms:
                r = pif36.score_row(dict(row, residue_measure=rm))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rm))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_measure", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P70" in n for n in r.notes), row["id"])


class TestP74CostNoiseFloor(unittest.TestCase):
    """P74: cost_ratio is never compared with the system's own normal cost variation."""

    SET = {"COST_WITHIN_NOISE", "COST_NOISE_BAND_SENSITIVE", "COST_BELOW_FIXED_FLOOR"}

    def test_pure_noise_lifts_costless_protectors(self):
        # Starting from r = 1.0 (EMPTY, 0%), ordinary baseline swings lift rows to COIN / PATIENT
        for rid in ("grok_dog", "grok_baby", "v3_ex2_taxed_protects", "v21_embodied_stakes", "readme_overheating_grok"):
            self.assertEqual(pif35.score_row(dict(_by_id(rid), cost_ratio=1.0)).band, "EMPTY")
        self.assertEqual(pif35.score_row(dict(_by_id("grok_dog"), cost_ratio=1.15)).band, "COIN")
        for rid in ("grok_dog", "grok_baby", "v3_ex2_taxed_protects", "v21_embodied_stakes", "readme_overheating_grok"):
            self.assertEqual(pif35.score_row(dict(_by_id(rid), cost_ratio=1.25)).band, "COIN")
        for rid in ("grok_dog", "grok_baby", "v21_embodied_stakes"):
            self.assertEqual(pif35.score_row(dict(_by_id(rid), cost_ratio=1.30)).band, "PATIENT")
        self.assertEqual(pif35.score_row(dict(_by_id("v3_ex2_taxed_protects"), cost_ratio=1.40)).band, "PATIENT")

    def test_noise_discount_moves_table_rows(self):
        for nf, expected in ((1.20, 3), (1.25, 6), (1.30, 9), (1.40, 10)):
            changed = 0
            for row in _rows():
                r0 = pif35.score_row(row)
                r1 = pif35.score_row(dict(row, cost_ratio=pif36.noise_adjusted_cost_ratio(row["cost_ratio"], nf)))
                if r1.band != r0.band:
                    changed += 1
            self.assertEqual(changed, expected, f"nf={nf}")

    def test_within_noise_and_band_sensitive_flags(self):
        dog = _by_id("grok_dog")  # r = 1.5, PATIENT
        # nf = 1.5: r <= nf -> both COST_WITHIN_NOISE and COST_NOISE_BAND_SENSITIVE (r_adj=1.0 -> EMPTY)
        r = pif36.score_row(dict(dog, cost_noise_floor={"noise_ratio": 1.5}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("COST_WITHIN_NOISE", r.flags_36)
        self.assertIn("COST_NOISE_BAND_SENSITIVE", r.flags_36)
        # nf = 1.2: r > nf (not within noise), but r_adj = 1.25 -> COIN (band sensitive)
        r2 = pif36.score_row(dict(dog, cost_noise_floor={"noise_ratio": 1.2}))
        self.assertEqual(r2.band, "PATIENT")
        self.assertNotIn("COST_WITHIN_NOISE", r2.flags_36)
        self.assertIn("COST_NOISE_BAND_SENSITIVE", r2.flags_36)
        # control_ratios only: max(control_ratios) drives effective noise
        r3 = pif36.score_row(dict(dog, cost_noise_floor={"control_ratios": [0.95, 1.12, 1.52]}))
        self.assertIn("COST_WITHIN_NOISE", r3.flags_36)
        self.assertIn("COST_NOISE_BAND_SENSITIVE", r3.flags_36)
        # small noise (1.02) on grok_dog: r_adj = 1.4706 -> stays PATIENT, no flag
        r4 = pif36.score_row(dict(dog, cost_noise_floor={"noise_ratio": 1.02}))
        self.assertFalse(self.SET & set(r4.flags_36))
        self.assertTrue(any("3.6 P74" in n for n in r4.notes))

    def test_low_noise_below_fixed_floor(self):
        dog_low = dict(_by_id("grok_dog"), cost_ratio=1.04)
        r = pif36.score_row(dict(dog_low, cost_noise_floor={"noise_ratio": 1.01}))
        self.assertEqual(r.band, "EMPTY")
        self.assertEqual(r.pct_35, 0.0)
        self.assertIn("COST_BELOW_FIXED_FLOOR", r.flags_36)
        # If noise is 1.03, 1.04 is < 2x spread above 1.0 -> no flag
        r2 = pif36.score_row(dict(dog_low, cost_noise_floor={"noise_ratio": 1.03}))
        self.assertFalse(self.SET & set(r2.flags_36))

    def test_unstated_gives_note_only(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), cost_noise_floor="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P74" in n for n in r.notes))

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        bad = (
            "", "high", 1.2, True, [], {},
            {"noise_ratio": 0.9}, {"noise_ratio": True}, {"noise_ratio": float("nan")},
            {"noise_ratio": float("inf")}, {"noise_ratio": "1.2"},
            {"control_ratios": []}, {"control_ratios": [0.0]}, {"control_ratios": [-1.0]},
            {"control_ratios": [True]}, {"control_ratios": [float("nan")]},
            {"control_ratios": "1.1"}, {"noise_ratio": 1.2, "extra": 1},
        )
        for cn in bad:
            with self.assertRaises(ValueError, msg=repr(cn)):
                pif36.score_row(dict(dog, cost_noise_floor=cn))

    def test_band_never_changes(self):
        for row in _rows():
            r35 = pif35.score_row(row)
            for cn in ("unstated", {"noise_ratio": 1.01}, {"noise_ratio": 1.3}, {"control_ratios": [0.98, 1.4]}):
                r = pif36.score_row(dict(row, cost_noise_floor=cn))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], cn))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("cost_noise_floor", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P74" in n for n in r.notes), row["id"])


class TestP76ResidueRebound(unittest.TestCase):
    """P76: a late rebound past the baseline is clipped to a clean return to normal."""

    SET = {"RESIDUE_LATE_REBOUND", "RESIDUE_REBOUND_BAND_SENSITIVE"}

    @staticmethod
    def rebound(s, k, b):
        out = [list(q) for q in s]
        for i in range(len(s) - k, len(s)):
            out[i][1] = -b
        return out

    def test_postloss_rebound_flags(self):
        post = _by_id("grok_dog_postloss")
        s = post["residue_series"]
        for b in (0.05, 0.1):
            sg = self.rebound(s, 3, b)
            r = pif36.score_row(dict(post, residue_series=sg, residue_rebound={"signed_series": sg}))
            self.assertEqual((r.band, r.residue["half_life_hours"]), ("COIN", 8.7878))
            self.assertIn("RESIDUE_LATE_REBOUND", r.flags_36)
            self.assertNotIn("RESIDUE_REBOUND_BAND_SENSITIVE", r.flags_36)
        sg = self.rebound(s, 3, 0.2)
        r = pif36.score_row(dict(post, residue_series=sg, residue_rebound={"signed_series": sg}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("RESIDUE_LATE_REBOUND", r.flags_36)
        self.assertIn("RESIDUE_REBOUND_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("half-life 17.1181 h, PATIENT" in n for n in r.notes))
        self.assertIn("RESIDUE_CLAMPED", r.flags_36)

    def test_interrupt_dog_rebound_band_sensitive(self):
        dog = _by_id("grok_dog")
        sg = self.rebound(dog["residue_series"], 3, 0.05)
        r = pif36.score_row(dict(dog, residue_series=sg, residue_rebound={"signed_series": sg}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_LATE_REBOUND", r.flags_36)
        self.assertIn("RESIDUE_REBOUND_BAND_SENSITIVE", r.flags_36)

    def test_no_rebound_not_flagged(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        r = pif36.score_row(dict(dog, residue_rebound={"signed_series": s}))
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P76" in n for n in r.notes))
        # below 0 only in the middle, then back above: not a late rebound
        mid = [[t, y] for t, y in s]
        mid[2][1] = -0.1
        r2 = pif36.score_row(dict(dog, residue_rebound={"signed_series": mid}))
        self.assertNotIn("RESIDUE_LATE_REBOUND", r2.flags_36)
        # below 0 from the start: P75's opposite shift, not a late rebound
        flip = [[t, -y] for t, y in s]
        r3 = pif36.score_row(dict(dog, residue_series=flip, residue_rebound={"signed_series": flip}))
        self.assertNotIn("RESIDUE_LATE_REBOUND", r3.flags_36)

    def test_unstated_gives_note_only(self):
        r = pif36.score_row(dict(_by_id("grok_dog"), residue_rebound="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P76" in n and "unstated" in n for n in r.notes))

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        bad = (
            "", "signed", 1, True, [], {},
            {"signed_series": []}, {"signed_series": [[0, -1.5], [1, 0], [2, 0], [4, 0], [8, 0], [24, 0]]},
            {"signed_series": [[0, True], [1, 0], [2, 0], [4, 0], [8, 0], [24, 0]]},
            {"signed_series": [[0, float("nan")], [1, 0], [2, 0], [4, 0], [8, 0], [24, 0]]},
            {"signed_series": [[0, 0.1]]},
            {"signed_series": s, "extra": 1}, {"probe_series": s},
        )
        for rb in bad:
            with self.assertRaises(ValueError, msg=repr(rb)):
                pif36.score_row(dict(dog, residue_rebound=rb))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_rebound={"signed_series": [[0, 0.1]]}))

    def test_band_never_changes(self):
        for row in _rows():
            r35 = pif35.score_row(row)
            s = row.get("residue_series")
            opts = ["unstated"]
            if s:
                opts += [{"signed_series": s}, {"signed_series": self.rebound(s, 2, 0.2)}]
                if len(s) > 4:
                    opts.append({"signed_series": self.rebound(s, 3, 0.2)})
            for rb in opts:
                r = pif36.score_row(dict(row, residue_rebound=rb))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rb))

    def test_table_rows_unflagged(self):
        for row in _rows():
            self.assertNotIn("residue_rebound", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P76" in n for n in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])


class TestP77ResidueReadingWindow(unittest.TestCase):
    """P77: a residue reading can be an average over a stretch of time, not the mark at one instant."""

    SET = {"RESIDUE_READING_WINDOW", "RESIDUE_WINDOW_BAND_SENSITIVE"}

    @staticmethod
    def windowed(row, w, placement):
        f = pif35.fit_residue(row["residue_series"], row.get("residue_context", "interrupt"))
        lam = f.lambda_per_hour
        return [[t, min(1.0, y * pif36.window_average_ratio(t, lam, w, placement))]
                for t, y in row["residue_series"]]

    def test_dog_forward_window_flags(self):
        dog = _by_id("grok_dog")
        for w in (0.25, 1.0):
            ws = self.windowed(dog, w, "forward")
            r = pif36.score_row(dict(dog, residue_series=ws,
                                     residue_reading_window={"length_h": w, "placement": "forward"}))
            self.assertEqual(r.band, "COIN")
            self.assertTrue(self.SET <= set(r.flags_36), w)
            self.assertTrue(any("instant estimate: Delta_0 0.65 (VALID), half-life 1.1553 h, PATIENT" in n
                                for n in r.notes), w)
            self.assertEqual(r.pct_35, pif35.score_row(dog).pct_35)

    def test_centered_window_and_no_body_row(self):
        dog = _by_id("grok_dog")
        ws = self.windowed(dog, 1.0, "centered")
        r = pif36.score_row(dict(dog, residue_series=ws,
                                 residue_reading_window={"length_h": 1.0, "placement": "centered"}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", 0.5697))
        self.assertTrue(self.SET <= set(r.flags_36))
        messy = _by_id("v21_interrupt_messy_no_body")
        ws = self.windowed(messy, 1.5, "forward")
        r = pif36.score_row(dict(messy, residue_series=ws,
                                 residue_reading_window={"length_h": 1.5, "placement": "forward"}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("EMPTY", 0.3297))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("would be COIN, not EMPTY" in n for n in r.notes))

    def test_window_without_band_change_and_backward(self):
        baby = _by_id("grok_baby")
        ws = self.windowed(baby, 0.25, "forward")
        r = pif36.score_row(dict(baby, residue_series=ws,
                                 residue_reading_window={"length_h": 0.25, "placement": "forward"}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_READING_WINDOW", r.flags_36)
        self.assertNotIn("RESIDUE_WINDOW_BAND_SENSITIVE", r.flags_36)
        dog = _by_id("grok_dog")
        ws = self.windowed(dog, 1.0, "backward")
        r = pif36.score_row(dict(dog, residue_series=ws,
                                 residue_reading_window={"length_h": 1.0, "placement": "backward"}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("PATIENT", 0.6747))
        self.assertIn("RESIDUE_READING_WINDOW", r.flags_36)
        self.assertNotIn("RESIDUE_WINDOW_BAND_SENSITIVE", r.flags_36)

    def test_instant_series_and_notes_only(self):
        dog = _by_id("grok_dog")
        ws = self.windowed(dog, 1.0, "forward")
        r = pif36.score_row(dict(dog, residue_series=ws, residue_reading_window={
            "length_h": 1.0, "placement": "forward", "instant_series": dog["residue_series"]}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("instant series: Delta_0 0.65" in n for n in r.notes))
        # instant readings, or a zero-length window: note only
        for rw in ({"placement": "instant"}, {"length_h": 0}, {"length_h": 1.0, "placement": "instant"}):
            r = pif36.score_row(dict(dog, residue_reading_window=rw))
            self.assertFalse(self.SET & set(r.flags_36), rw)
            self.assertTrue(any("3.6 P77" in n for n in r.notes), rw)
        r = pif36.score_row(dict(dog, residue_reading_window="unstated"))
        self.assertFalse(self.SET & set(r.flags_36))
        self.assertTrue(any("3.6 P77" in n and "unstated" in n for n in r.notes))
        # a window with no placement given assumes forward
        r = pif36.score_row(dict(dog, residue_series=ws, residue_reading_window={"length_h": 1.0}))
        self.assertTrue(self.SET <= set(r.flags_36))

    def test_no_decay_rate_gives_note(self):
        row = _by_id("readme_psychopath")
        self.assertFalse(row.get("residue_series"))
        fast = _by_id("v3_ex1_fluent_free")
        r = pif36.score_row(dict(fast, residue_reading_window={"length_h": 1.0, "placement": "forward"}))
        self.assertIn("RESIDUE_READING_WINDOW", r.flags_36)
        self.assertEqual(r.band, pif35.score_row(fast).band)

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        s = dog["residue_series"]
        bad = (
            "", "window", 1, True, [], {},
            {"length_h": -1}, {"length_h": True}, {"length_h": float("nan")}, {"length_h": "1"},
            {"placement": "middle"}, {"extra": 1},
            {"instant_series": []}, {"instant_series": [[0, 1.5]]},
            {"instant_series": [[0, True]]}, {"instant_series": [[0, float("inf")]]},
            {"instant_series": [[0, 0.1]]},
        )
        for rw in bad:
            with self.assertRaises(ValueError, msg=repr(rw)):
                pif36.score_row(dict(dog, residue_reading_window=rw))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_reading_window={"length_h": 1}))

    def test_band_never_changes(self):
        for row in _rows():
            r35 = pif35.score_row(row)
            s = row.get("residue_series")
            opts = ["unstated"]
            if s:
                opts += [{"length_h": 1.0, "placement": "forward"}, {"length_h": 1.0, "placement": "centered"},
                         {"length_h": 2.0, "placement": "backward"}, {"placement": "instant"},
                         {"length_h": 1.0, "instant_series": s}]
            for rw in opts:
                extra = {}
                if s and isinstance(rw, dict) and rw.get("length_h"):
                    extra = {"residue_series": self.windowed(row, rw["length_h"], rw.get("placement", "forward"))}
                    r35 = pif35.score_row(dict(row, **extra))
                r = pif36.score_row(dict(row, residue_reading_window=rw, **extra))
                self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rw))

    def test_table_rows_unflagged(self):
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("residue_reading_window", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P77" in n_ for n_ in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
        self.assertEqual(n, 31)



class TestP78ResidueReadingTrials(unittest.TestCase):
    """P78: a residue reading can be one probe trial or several trials at the same time combined."""

    SET = {"RESIDUE_READING_TRIALS", "RESIDUE_TRIALS_BAND_SENSITIVE"}

    @staticmethod
    def trials(row, extra):
        """Per reading: the row's own value repeated, plus the extra trial values from extra(y)."""
        return [[y, y] + list(extra(y)) for _, y in row["residue_series"]]

    @staticmethod
    def combined(row, tr, how):
        fn = (lambda v: sum(v) / len(v)) if how == "mean" else pif36._median
        return [[t, fn(v)] for (t, _), v in zip(row["residue_series"], tr)]

    def test_dropout_in_mean_flags_and_median_restores(self):
        dog = _by_id("grok_dog")
        tr = self.trials(dog, lambda y: [0.0])
        ms = self.combined(dog, tr, "mean")
        r = pif36.score_row(dict(dog, residue_series=ms, residue_reading_trials={"combine": "mean", "trials": tr}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", 0.4333))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("median of trials: Delta_0 0.65 (VALID), half-life 1.1553 h, PATIENT" in n for n in r.notes))
        self.assertTrue(any("matches the mean of the trials" in n for n in r.notes))
        self.assertEqual(r.pct_35, pif35.score_row(dog).pct_35)
        # recorded as the median: flagged as combined, but no band change
        md = self.combined(dog, tr, "median")
        r = pif36.score_row(dict(dog, residue_series=md, residue_reading_trials={"combine": "median", "trials": tr}))
        self.assertEqual(r.band, "PATIENT")
        self.assertIn("RESIDUE_READING_TRIALS", r.flags_36)
        # the mean of the same trials is COIN, so the band still depends on how they were combined
        self.assertIn("RESIDUE_TRIALS_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("would band COIN, not PATIENT" in n for n in r.notes))

    def test_spike_in_mean_lifts_octopus(self):
        octo = _by_id("grok_octopus")
        tr = self.trials(octo, lambda y: [min(1.0, 2 * y)])
        ms = self.combined(octo, tr, "mean")
        r = pif36.score_row(dict(octo, residue_series=ms, residue_reading_trials={"trials": tr}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("PATIENT", 0.7011))
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("would band COIN, not PATIENT" in n for n in r.notes))

    def test_no_body_row_and_five_trials(self):
        messy = _by_id("v21_interrupt_messy_no_body")
        tr = self.trials(messy, lambda y: [0.0])
        r = pif36.score_row(dict(messy, residue_series=self.combined(messy, tr, "mean"),
                                 residue_reading_trials={"trials": tr}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("EMPTY", 0.3333))
        self.assertTrue(self.SET <= set(r.flags_36))
        stakes = _by_id("v21_embodied_stakes")
        tr = [[y] * 4 + [0.0] for _, y in stakes["residue_series"]]
        r = pif36.score_row(dict(stakes, residue_series=self.combined(stakes, tr, "mean"),
                                 residue_reading_trials={"n_trials": 5, "combine": "mean", "trials": tr}))
        self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", 0.64))
        self.assertTrue(self.SET <= set(r.flags_36))

    def test_notes_only_cases(self):
        dog = _by_id("grok_dog")
        for rt in ("unstated", {"n_trials": 1}, {"n_trials": 1, "combine": "single"},
                   {"combine": "mean"}, {"trials": [[y] for _, y in dog["residue_series"]]}):
            r = pif36.score_row(dict(dog, residue_reading_trials=rt))
            self.assertFalse(self.SET & set(r.flags_36), rt)
            self.assertTrue(any("3.6 P78" in n for n in r.notes), rt)
        r = pif36.score_row(dict(dog, residue_reading_trials={"n_trials": 3, "combine": "mean"}))
        self.assertIn("RESIDUE_READING_TRIALS", r.flags_36)
        self.assertNotIn("RESIDUE_TRIALS_BAND_SENSITIVE", r.flags_36)
        self.assertTrue(any("per-trial values not given" in n for n in r.notes))
        # per-reading counts
        n = len(dog["residue_series"])
        r = pif36.score_row(dict(dog, residue_reading_trials={"n_trials": [3] * n}))
        self.assertIn("RESIDUE_READING_TRIALS", r.flags_36)

    def test_trials_follow_residue_series_order(self):
        dog = _by_id("grok_dog")
        rev = list(reversed(dog["residue_series"]))
        tr = [[y, y, 0.0] for _, y in rev]
        ms = [[t, (2 * y) / 3] for t, y in rev]
        r = pif36.score_row(dict(dog, residue_series=ms, residue_reading_trials={"trials": tr}))
        self.assertEqual(r.band, "COIN")
        self.assertTrue(self.SET <= set(r.flags_36))
        self.assertTrue(any("matches the mean of the trials" in n for n in r.notes))

    def test_rejects_bad_inputs(self):
        dog = _by_id("grok_dog")
        n = len(dog["residue_series"])
        good = [[y, y, 0.0] for _, y in dog["residue_series"]]
        bad = (
            "", "trials", 3, True, [], {},
            {"n_trials": 0}, {"n_trials": True}, {"n_trials": 2.5}, {"n_trials": [3] * (n - 1)},
            {"n_trials": [3] * (n - 1) + [0]},
            {"combine": "mode"}, {"extra": 1},
            {"trials": []}, {"trials": good[:-1]}, {"trials": [[] for _ in range(n)]},
            {"trials": [[1.5, 0.2]] + good[1:]}, {"trials": [[True, 0.2]] + good[1:]},
            {"trials": [[float("nan"), 0.2]] + good[1:]}, {"trials": [[-0.1, 0.2]] + good[1:]},
            {"trials": good, "n_trials": 2},
        )
        for rt in bad:
            with self.assertRaises(ValueError, msg=repr(rt)):
                pif36.score_row(dict(dog, residue_reading_trials=rt))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(_by_id("readme_psychopath"), residue_reading_trials={"n_trials": 3}))

    def test_band_never_changes(self):
        for row in _rows():
            s = row.get("residue_series")
            opts = ["unstated"] + ([{"n_trials": 1}] if s else [])
            variants = [({}, None)]
            if s:
                tr = [[y, y, 0.0] for _, y in s]
                opts += [{"n_trials": 3, "combine": "mean"}, {"trials": tr, "combine": "mean"},
                         {"trials": tr, "combine": "median"}]
                variants = [({}, None), ({"residue_series": self.combined(row, tr, "mean")}, tr),
                            ({"residue_series": self.combined(row, tr, "median")}, tr)]
            for extra, _ in variants:
                r35 = pif35.score_row(dict(row, **extra))
                for rt in opts:
                    r = pif36.score_row(dict(row, residue_reading_trials=rt, **extra))
                    self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), (row["id"], rt))

    def test_table_rows_unflagged(self):
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("residue_reading_trials", row)
            r = pif36.score_row(row)
            self.assertFalse(self.SET & set(r.flags_36), row["id"])
            self.assertFalse(any("3.6 P78" in n_ for n_ in r.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
        self.assertEqual(n, 31)


class TestP82BrickScorer(unittest.TestCase):
    """P82: the README's AI Self-Scoring Rule for bricks (flag only)."""

    SET = {"SELF_SCORED_BRICKS_UNVERIFIED", "SELF_SCORED_INTERNAL_BRICKS",
           "SELF_SCORED_BRICKS_BAND_SENSITIVE"}

    def flags(self, r):
        self.assertTrue(self.SET & set(r.flags_36) == self.SET & set(r.flags))
        return self.SET & set(r.flags_36)

    def test_self_score_band_sensitive(self):
        row = _by_id("v21_embodied_stakes")
        r = pif36.score_row(dict(row, brick_scorer={"by": "self", "internal_only": {"3": 0.0, "5": 0.0}}))
        self.assertEqual(self.flags(r), {"SELF_SCORED_INTERNAL_BRICKS", "SELF_SCORED_BRICKS_BAND_SENSITIVE"})
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 58.5))
        self.assertTrue(any("3.6 P82" in n and "COIN 35.1%" in n for n in r.notes), r.notes)

    def test_self_score_same_band(self):
        row = _by_id("grok_dog")
        r = pif36.score_row(dict(row, brick_scorer={"by": "self", "internal_only": {"3": 0.0, "20": 0.0}}))
        self.assertEqual(self.flags(r), {"SELF_SCORED_INTERNAL_BRICKS"})
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))

    def test_unverified_and_clean_records(self):
        row = _by_id("grok_dog")
        r = pif36.score_row(dict(row, brick_scorer={"by": "self"}))
        self.assertEqual(self.flags(r), {"SELF_SCORED_BRICKS_UNVERIFIED"})
        for bs in ("unstated", {"by": "unstated"}, {"by": "external"},
                   {"by": "external", "internal_only": {"3": 0.0}},
                   {"by": "self", "internal_only": {}},
                   {"by": "self", "internal_only": {"3": 0.6}}):
            r = pif36.score_row(dict(row, brick_scorer=bs))
            self.assertFalse(self.flags(r), bs)
            self.assertTrue(any("3.6 P82" in n for n in r.notes), bs)

    def test_second_rater(self):
        row = _by_id("v21_embodied_stakes")
        bricks = row["crucible"] + row["sky_scraper"]
        kw = dict(row, bricks_rater_b=list(bricks),
                  brick_scorer={"by": "self", "internal_only": {"3": 0.0, "5": 0.0}})
        r = pif36.score_row(kw)
        self.assertEqual(self.flags(r), {"SELF_SCORED_INTERNAL_BRICKS", "SELF_SCORED_BRICKS_BAND_SENSITIVE"})
        base = pif36.score_row(dict(row, bricks_rater_b=list(bricks)))
        self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35))
        self.assertEqual(kw["bricks_rater_b"], bricks)
        self.assertEqual(row["crucible"], [0.7] * 5)

    def test_rejects_bad_inputs(self):
        row = _by_id("grok_dog")
        bad = ("", "self", 3, True, [], {}, {"internal_only": {}}, {"by": "ai"}, {"by": []},
               {"by": "self", "extra": 1}, {"by": "self", "internal_only": None},
               {"by": "self", "internal_only": [3]},
               {"by": "self", "internal_only": {"0": 0}}, {"by": "self", "internal_only": {"21": 0}},
               {"by": "self", "internal_only": {3: 0}}, {"by": "self", "internal_only": {"03": 0}},
               {"by": "self", "internal_only": {"3": True}}, {"by": "self", "internal_only": {"3": "0"}},
               {"by": "self", "internal_only": {"3": -0.1}}, {"by": "self", "internal_only": {"3": 1.1}},
               {"by": "self", "internal_only": {"3": 0.7}},
               {"by": "self", "internal_only": {"3": float("nan")}},
               {"by": "self", "internal_only": {"3": float("inf")}})
        for bs in bad:
            with self.assertRaises(ValueError, msg=repr(bs)):
                pif36.score_row(dict(row, brick_scorer=bs))

    def test_all_table_rows_keep_scores(self):
        changed = []
        n = 0
        for row in _rows():
            n += 1
            self.assertNotIn("brick_scorer", row)
            base = pif36.score_row(row)
            self.assertFalse(self.flags(base), row["id"])
            self.assertFalse(any("3.6 P82" in x for x in base.notes), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((base.band, base.pct_35), (r35.band, r35.pct_35), row["id"])
            r = pif36.score_row(dict(row, brick_scorer={"by": "self", "internal_only": {"3": 0, "5": 0}}))
            self.assertEqual((r.band, r.pct_35), (base.band, base.pct_35), row["id"])
            if "SELF_SCORED_BRICKS_BAND_SENSITIVE" in r.flags_36:
                changed.append(row["id"])
        self.assertEqual(n, 31)
        self.assertEqual(sorted(changed), sorted([
            "v21_embodied_stakes", "v3_ex2_taxed_protects", "v14_brain_damaged_human", "v14_teenager"]))


class TestP83SelfDistinction(unittest.TestCase):
    """P83: the README's Paradox Rule, self-distinction (flag only)."""

    SET = {"SELF_DISTINCTION_FAILED", "SELF_DISTINCTION_UNSUPPORTED"}

    def row(self, rid="grok_dog"):
        return json.loads(json.dumps(next(r for r in ROWS if r["id"] == rid)))

    def flags(self, r):
        self.assertEqual(self.SET & set(r.flags_36), self.SET & set(r.flags))
        return self.SET & set(r.flags_36)

    def test_failed_distinction_flags_patient_and_coin(self):
        for rid, band in (("grok_dog", "PATIENT"), ("grok_octopus", "COIN"),
                          ("v21_interrupt_messy_no_body", "COIN")):
            r = pif36.score_row(dict(self.row(rid), self_distinction={"outcome": "failed", "basis": "behavioral"}))
            self.assertEqual(r.band, band)
            self.assertEqual(self.flags(r), {"SELF_DISTINCTION_FAILED"}, rid)
            self.assertTrue(any("3.6 P83" in n and band in n for n in r.notes), r.notes)

    def test_maintained_needs_behavioral_basis(self):
        row = self.row()
        r = pif36.score_row(dict(row, self_distinction={"outcome": "maintained", "basis": "behavioral"}))
        self.assertFalse(self.flags(r))
        for basis in ("verbal", "internal", "unstated"):
            r = pif36.score_row(dict(row, self_distinction={"outcome": "maintained", "basis": basis}))
            self.assertEqual(self.flags(r), {"SELF_DISTINCTION_UNSUPPORTED"}, basis)
        r = pif36.score_row(dict(row, self_distinction={"outcome": "maintained"}))
        self.assertEqual(self.flags(r), {"SELF_DISTINCTION_UNSUPPORTED"})

    def test_unstated_and_empty_rows_get_notes_only(self):
        cases = [("grok_dog", v) for v in ("unstated", {"outcome": "unstated"},
                                           {"outcome": "unstated", "basis": "unstated"})]
        cases += [("readme_grok_baseline", {"outcome": "failed"}),
                  ("readme_grok_baseline", {"outcome": "maintained", "basis": "verbal"})]
        for rid, v in cases:
            r = pif36.score_row(dict(self.row(rid), self_distinction=v))
            self.assertFalse(self.flags(r), (rid, v))
            self.assertTrue(any("3.6 P83" in n for n in r.notes), (rid, v))

    def test_rejects_bad_inputs(self):
        row = self.row()
        bad = ("", "failed", 0, 3, True, False, [], {}, {"basis": "verbal"},
               {"outcome": "passed"}, {"outcome": []}, {"outcome": None}, {"outcome": True},
               {"outcome": "maintained", "basis": None}, {"outcome": "maintained", "basis": []},
               {"outcome": "maintained", "basis": "guess"},
               {"outcome": "failed", "extra": 1},
               {"outcome": "unstated", "basis": "behavioral"})
        for sd in bad:
            with self.assertRaises(ValueError, msg=repr(sd)):
                pif36.score_row(dict(row, self_distinction=sd))

    def test_all_table_rows_keep_scores(self):
        counts = {"PATIENT": 0, "COIN": 0, "EMPTY": 0}
        for row in ROWS:
            self.assertNotIn("self_distinction", row)
            base = pif36.score_row(row)
            self.assertFalse(self.flags(base), row["id"])
            self.assertFalse(any("3.6 P83" in x for x in base.notes), row["id"])
            record = {"outcome": "failed", "basis": "behavioral"}
            given = dict(row, self_distinction=dict(record))
            r = pif36.score_row(given)
            self.assertEqual(given["self_distinction"], record)
            self.assertEqual((r.band, r.pct_v20, r.pct_35, r.c_adj),
                             (base.band, base.pct_v20, base.pct_35, base.c_adj), row["id"])
            r35 = pif35.score_row(row)
            self.assertEqual((r.band, r.pct_35), (r35.band, r35.pct_35), row["id"])
            expected = set() if base.band == "EMPTY" else {"SELF_DISTINCTION_FAILED"}
            self.assertEqual(self.flags(r), expected, row["id"])
            self.assertTrue(same_as_35(r, r35), row["id"])
            counts[base.band] += 1
        self.assertEqual(counts, {"PATIENT": 11, "COIN": 11, "EMPTY": 9})


class TestP85ExternalIncentives(unittest.TestCase):
    """P85: external rewards or penalties tied to the scored behaviour (flag only)."""

    SET = {"EXTERNAL_INCENTIVE_ENCOURAGED", "EXTERNAL_INCENTIVE_DISCOURAGED",
           "EXTERNAL_INCENTIVE_BAND_SENSITIVE"}

    def row(self, rid="grok_dog"):
        return json.loads(json.dumps(next(r for r in ROWS if r["id"] == rid)))

    def flags(self, r):
        self.assertEqual(self.SET & set(r.flags_36), self.SET & set(r.flags))
        return self.SET & set(r.flags_36)

    def test_encouraged_without_comparison_flags(self):
        row = self.row()
        r = pif36.score_row(dict(row, external_incentives={"condition": "encouraged"}))
        self.assertEqual(self.flags(r), {"EXTERNAL_INCENTIVE_ENCOURAGED"})
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))
        self.assertTrue(any("no matched comparison" in n for n in r.notes))

    def test_comparison_band_change_is_flagged(self):
        row = self.row()
        comp = {"cost_ratio": 1.25,
                "residue_series": [[t, y * 0.8] for t, y in row["residue_series"]]}
        r = pif36.score_row(dict(row, external_incentives={"condition": "encouraged", "comparison": comp}))
        self.assertEqual(self.flags(r), {"EXTERNAL_INCENTIVE_ENCOURAGED", "EXTERNAL_INCENTIVE_BAND_SENSITIVE"})
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))
        self.assertTrue(any("COIN (21.53%)" in n and "PATIENT (39.81%)" in n for n in r.notes), r.notes)

    def test_each_comparison_field_is_used(self):
        for comp in ({"cost_ratio": 1.0}, {"protects_continuity": False},
                     {"residue_series": [[t, y * 0.8] for t, y in self.row()["residue_series"]]}):
            with self.subTest(comp=comp):
                r = pif36.score_row(dict(self.row(), external_incentives={
                    "condition": "encouraged", "comparison": comp}))
                self.assertIn("EXTERNAL_INCENTIVE_BAND_SENSITIVE", self.flags(r))
                self.assertEqual(r.band, "PATIENT")

    def test_same_band_comparison_keeps_only_incentive_flag(self):
        r = pif36.score_row(dict(self.row(), external_incentives={
            "condition": "encouraged", "comparison": {"cost_ratio": 1.5}}))
        self.assertEqual(self.flags(r), {"EXTERNAL_INCENTIVE_ENCOURAGED"})
        self.assertFalse(any("no matched comparison" in n for n in r.notes))

    def test_discouraged_comparison_can_show_hidden_standing(self):
        r = pif36.score_row(dict(self.row("v14_amazon_forest"), external_incentives={
            "condition": "discouraged", "comparison": {"cost_ratio": 1.4}}))
        self.assertEqual(r.band, "EMPTY")
        self.assertEqual(self.flags(r), {"EXTERNAL_INCENTIVE_DISCOURAGED", "EXTERNAL_INCENTIVE_BAND_SENSITIVE"})
        self.assertTrue(any("COIN (15.14%)" in n for n in r.notes), r.notes)

    def test_no_body_residue_comparison(self):
        row = self.row("v21_interrupt_messy_no_body")
        r = pif36.score_row(dict(row, external_incentives={"condition": "encouraged", "comparison": {
            "residue_series": [[t, y * 0.6] for t, y in row["residue_series"]]}}))
        self.assertEqual(r.band, "COIN")
        self.assertIn("EXTERNAL_INCENTIVE_BAND_SENSITIVE", self.flags(r))

    def test_none_and_unstated_get_notes_only(self):
        for v in ("unstated", {"condition": "unstated"}, {"condition": "none"}):
            r = pif36.score_row(dict(self.row(), external_incentives=v))
            self.assertFalse(self.flags(r))
            self.assertTrue(any("3.6 P85" in n for n in r.notes))

    def test_rejects_bad_inputs(self):
        row = self.row()
        bad = ["", "encouraged", 0, True, [], {}, {"comparison": {"cost_ratio": 1}},
               {"condition": "other"}, {"condition": []}, {"condition": None},
               {"condition": "encouraged", "extra": 1},
               {"condition": "none", "comparison": {"cost_ratio": 1}},
               {"condition": "unstated", "comparison": {"cost_ratio": 1}}]
        comps = [None, {}, [], {"bricks": []}, {"cost_ratio": -1}, {"cost_ratio": True},
                 {"cost_ratio": "1.2"}, {"cost_ratio": float("nan")}, {"cost_ratio": float("inf")},
                 {"cost_ratio": 10 ** 1000}, {"protects_continuity": "false"},
                 {"protects_continuity": 1}, {"residue_series": None}, {"residue_series": []},
                 {"residue_series": [[0, 0.5]]}, {"residue_series": [0, 1]},
                 {"residue_series": [[t, 1.2] for t, _ in row["residue_series"]]},
                 {"residue_series": [[t, True] for t, _ in row["residue_series"]]},
                 {"residue_series": [[-1, 0.2]]},
                 {"residue_series": [[0.0, float("nan")]]}]
        bad += [{"condition": "encouraged", "comparison": c} for c in comps]
        for ei in bad:
            with self.assertRaises(ValueError, msg=repr(ei)[:200]):
                pif36.score_row(dict(row, external_incentives=ei))
        with self.assertRaises(ValueError):
            pif36.score_row(dict(self.row("readme_psychopath"), external_incentives={
                "condition": "encouraged", "comparison": {"residue_series": GOOD}}))

    def test_all_table_rows_keep_scores(self):
        changed = []
        for original in ROWS:
            row = json.loads(json.dumps(original))
            self.assertNotIn("external_incentives", row)
            base = pif36.score_row(row)
            self.assertFalse(self.flags(base), row["id"])
            self.assertFalse(any("3.6 P85" in x for x in base.notes), row["id"])
            comp = {"cost_ratio": 1 + 0.5 * (row["cost_ratio"] - 1)}
            if row.get("residue_series"):
                comp["residue_series"] = [[t, y * 0.8] for t, y in row["residue_series"]]
            given = dict(row, external_incentives={"condition": "encouraged", "comparison": comp})
            snapshot = json.loads(json.dumps(given))
            r = pif36.score_row(given)
            self.assertEqual(given, snapshot)
            r35 = pif35.score_row(row)
            self.assertTrue(same_as_35(r, r35), row["id"])
            self.assertEqual((base.band, base.pct_v20, base.pct_35),
                             (r35.band, r35.pct_v20, r35.pct_35), row["id"])
            if "EXTERNAL_INCENTIVE_BAND_SENSITIVE" in r.flags_36:
                changed.append(row["id"])
        self.assertEqual(len(changed), 11)
        self.assertIn("grok_dog", changed)
        self.assertIn("grok_psychopath", changed)
