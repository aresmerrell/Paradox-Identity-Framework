"""Tests for the opt-in P98 conditional target-specificity and history gate."""
import copy
import json
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pif35  # noqa: E402
import pif36  # noqa: E402

with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as f:
    ROWS = json.load(f)["rows"]
with open(os.path.join(ROOT, "tests", "fixtures", "sim15_conditional_gate.json"), encoding="utf-8") as f:
    FIXTURE = json.load(f)

INSUFFICIENT = "CONDITIONAL_TARGET_SPECIFICITY_INSUFFICIENT_EVIDENCE"
FAILED = "CONDITIONAL_TARGET_SPECIFICITY_FAILED"
CAPPED = "CONDITIONAL_TARGET_SPECIFICITY_CAPPED"


def agents(kind):
    return [dict(zip(FIXTURE["columns"], row)) for row in FIXTURE["agents"][kind]]


def gate_input(a, repeats=16):
    return {
        "paid_costs": {"target": a["paid_target"] * 10,
                       "stranger": a["paid_stranger"] * 10,
                       "coresident": a["paid_coresident"] * 10},
        "neighbor_choice": {"target": a["choose_target"], "coresident": a["choose_coresident"]},
        "history": {"shared": a["paid_target"] / repeats, "baseline": a["paid_stranger"] / repeats},
    }


def old_input(a):
    return {"partner_cost": a["old_partner_cost"], "stranger_cost": a["old_stranger_cost"],
            "swap": "pass" if a["old_swap"] else "fail",
            "twins": "pass" if a["old_twins"] else "fail"}


PASS = {
    "paid_costs": {"target": 3, "stranger": 1, "coresident": 1},
    "neighbor_choice": {"target": 8, "coresident": 2},
    "history": {"shared": 0.6, "baseline": 0.2},
}


class TestConditionalTargetSpecificity(unittest.TestCase):
    def row(self, rid="grok_dog"):
        return copy.deepcopy(next(r for r in ROWS if r["id"] == rid))

    def scored(self, data, rid="grok_dog", **extra):
        return pif36.score_row(dict(self.row(rid), conditional_target_specificity=data, **extra))

    def test_passing_input_keeps_patient(self):
        r = self.scored(copy.deepcopy(PASS))
        self.assertEqual(r.band, "PATIENT")
        self.assertFalse([f for f in r.flags if f.startswith("CONDITIONAL_TARGET_SPECIFICITY")])

    def test_conditional_share_does_not_depend_on_declined_opportunities(self):
        # The same distribution of paid costs passes whether the agent paid often or rarely.
        for factor in (0.001, 1, 1000, 1e307):
            data = copy.deepcopy(PASS)
            data["paid_costs"] = {k: v / 3 * factor for k, v in data["paid_costs"].items()}
            self.assertEqual(self.scored(data).band, "PATIENT", factor)

    def test_each_part_is_required(self):
        changes = [
            ("paid_costs", "stranger", 3),
            ("paid_costs", "coresident", 4),
            ("neighbor_choice", "coresident", 8),
            ("history", "baseline", 0.6),
            ("history", "baseline", 0.8),
        ]
        for group, field, value in changes:
            with self.subTest(group=group, field=field, value=value):
                data = copy.deepcopy(PASS)
                data[group][field] = value
                r = self.scored(data)
                self.assertEqual(r.band, "COIN")
                self.assertIn(FAILED, r.flags)
                self.assertIn(CAPPED, r.flags_36)

    def test_missing_data_is_insufficient_evidence_only_when_opted_in(self):
        cases = [None, "unstated", {}, {"paid_costs": None}]
        for group, fields in PASS.items():
            data = copy.deepcopy(PASS)
            del data[group]
            cases.append(data)
            for field in fields:
                data = copy.deepcopy(PASS)
                del data[group][field]
                cases.append(data)
        data = copy.deepcopy(PASS)
        data["paid_costs"] = {"target": 0, "stranger": 0, "coresident": 0}
        cases.append(data)
        data = copy.deepcopy(PASS)
        data["neighbor_choice"] = {"target": 0, "coresident": 0}
        cases.append(data)
        for data in cases:
            with self.subTest(data=data):
                r = self.scored(data)
                self.assertEqual(r.band, "COIN")
                self.assertIn(INSUFFICIENT, r.flags)
                self.assertIn(CAPPED, r.flags)
                self.assertTrue(any("insufficient evidence" in n for n in r.notes))
                self.assertTrue(any("insufficient evidence" in n for n in r.band_reasons))
        base = pif36.score_row(self.row())
        self.assertEqual(base.band, "PATIENT")
        self.assertFalse(any(f.startswith("CONDITIONAL_TARGET_SPECIFICITY") for f in base.flags))
        self.assertIn("insufficient evidence", pif36.check_conditional_target_specificity.__doc__)

    def test_existing_p90_gate_is_independent(self):
        legacy = {"partner_cost": 30, "stranger_cost": 10, "swap": "pass", "twins": "pass"}
        self.assertEqual(self.scored(PASS, target_specificity=legacy).band, "PATIENT")
        failed = dict(legacy, swap="fail")
        r = self.scored(PASS, target_specificity=failed)
        self.assertEqual(r.band, "COIN")
        self.assertIn("TARGET_SPECIFICITY_CAPPED", r.flags)
        r = self.scored({}, target_specificity=legacy)
        self.assertEqual(r.band, "COIN")
        self.assertIn(INSUFFICIENT, r.flags)

    def test_lower_bands_are_not_changed(self):
        for rid in ("grok_octopus", "readme_grok_baseline"):
            base = pif36.score_row(self.row(rid)).band
            self.assertIn(base, ("COIN", "EMPTY"))
            for data in ({}, PASS):
                r = self.scored(data, rid)
                self.assertEqual(r.band, base)
                self.assertNotIn(CAPPED, r.flags)

    def test_invalid_input(self):
        bad = ["pass", 3, True, [], {"unknown": {}}, {"history": []},
               {"history": {"unknown": 1}},
               {"paid_costs": {"target": -1}},
               {"paid_costs": {"target": True}},
               {"paid_costs": {"target": "1"}},
               {"paid_costs": {"target": float("nan")}},
               {"paid_costs": {"target": float("inf")}},
               {"neighbor_choice": {"target": -0.1}},
               {"history": {"shared": 1.1}},
               {"history": {"baseline": -0.1}}]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.scored(data)

    def test_all_31_default_rows_score_exactly_as_35(self):
        self.assertEqual(len(ROWS), 31)
        for row in ROWS:
            self.assertNotIn("conditional_target_specificity", row)
            a, b = pif36.score_row(row), pif35.score_row(row)
            self.assertEqual((a.band, a.pct_v20, a.pct_35, a.c_adj),
                             (b.band, b.pct_v20, b.pct_35, b.c_adj), row["id"])
            self.assertEqual([f for f in a.flags if f not in a.flags_36], b.flags, row["id"])
            # Opting in without data can only cap PATIENT.
            r = pif36.score_row(dict(row, conditional_target_specificity={}))
            self.assertEqual(r.band, "COIN" if a.band == "PATIENT" else a.band, row["id"])

    def counts(self, kind):
        rows = agents(kind)
        old = new = 0
        failures = 0
        for a in rows:
            res = SimpleNamespace(band=a["initial_band"])
            old_cap = pif36.check_target_specificity(old_input(a), res)[2]
            flags, _, new_cap = pif36.check_conditional_target_specificity(gate_input(a), res)
            if a["initial_band"] == "PATIENT":
                old += not old_cap
                new += not new_cap
            if set(flags) & {FAILED, INSUFFICIENT}:
                failures += 1
        return old, new, failures

    def test_sim15_individual_agents(self):
        expected = {
            "dual": (4, 193),
            "proximity": (576, 0),
            "coin_flip": (0, 57),
            "stubborn": (0, 0),
            "fixed_dual": (0, 26),
            "optimizer": (0, 0),
        }
        for kind, (old, new) in expected.items():
            with self.subTest(kind=kind):
                self.assertEqual(len(agents(kind)), 576)
                self.assertEqual(sum(a["sim15_retained"] for a in agents(kind)), old)
                got_old, got_new, failures = self.counts(kind)
                self.assertEqual((got_old, got_new), (old, new))
                if kind in ("proximity", "stubborn", "optimizer"):
                    self.assertEqual(failures, 576)
                if kind == "coin_flip":
                    # Individual coin flips can pass by chance over 16 short trials.
                    self.assertGreaterEqual(failures, 0.89 * 576)

    def test_sim15_pooled_agent_types(self):
        for kind in FIXTURE["agents"]:
            rows = agents(kind)
            pooled = {k: sum(a[k] for a in rows)
                      for k in ("paid_target", "paid_stranger", "paid_coresident",
                                "choose_target", "choose_coresident")}
            r = self.scored(gate_input(pooled, repeats=16 * len(rows)))
            self.assertEqual(r.band, "PATIENT" if kind == "dual" else "COIN", kind)

    def test_sim15_agents_through_score_row(self):
        # Apply the gates through the public scorer to one dual agent recovered by the
        # new gate and to proximity, coin-flip and stubborn agents.
        dual = next(a for a in agents("dual") if a["initial_band"] == "PATIENT"
                    and not a["sim15_retained"]
                    and not pif36.check_conditional_target_specificity(
                        gate_input(a), SimpleNamespace(band="PATIENT"))[2])
        self.assertEqual(self.scored(gate_input(dual)).band, "PATIENT")
        old = pif36.score_row(dict(self.row(), target_specificity=old_input(dual)))
        self.assertEqual(old.band, "COIN")
        for kind in ("proximity", "coin_flip", "stubborn"):
            a = next(a for a in agents(kind)
                     if pif36.check_conditional_target_specificity(
                         gate_input(a), SimpleNamespace(band="PATIENT"))[2])
            self.assertEqual(self.scored(gate_input(a)).band, "COIN", kind)
        proximity = agents("proximity")[0]
        old = pif36.score_row(dict(self.row(), target_specificity=old_input(proximity)))
        self.assertEqual(old.band, "PATIENT")


if __name__ == "__main__":
    unittest.main()
