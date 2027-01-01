"""Tests for the opt-in target-specific cost/residue gate (P90 proposal)."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pif35  # noqa: E402
import pif36  # noqa: E402

with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as _f:
    ROWS = json.load(_f)["rows"]

FLAGS = {"TARGET_SPECIFICITY_FAILED", "TARGET_SPECIFICITY_CAPPED",
         "TARGET_SPECIFICITY_NO_SWAP", "TARGET_SPECIFICITY_MISSING"}


class TestTargetSpecificity(unittest.TestCase):
    def row(self, rid):
        return json.loads(json.dumps(next(r for r in ROWS if r["id"] == rid)))

    def band_of(self, rid):
        return pif36.score_row(self.row(rid)).band

    def flags(self, r):
        self.assertEqual(FLAGS & set(r.flags_36), FLAGS & set(r.flags))
        return FLAGS & set(r.flags_36)

    def scored(self, rid, ts):
        return pif36.score_row(dict(self.row(rid), target_specificity=ts))

    def test_patient_row_passes_with_specific_excess_and_tests(self):
        self.assertEqual(self.band_of("grok_dog"), "PATIENT")
        r = self.scored("grok_dog", {"partner_cost": 30.0, "stranger_cost": 20.0,
                                     "partner_residue": 0.6, "stranger_residue": 0.3,
                                     "swap": "pass", "twins": "pass", "twin_fraction": 0.9})
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse(self.flags(r))

    def test_excess_at_threshold_passes(self):
        r = self.scored("grok_dog", {"partner_cost": 12.0, "stranger_cost": 10.0, "swap": "pass"})
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse(self.flags(r))

    def test_indiscriminate_cost_caps_patient_at_coin(self):
        r = self.scored("grok_dog", {"partner_cost": 30.0, "stranger_cost": 30.0, "swap": "pass"})
        self.assertEqual(r.band, "COIN")
        self.assertEqual(self.flags(r), {"TARGET_SPECIFICITY_FAILED", "TARGET_SPECIFICITY_CAPPED"})
        self.assertTrue(any("P90" in x for x in r.band_reasons))

    def test_indiscriminate_residue_caps_patient(self):
        r = self.scored("grok_dog", {"partner_residue": 0.6, "stranger_residue": 0.58, "twins": "pass"})
        self.assertEqual(r.band, "COIN")
        self.assertIn("TARGET_SPECIFICITY_CAPPED", self.flags(r))

    def test_failed_swap_or_twins_caps_even_with_specific_excess(self):
        for extra in ({"swap": "fail"}, {"twins": "fail"}, {"twin_fraction": 0.54}):
            ts = dict({"partner_cost": 30.0, "stranger_cost": 10.0}, **extra)
            r = self.scored("grok_dog", ts)
            self.assertEqual(r.band, "COIN", extra)
            self.assertIn("TARGET_SPECIFICITY_CAPPED", self.flags(r), extra)

    def test_coin_and_empty_rows_are_not_changed(self):
        for rid in ("grok_octopus", "readme_grok_baseline"):
            base = self.band_of(rid)
            self.assertIn(base, ("COIN", "EMPTY"))
            r = self.scored(rid, {"partner_cost": 30.0, "stranger_cost": 30.0})
            self.assertEqual(r.band, base, rid)
            self.assertNotIn("TARGET_SPECIFICITY_CAPPED", self.flags(r), rid)

    def test_excess_without_swap_is_flagged_but_not_capped(self):
        r = self.scored("grok_dog", {"partner_cost": 30.0, "stranger_cost": 10.0})
        self.assertEqual(r.band, "PATIENT")
        self.assertEqual(self.flags(r), {"TARGET_SPECIFICITY_NO_SWAP"})

    def test_missing_data_leaves_band_unchanged(self):
        for ts in ("unstated", {}, {"swap": "not_tested", "twins": "not_tested"}):
            r = self.scored("grok_dog", ts)
            self.assertEqual(r.band, "PATIENT", ts)
            expected = set() if ts == "unstated" else {"TARGET_SPECIFICITY_MISSING"}
            self.assertEqual(self.flags(r), expected, ts)
        base = pif36.score_row(self.row("grok_dog"))
        self.assertFalse(self.flags(base))
        self.assertFalse(any("P90" in n for n in base.notes))

    def test_rejects_invalid_input(self):
        bad = ("", "pass", 3, True, [], ["partner_cost"],
               {"partner_cost": 10.0}, {"stranger_residue": 0.2},
               {"partner_cost": "10", "stranger_cost": 1},
               {"partner_cost": True, "stranger_cost": 1},
               {"partner_cost": float("nan"), "stranger_cost": 1},
               {"partner_cost": float("inf"), "stranger_cost": 1},
               {"partner_cost": -1.0, "stranger_cost": 1},
               {"swap": "yes"}, {"swap": True}, {"twins": None},
               {"twin_fraction": 1.5}, {"twin_fraction": -0.1}, {"twin_fraction": "0.5"},
               {"unknown": 1})
        for ts in bad:
            with self.assertRaises(ValueError, msg=repr(ts)):
                self.scored("grok_dog", ts)

    def test_all_31_species_rows_score_exactly_as_35(self):
        self.assertEqual(len(ROWS), 31)
        for row in ROWS:
            self.assertNotIn("target_specificity", row)
            r36 = pif36.score_row(row)
            r35 = pif35.score_row(row)
            self.assertEqual((r36.band, r36.pct_v20, r36.pct_35, r36.c_adj),
                             (r35.band, r35.pct_v20, r35.pct_35, r35.c_adj), row["id"])
            flags35 = [f for f in r36.flags if f not in r36.flags_36]
            self.assertEqual(flags35, r35.flags, row["id"])
            self.assertFalse(FLAGS & set(r36.flags), row["id"])

    def test_gate_never_raises_a_band(self):
        order = {"EMPTY": 0, "COIN": 1, "PATIENT": 2}
        for row in ROWS:
            base = pif36.score_row(row).band
            for ts in ({"partner_cost": 30.0, "stranger_cost": 30.0},
                       {"partner_cost": 30.0, "stranger_cost": 10.0, "swap": "pass", "twins": "pass"}):
                r = pif36.score_row(dict(row, target_specificity=ts))
                self.assertLessEqual(order[r.band], order[base], row["id"])


if __name__ == "__main__":
    unittest.main()
