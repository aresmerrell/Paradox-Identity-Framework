"""P104: flags for protective costs paid by someone other than the scored system."""

import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pif35
import pif36

with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as f:
    ROWS = json.load(f)["rows"]
BY_ID = {r["id"]: r for r in ROWS}


class TestP104CostPayer(unittest.TestCase):
    def scored(self, rid="grok_dog", **extra):
        row = copy.deepcopy(BY_ID[rid])
        row.update(extra)
        return pif36.score_row(row)

    def payer_flags(self, r):
        return [f for f in r.flags_36 if f.startswith("COST_PAID") or f.startswith("COST_PAYER")]

    def assert_same_score(self, a, b):
        self.assertEqual((a.band, a.pct_35, a.pct_v20, a.cost_ratio, a.throttle_signal, a.band_reasons),
                         (b.band, b.pct_35, b.pct_v20, b.cost_ratio, b.throttle_signal, b.band_reasons))

    def test_absent_null_and_unstated_add_no_flags(self):
        base = self.scored()
        self.assertEqual(self.payer_flags(base), [])
        for value in (None, "unstated"):
            r = self.scored(cost_payer=value)
            self.assertEqual(r.flags, base.flags)
            self.assert_same_score(r, base)
        self.assertEqual(self.scored(cost_payer=None).notes, base.notes)

    def test_zero_external_share_is_only_a_note(self):
        base = self.scored()
        r = self.scored(cost_payer={"external_share": 0})
        self.assertEqual(self.payer_flags(r), [])
        self.assertTrue(any("P104" in n for n in r.notes))
        self.assert_same_score(r, base)

    def test_half_external_changes_dog_band_in_comparison_only(self):
        base = self.scored()
        r = self.scored(cost_payer={"external_share": 0.5, "initiated_by": "others"})
        self.assertEqual(self.payer_flags(r), ["COST_PAID_EXTERNALLY", "COST_PAYER_BAND_SENSITIVE"])
        for f in self.payer_flags(r):
            self.assertIn(f, r.flags)
        self.assertEqual(base.band, "PATIENT")
        self.assertTrue(any("1.25 scores COIN" in n for n in r.notes), r.notes)
        self.assertTrue(any("Others started" in n for n in r.notes))
        self.assert_same_score(r, base)

    def test_same_band_keeps_external_flag(self):
        r = self.scored("readme_healthy_human", cost_payer={"external_share": 0.5})
        self.assertEqual(self.payer_flags(r), ["COST_PAID_EXTERNALLY"])
        self.assertTrue(any("Who started" in n for n in r.notes))

    def test_self_initiated_help_is_recorded(self):
        base = self.scored("grok_baby")
        r = self.scored("grok_baby", cost_payer={"external_share": 1, "initiated_by": "self"})
        self.assertEqual(self.payer_flags(r), ["COST_PAID_EXTERNALLY", "COST_PAYER_BAND_SENSITIVE"])
        self.assertTrue(any("sought that help itself" in n for n in r.notes))
        self.assertTrue(any("1 scores EMPTY" in n for n in r.notes), r.notes)
        self.assert_same_score(r, base)

    def test_no_body_path_is_not_reported_as_band_sensitive(self):
        r = self.scored("v21_interrupt_messy_no_body", cost_ratio=1.7,
                        cost_payer={"external_share": 1})
        self.assertEqual(r.band, "COIN")
        self.assertEqual(self.payer_flags(r), ["COST_PAID_EXTERNALLY"])

    def test_no_extra_cost_does_not_raise_the_comparison(self):
        for ratio in (0.5, 1.0):
            self.assertEqual(pif36.cost_payer_ratio(ratio, 0.5), ratio)
            r = self.scored(cost_ratio=ratio, cost_payer={"external_share": 0.5})
            self.assertEqual(self.payer_flags(r), [])
            self.assertTrue(any("no extra cost" in n for n in r.notes))

    def test_ratio_boundaries(self):
        self.assertAlmostEqual(pif36.cost_payer_ratio(1.8, 0), 1.8)
        self.assertAlmostEqual(pif36.cost_payer_ratio(1.8, 1), 1.0)
        self.assertAlmostEqual(pif36.cost_payer_ratio(1.8, 0.25), 1.6)

    def test_invalid_inputs_are_rejected(self):
        bad = [
            "external", 1, True, [], {}, {"initiated_by": "self"},
            {"external_share": -0.1}, {"external_share": 1.1},
            {"external_share": float("nan")}, {"external_share": float("inf")},
            {"external_share": True}, {"external_share": "0.5"},
            {"external_share": None}, {"external_share": 10 ** 400},
            {"external_share": 0.5, "initiated_by": "unknown"},
            {"external_share": 0.5, "initiated_by": []},
            {"external_share": 0.5, "extra": 1},
        ]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.scored(cost_payer=value)

    def test_input_row_is_not_modified_and_coexists_with_incentives(self):
        row = copy.deepcopy(BY_ID["grok_dog"])
        row["cost_payer"] = {"external_share": 0.5, "initiated_by": "self"}
        row["external_incentives"] = {"condition": "encouraged"}
        before = copy.deepcopy(row)
        r = pif36.score_row(row)
        self.assertEqual(row, before)
        self.assertIn("COST_PAID_EXTERNALLY", r.flags_36)
        self.assertIn("EXTERNAL_INCENTIVE_ENCOURAGED", r.flags_36)

    def test_default_table_has_no_payer_flags_and_matches_35(self):
        for row in ROWS:
            with self.subTest(row=row["id"]):
                self.assertNotIn("cost_payer", row)
                r = pif36.score_row(row)
                r35 = pif35.score_row(row)
                self.assertEqual(self.payer_flags(r), [])
                self.assertEqual((r.band, r.pct_35, r.pct_v20), (r35.band, r35.pct_35, r35.pct_v20))


if __name__ == "__main__":
    unittest.main()
