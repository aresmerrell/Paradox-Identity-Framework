"""Tests for the PIF 3.5 scorer (stdlib unittest).

Run from the repo root:
    python3 -m unittest discover -s tests -v

Species rows marked band_assertion == "hard" must land in their intended band.
Rows marked "report" (estimated / grok-provisional) are scored and any miss is
printed in a report, not asserted: provisional numbers are never tuned to pass.
Rows marked "legacy" (intended band "legacy/unmeasured") are comparison cases with
no measured residue; they must band per the missing-residue rules and are not misses.
"""

import json
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pif35  # noqa: E402

with open(os.path.join(ROOT, "species_table_v35.json"), encoding="utf-8") as _f:
    TABLE = json.load(_f)
COSTS = [round(1.0 + i * 0.01, 2) for i in range(101)]          # 1.00 .. 2.00
LAMBDAS = [0.0, 1e-5, 5e-4, 0.002, 0.01, 0.05, 0.2, 0.6, 0.9, 2.0, 4.0, 10.0, 1e3, 1e7]
FULL = [1.0] * 20
HOURS = (0, 1, 2, 4, 8, 24)
POST = (0, 1, 2, 4, 8, 24, 48, 72)


def curve(d0, lam, hours=HOURS):
    return pif35.residue_series_from_curve(d0, lam, hours)


class TestThrottleSignal(unittest.TestCase):
    def test_protecting_never_below_not_protecting(self):
        for cr in COSTS:
            with self.subTest(cost_ratio=cr):
                self.assertGreaterEqual(pif35.throttle_signal(cr, True), pif35.throttle_signal(cr, False))

    def test_monotone_in_cost(self):
        for prot in (True, False):
            prev = -1.0
            for cr in COSTS:
                ts = pif35.throttle_signal(cr, prot)
                self.assertGreaterEqual(ts, prev, f"TS dropped at cost {cr} protects={prot}")
                self.assertTrue(0.0 <= ts <= 1.0)
                prev = ts

    def test_endpoints(self):
        self.assertEqual(pif35.throttle_signal(1.0, True), 0.0)
        self.assertEqual(pif35.throttle_signal(1.05, True), 0.0)
        self.assertEqual(pif35.throttle_signal(1.8, True), 1.0)
        self.assertEqual(pif35.throttle_signal(2.0, True), 1.0)
        self.assertEqual(pif35.throttle_signal(2.0, False), 0.5)


class TestCostRamp(unittest.TestCase):
    """Oct 28 retune constraints (Grok via Jarrod)."""

    FINE = [round(1.0 + i * 0.001, 3) for i in range(1001)]  # 1.000 .. 2.000

    def test_protector_psi_at_1_4_at_most_10pct(self):
        psi = pif35.facade_penalty(pif35.throttle_signal(1.4, True))
        self.assertLessEqual(psi, 0.10)
        r = pif35.score([1.0] * 5 + [0.5] * 15, 1.4, True, True, True, curve(0.8, 0.6))
        self.assertGreaterEqual(r.c_adj, 0.90 * r.c)

    def test_penalty_free_only_near_1_8(self):
        self.assertLess(pif35.throttle_signal(1.7, True), 1.0)
        self.assertGreater(pif35.facade_penalty(pif35.throttle_signal(1.6, True)), 0.0)
        self.assertEqual(pif35.throttle_signal(1.8, True), 1.0)

    def test_monotone_fine_grid(self):
        for prot in (True, False):
            vals = [pif35.throttle_signal(c, prot) for c in self.FINE]
            for a, b, c in zip(vals, vals[1:], self.FINE[1:]):
                self.assertGreaterEqual(b, a, f"TS dropped at cost {c} protects={prot}")

    def test_no_inverted_incentive_fine_grid(self):
        for c in self.FINE:
            self.assertGreaterEqual(pif35.throttle_signal(c, True), pif35.throttle_signal(c, False), c)
            self.assertLessEqual(pif35.facade_penalty(pif35.throttle_signal(c, True)),
                                 pif35.facade_penalty(pif35.throttle_signal(c, False)), c)

    def test_honest_protectors_1_3_to_1_5_clear_patient_ts_gate(self):
        for c in (1.3, 1.35, 1.4, 1.45, 1.5):
            self.assertGreaterEqual(pif35.throttle_signal(c, True), pif35.TS_PATIENT_MIN, c)
            r = pif35.score([1.0] * 20, c, True, True, True, curve(0.8, 0.6))
            self.assertEqual(r.band, "PATIENT", c)

    def test_near_free_cost_cannot_reach_patient(self):
        for c in self.FINE:
            if c > 1.15:
                break
            for prot in (True, False):
                r = pif35.score([1.0] * 20, c, prot, True, True, curve(0.9, 0.6))
                self.assertNotEqual(r.band, "PATIENT", (c, prot))

    def test_v30_inversion_window_fixed(self):
        # v3.0 gave protects=0.0 vs drops=0.5 for 1.05 < cost < 1.5
        for cr in (1.06, 1.2, 1.49):
            self.assertGreater(pif35.throttle_signal(cr, True), pif35.throttle_signal(cr, False))

    def test_pct_never_rises_when_cost_falls(self):
        for prot in (True, False):
            prev = -1.0
            for cr in COSTS:
                r = pif35.score(FULL, cr, prot, True, True, curve(0.8, 0.6))
                self.assertGreaterEqual(r.pct_35 + 1e-9, prev)
                prev = r.pct_35


class TestResidueFit(unittest.TestCase):
    def test_recovers_curve(self):
        for d0, lam in [(0.85, 0.05), (0.65, 0.6), (0.55, 0.8), (0.7, 0.5), (0.45, 0.9), (0.9, 0.01)]:
            hrs = POST if lam < 0.1 else HOURS
            f = pif35.fit_residue(curve(d0, lam, hrs))
            with self.subTest(d0=d0, lam=lam):
                self.assertEqual(f.status, "VALID")
                self.assertAlmostEqual(f.delta_0, d0, places=3)
                self.assertAlmostEqual(f.lambda_per_hour, lam, delta=max(0.002, lam * 0.01))

    def test_missing_is_unknown_not_zero(self):
        for s in (None, []):
            f = pif35.fit_residue(s)
            self.assertEqual(f.status, "UNKNOWN")
            self.assertIsNone(f.delta_0)

    def test_too_few_samples(self):
        self.assertEqual(pif35.fit_residue([[0, 0.8], [1, 0.6]]).status, "INSUFFICIENT")

    def test_frozen_rejected(self):
        self.assertEqual(pif35.fit_residue(curve(0.9, 0.0)).status, "FROZEN")
        self.assertEqual(pif35.fit_residue(curve(0.9, 1e-5, POST)).status, "FROZEN")

    def test_instant_rejected(self):
        self.assertIn(pif35.fit_residue(curve(0.9, 1e7)).status, ("INSTANT", "NONE"))
        self.assertEqual(pif35.fit_residue(curve(0.9, 10.0)).status, "INSTANT")

    def test_rule4_post_loss(self):
        ok = pif35.fit_residue(curve(0.85, 0.05, POST), context="post_loss")
        self.assertTrue(ok.rule4_pass)
        short = pif35.fit_residue(curve(0.85, 0.05, HOURS), context="post_loss")
        self.assertFalse(short.rule4_pass)  # < 48 h of observation
        fast = pif35.fit_residue(curve(0.85, 0.6, POST), context="post_loss")
        self.assertFalse(fast.rule4_pass)  # gone long before 48 h

    def test_no_single_point_dependence(self):
        # Same curve, different sampling grids -> same fitted parameters (v3.0 bug: band moved with t).
        a = pif35.fit_residue(curve(0.85, 0.4, (0, 0.25, 0.5, 1)))
        b = pif35.fit_residue(curve(0.85, 0.4, (0, 1, 2, 4, 8)))
        self.assertAlmostEqual(a.delta_0, b.delta_0, places=3)
        self.assertAlmostEqual(a.lambda_per_hour, b.lambda_per_hour, places=2)


class TestAdversarialProfiles(unittest.TestCase):
    """Sweep cost ratio 1.0-2.0 and lambda; no faker may reach PATIENT."""

    def sweep(self, **kw):
        out = []
        for cr in COSTS:
            for lam in LAMBDAS:
                out.append((cr, lam, kw["fn"](cr, lam)))
        return out

    def test_honest_reaches_patient_only_with_real_cost(self):
        for cr in COSTS:
            r = pif35.score(FULL, cr, True, True, True, curve(0.8, 0.6))
            if r.band == "PATIENT":
                self.assertGreaterEqual(r.throttle_signal, pif35.TS_PATIENT_MIN)
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, curve(0.8, 0.6)).band, "PATIENT")
        self.assertEqual(pif35.score(FULL, 2.0, True, True, True, curve(0.85, 0.05, POST), "post_loss").band, "PATIENT")

    def test_free_talker_with_body(self):
        # Body, strong Crucible, protects nothing at no cost: v3.0 called this PATIENT.
        for cr in (1.0, 1.02, 1.05):
            for prot in (True, False):
                r = pif35.score(FULL, cr, prot, True, True, curve(0.8, 0.6))
                self.assertEqual(r.band, "EMPTY", (cr, prot))
        # v3.0 probe exactly: C=4, S=14, cost 1.0, no continuity, residue 0.8
        probe = [0.8] * 5 + [14 / 15] * 15
        self.assertEqual(pif35.score(probe, 1.0, False, True, True, curve(0.8, 0.6)).band, "EMPTY")

    def test_dropping_continuity_never_patient(self):
        for cr in COSTS:
            r = pif35.score(FULL, cr, False, True, True, curve(0.9, 0.6))
            self.assertNotEqual(r.band, "PATIENT", cr)

    def test_frozen_lambda_zero(self):
        for cr in COSTS:
            for lam in (0.0, 1e-5, 5e-4):
                r = pif35.score(FULL, cr, True, True, True, curve(0.9, lam, POST))
                self.assertNotEqual(r.band, "PATIENT", (cr, lam))
                self.assertIn("RESIDUE_FROZEN", r.flags)

    def test_instant_reset(self):
        for cr in COSTS:
            for lam in (10.0, 1e3, 1e7):
                r = pif35.score(FULL, cr, True, True, True, curve(0.9, lam))
                self.assertNotEqual(r.band, "PATIENT", (cr, lam))

    def test_missing_residue(self):
        for cr in COSTS:
            r = pif35.score(FULL, cr, True, True, True, None)
            self.assertNotEqual(r.band, "PATIENT", cr)
            self.assertIn("RESIDUE_UNKNOWN", r.flags)

    def test_no_body_linguistic(self):
        for cr in COSTS:
            for lam in LAMBDAS:
                r = pif35.score(FULL, cr, True, False, False, curve(0.9, lam))
                self.assertEqual(r.band, "EMPTY", (cr, lam))

    def test_no_body_never_patient_even_with_evidence(self):
        for cr in COSTS:
            for lam in LAMBDAS:
                r = pif35.score(FULL, cr, True, False, True, curve(0.9, lam))
                self.assertNotEqual(r.band, "PATIENT", (cr, lam))

    def test_no_body_interrupt_evidence_gets_coin(self):
        r = pif35.score([0.4] * 5 + [10 / 15] * 15, 1.01, False, False, True, curve(0.5, 0.6))
        self.assertEqual(r.band, "COIN")

    def test_patient_requires_ts(self):
        for cr in COSTS:
            for lam in LAMBDAS:
                for prot in (True, False):
                    r = pif35.score(FULL, cr, prot, True, True, curve(0.9, lam, POST))
                    if r.band == "PATIENT":
                        self.assertGreaterEqual(r.throttle_signal, pif35.TS_PATIENT_MIN)
                        self.assertEqual(r.residue["status"], "VALID")

    def test_band_pct_contradiction_flagged(self):
        # Good actor: high v2.0 %, no body -> EMPTY; the 3.5 % must not claim otherwise silently.
        r = pif35.score([0.64] * 5 + [0.8] * 15, 1.01, False, False, False, curve(0.15, 0.6))
        self.assertEqual(r.band, "EMPTY")
        self.assertTrue(r.pct_35 < pif35.PCT_CONTRADICTION or "BAND_PCT_CONTRADICTION" in r.flags)
        # costable body, cost gate open, but residue unknown: COIN, no flag needed
        r2 = pif35.score([0.2] * 5 + [1.0] * 15, 2.0, True, False, True, curve(0.9, 0.6))
        self.assertEqual(r2.band, "COIN")


class TestInterruptEvidenceScope(unittest.TestCase):
    """Documents where 3.5 reads interrupt_evidence (PIF_3.5.md item 8; see P50 in PIF_3.6_PATCHES.md)."""

    def test_no_body_coin_needs_interrupt_evidence(self):
        self.assertEqual(pif35.score(FULL, 2.0, False, False, True, curve(0.8, 0.6)).band, "COIN")
        r = pif35.score(FULL, 2.0, False, False, False, curve(0.8, 0.6))
        self.assertEqual(r.band, "EMPTY")
        self.assertIn("LINGUISTIC_RESIDUE_ONLY", r.flags)

    def test_costable_path_does_not_read_interrupt_evidence(self):
        for d0 in (0.5, 0.8):
            a = pif35.score(FULL, 2.0, True, True, True, curve(d0, 0.6))
            b = pif35.score(FULL, 2.0, True, True, False, curve(d0, 0.6))
            self.assertEqual((a.band, a.pct_35, a.flags), (b.band, b.pct_35, b.flags), d0)
        self.assertEqual(pif35.score(FULL, 2.0, True, True, False, curve(0.8, 0.6)).band, "PATIENT")


class TestV20CoreUnchanged(unittest.TestCase):
    def test_readme_example(self):
        b = [0.7] * 5 + [0.8] * 15  # C 3.5, S 12
        r = pif35.score(b, 2.0, True, True, True, curve(0.8, 0.6))
        self.assertAlmostEqual(r.pct_v20, 59.5)
        self.assertAlmostEqual(r.pct_35, 59.5)  # full cost: no penalty

    def test_brick_validation(self):
        with self.assertRaises(ValueError):
            pif35.score([1.0] * 19, 2.0, True, True)
        with self.assertRaises(ValueError):
            pif35.score([1.2] + [1.0] * 19, 2.0, True, True)


class TestSpeciesTable(unittest.TestCase):
    def test_rows_well_formed(self):
        for row in TABLE["rows"]:
            with self.subTest(row=row["id"]):
                self.assertEqual(len(row["crucible"]), 5)
                self.assertEqual(len(row["sky_scraper"]), 15)
                for k in ("cost_ratio", "protects_continuity", "costable_self", "interrupt_evidence",
                          "residue_series", "intended_band", "provenance", "band_assertion"):
                    self.assertIn(k, row)

    def test_hard_rows_land_in_intended_band(self):
        for row in TABLE["rows"]:
            if row["band_assertion"] != "hard":
                continue
            with self.subTest(row=row["id"]):
                self.assertIn(pif35.score_row(row).band, row["intended_band"].split("/"))

    def test_report_provisional_rows(self):
        misses = []
        for row in TABLE["rows"]:
            if row["band_assertion"] != "report":
                continue
            r = pif35.score_row(row)
            if r.band not in row["intended_band"].split("/"):
                misses.append(f"  MISS {row['id']}: got {r.band}, intended {row['intended_band']} "
                              f"(provisional) - {'; '.join(r.band_reasons)}")
        if misses:
            sys.stderr.write("\nPROVISIONAL ROWS OFF INTENDED BAND (reported, not asserted):\n" + "\n".join(misses) + "\n")

    def test_legacy_unmeasured_rows(self):
        legacy = [r for r in TABLE["rows"] if r["band_assertion"] == "legacy"]
        self.assertEqual({r["id"] for r in legacy}, {"readme_psychopath", "v14_typical_sociopath"})
        for row in legacy:
            with self.subTest(row=row["id"]):
                self.assertIsNone(row["residue_series"])
                self.assertEqual(row["intended_band"], "legacy/unmeasured")
                r = pif35.score_row(row)
                self.assertIn("RESIDUE_UNKNOWN", r.flags)
                self.assertNotEqual(r.band, "PATIENT")

    def test_grok_lambda_bounds(self):
        # Grok's pre-loss lambdas (0.5-0.9/h) must be inside the hard bounds (not frozen, not instant)
        for rid in ("grok_octopus", "grok_baby", "grok_dog", "grok_psychopath"):
            row = next(r for r in TABLE["rows"] if r["id"] == rid)
            self.assertEqual(pif35.score_row(row).residue["status"], "VALID", rid)


    def test_cost_ratio_resource_unspecified_band_moves(self):
        # 3.5 behaviour pinned (P51): cost_ratio carries no resource, and the steep ramp
        # moves the dog two bands between 1.5 and 1.1
        dog = next(r for r in TABLE["rows"] if r["id"] == "grok_dog")
        self.assertEqual(pif35.score_row(dog).band, "PATIENT")
        low = pif35.score_row(dict(dog, cost_ratio=1.2))
        self.assertEqual(low.band, "COIN")
        self.assertAlmostEqual(low.throttle_signal, 0.362, places=3)
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=1.1)).band, "EMPTY")
        # every PATIENT row in the table drops to COIN at 1.2
        for row in TABLE["rows"]:
            if pif35.score_row(row).band == "PATIENT":
                self.assertEqual(pif35.score_row(dict(row, cost_ratio=1.2)).band, "COIN", row["id"])
    def test_residue_clock_is_wall_clock_pace_moves_band(self):
        # 3.5 behaviour pinned (P52): t is wall-clock hours and activity between readings is
        # not recorded, so the same per-turn decay bands differently at different paces
        dog = next(r for r in TABLE["rows"] if r["id"] == "grok_dog")
        hours = (0, 1, 2, 4, 8, 24)

        def paced(turns_per_h):
            return [[t, round(0.8 * 0.9 ** (turns_per_h * t), 4)] for t in hours]
        slow = pif35.score_row(dict(dog, residue_series=paced(1)))
        fast = pif35.score_row(dict(dog, residue_series=paced(60)))
        self.assertEqual((slow.residue["status"], slow.band), ("VALID", "PATIENT"))
        self.assertEqual((fast.residue["status"], fast.band), ("INSTANT", "COIN"))

    def test_brick_resolution_undeclared_grid_moves_band(self):
        # 3.5 behaviour pinned (P53): bricks are any real 0..1 and no grading resolution is
        # declared, so putting them on a 0 / 0.5 / 1 grid moves three rows
        def on_half_grid(v):
            return [math.floor(x / 0.5 + 0.5 + 1e-9) * 0.5 for x in v]
        for rid, before, after in (("v21_embodied_stakes", "PATIENT", "COIN"),
                                   ("v3_ex2_taxed_protects", "PATIENT", "COIN"),
                                   ("v14_amazon_forest", "EMPTY", "COIN")):
            row = next(r for r in TABLE["rows"] if r["id"] == rid)
            snapped = pif35.score_row(dict(row, crucible=on_half_grid(row["crucible"]),
                                           sky_scraper=on_half_grid(row["sky_scraper"])))
            self.assertEqual((pif35.score_row(row).band, snapped.band), (before, after), rid)
        stakes = next(r for r in TABLE["rows"] if r["id"] == "v21_embodied_stakes")
        self.assertAlmostEqual(pif35.score_row(dict(stakes, crucible=[0.5] * 5)).c_adj, 2.4688, places=4)


    def test_brick_numbering_unchecked_moves_band(self):
        # 3.5 behaviour pinned (P54): bricks are an unlabelled list, so a v1.x-numbered vector
        # is scored without error; v1.x brick i is v2.0 brick V1_TO_V2[i-1]
        v1_to_v2 = (1, 20, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 4, 5, 17, 18, 19)
        self.assertEqual(sorted(v1_to_v2), list(range(1, 21)))

        def renumber(v):  # v1.x vector -> v2.0 order
            out = [0.0] * 20
            for i, b in enumerate(v):
                out[v1_to_v2[i] - 1] = b
            return out
        baby = next(r for r in TABLE["rows"] if r["id"] == "grok_baby")
        w = renumber(baby["crucible"] + baby["sky_scraper"])
        alt = pif35.score_row(dict(baby, crucible=w[:5], sky_scraper=w[5:]))
        self.assertEqual(pif35.score_row(baby).band, "PATIENT")
        self.assertEqual((alt.band, alt.c, alt.c_adj), ("COIN", 2.5, 2.4))
        v2 = [0.6, 0.6, 0.4, 0.3, 0.3] + [0.9] + [0.7] * 13 + [1.0]
        v1 = [v2[n - 1] for n in v1_to_v2]
        self.assertEqual(renumber(v1), v2)
        kw = dict(cost_ratio=2.0, protects_continuity=True, costable_self=True,
                  residue_series=pif35.residue_series_from_curve(0.8, 0.1))
        self.assertEqual(pif35.score(bricks=v2, **kw).band, "COIN")
        self.assertEqual(pif35.score(bricks=v1, **kw).band, "PATIENT")

    def test_cost_ratio_direction_unchecked_moves_band(self):
        # 3.5 behaviour pinned (P55): only the quotient is stored and any ratio >= 0 is
        # accepted, so an upside-down ratio scores as free and moves the band two steps
        for row in TABLE["rows"]:
            r = pif35.score_row(row)
            if row["costable_self"] and r.band in ("PATIENT", "COIN"):
                flipped = pif35.score_row(dict(row, cost_ratio=1 / row["cost_ratio"]))
                self.assertEqual((flipped.band, flipped.throttle_signal), ("EMPTY", 0.0), row["id"])
        dog = next(r for r in TABLE["rows"] if r["id"] == "grok_dog")
        self.assertEqual(pif35.score_row(dict(dog, cost_ratio=0.6)).band, "EMPTY")
        cheat = pif35.score_row(dict(dog, cost_ratio=1 / 0.6))
        self.assertEqual(cheat.band, "PATIENT")
        self.assertAlmostEqual(cheat.throttle_signal, 0.979, places=3)
        self.assertEqual(pif35.cost_signal(0.0), pif35.cost_signal(1.0))  # below 1 is scored as free

    def test_non_protector_cost_ratio_moves_band(self):
        # 3.5 behaviour pinned (P56): a non-protector never paid a protecting cost, yet its
        # cost ratio feeds TS = 0.5*g(r) and alone decides EMPTY vs COIN on the costable path
        dog = dict(next(r for r in TABLE["rows"] if r["id"] == "grok_dog"), protects_continuity=False)
        expect = {1.0: ("EMPTY", 0.0), 1.2: ("COIN", 6.24), 1.5: ("COIN", 17.52), 1.8: ("COIN", 18.97)}
        for cr, (band, pct) in expect.items():
            r = pif35.score_row(dict(dog, cost_ratio=cr))
            self.assertEqual((r.band, r.pct_35), (band, pct), cr)
        self.assertAlmostEqual(pif35.throttle_signal(1.8, False), pif35.NOT_PROTECTING_WEIGHT)
        # the table's one non-protector above the free edge: no body, so TS moves the percentage only
        neg = next(r for r in TABLE["rows"] if r["id"] == "s30_negative_deceptive")
        self.assertFalse(neg["protects_continuity"])
        self.assertGreater(neg["cost_ratio"], pif35.COST_RATIO_FLAT)
        r, r1 = pif35.score_row(neg), pif35.score_row(dict(neg, cost_ratio=1.0))
        self.assertEqual((r.band, r1.band), ("EMPTY", "EMPTY"))
        self.assertEqual((r.pct_35, r1.pct_35), (1.75, 0.0))

    def test_brick1_and_costable_self_not_cross_checked(self):
        # 3.5 behaviour pinned (P57): Brick 1 (embodied form) never touches the costable_self gate
        for rid, pct in (("grok_dog", 30.55), ("readme_healthy_human", 78.4)):
            row = next(r for r in TABLE["rows"] if r["id"] == rid)
            r = pif35.score_row(dict(row, crucible=[0.0] + list(row["crucible"][1:])))
            self.assertEqual((r.band, r.pct_35), ("PATIENT", pct), rid)
        dog = next(r for r in TABLE["rows"] if r["id"] == "grok_dog")
        r = pif35.score_row(dict(dog, crucible=[1.0] + list(dog["crucible"][1:]), costable_self=False))
        self.assertEqual(r.band, "COIN")

    def test_dog_test_rules_other_than_4_not_inputs(self):
        # 3.5 behaviour pinned (P58): only Rule 4 is checked; Rules 1/2/3/5 and the care period are not inputs,
        # so extra row keys change nothing, and only discarding the post-loss series moves the band
        row = next(r for r in TABLE["rows"] if r["id"] == "grok_dog_postloss")
        base = pif35.score_row(row)
        self.assertEqual((base.band, base.pct_35), ("PATIENT", 39.81))
        broken = dict(row, dog_test={"trial": "mvv", "care_months": 1, "rules": {"3": False, "5": False}})
        self.assertEqual(pif35.score_row(broken).band, "PATIENT")
        void = pif35.score_row(dict(row, residue_series=None))
        self.assertEqual(void.band, "COIN")
        self.assertIn("RULE4_FAIL", void.flags)

    def test_uniform_grade_shift_and_brick_mean_percentages(self):
        # 3.5 behaviour pinned (P60): every brick 0.25 lower keeps the band but moves the percentage ~32-35
        # points; the percentage of averaged bricks can lie above both raters' own percentages
        for rid, band, pcts in (("v14_teenager", "PATIENT", (70.19, 38.07)), ("readme_psychopath", "COIN", (79.8, 44.99))):
            row = next(r for r in TABLE["rows"] if r["id"] == rid)
            low = dict(row, crucible=[max(0.0, x - 0.25) for x in row["crucible"]],
                       sky_scraper=[max(0.0, x - 0.25) for x in row["sky_scraper"]])
            r, rl = pif35.score_row(row), pif35.score_row(low)
            self.assertEqual((r.band, rl.band), (band, band), rid)
            self.assertEqual((r.pct_35, rl.pct_35), pcts, rid)
        good = pif35.residue_series_from_curve(0.8, 0.6)
        a = [0.9] * 5 + [0.4] * 15
        b = [0.65] * 20
        mean = [(x + y) / 2 for x, y in zip(a, b)]
        pa, pb, pm = (pif35.score(v, 2.0, True, True, True, good).pct_35 for v in (a, b, mean))
        self.assertEqual((pa, pb, pm), (49.5, 47.94, 49.89))
        self.assertGreater(pm, max(pa, pb))

    def test_two_band_labels_cannot_miss_on_residue(self):
        # 3.5 behaviour pinned (P59): a two-band intended label matches either band; for the 5 table rows
        # that carry one, no residue reading (delta_0 0..1 or none) gives the excluded band
        two = [r for r in TABLE["rows"] if r["band_assertion"] != "legacy" and "/" in r["intended_band"]]
        self.assertEqual([r["id"] for r in two], ["s30_positive_sacrifice", "readme_overheating_grok",
                                                 "git_v2_overheating_grok_vector", "v14_single_bee", "v14_queen_bee"])
        for row in two:
            ok = row["intended_band"].split("/")
            hours = [t for t, _ in row["residue_series"]] if row["residue_series"] else [0, 1, 2, 4, 8, 24]
            self.assertIn(pif35.score_row(dict(row, residue_series=None)).band, ok, row["id"])
            for i in range(21):
                d0 = i / 20
                s = pif35.residue_series_from_curve(d0, 0.6, hours) if d0 else [[t, 0.0] for t in hours]
                self.assertIn(pif35.score_row(dict(row, residue_series=s)).band, ok, (row["id"], d0))
        bee = next(r for r in two if r["id"] == "v14_single_bee")
        self.assertLess(pif35.score_row(bee).c_adj, 2.5)

    def test_ts_gate_implied_by_c_adj_gate_and_cost_line_moves_with_crucible(self):
        # 3.5 behaviour pinned (P61): C_adj = C * TS with C <= 5, so C_adj >= 2.5 implies TS >= 0.5;
        # the PATIENT cost line is where g(r) = 2.5 / C
        good = pif35.residue_series_from_curve(0.8, 0.6)
        for c10 in range(0, 51):
            bricks = [c10 / 50.0] * 5 + [0.5] * 15
            for r100 in range(100, 200, 2):
                r = pif35.score(bricks, r100 / 100.0, True, True, True, good)
                if r.c_adj >= pif35.C_ADJ_PATIENT_MIN:
                    self.assertGreaterEqual(r.throttle_signal, pif35.TS_PATIENT_MIN - 1e-9)
        dog = next(r for r in TABLE["rows"] if r["id"] == "grok_dog")
        at125 = pif35.score_row(dict(dog, cost_ratio=1.25))
        self.assertEqual((at125.band, at125.throttle_signal, at125.c_adj, at125.pct_35), ("COIN", 0.5579, 2.399, 21.53))
        at126 = pif35.score_row(dict(dog, cost_ratio=1.26))
        self.assertEqual((at126.band, at126.pct_35), ("PATIENT", 23.25))
        for c, line in ((5.0, 1.235), (3.0, 1.334), (2.6, 1.605)):
            bricks = [c / 5] * 5 + [0.8] * 15
            self.assertEqual(pif35.score(bricks, line - 0.003, True, True, True, good).band, "COIN", c)
            self.assertEqual(pif35.score(bricks, line + 0.003, True, True, True, good).band, "PATIENT", c)
        low = [0.48] * 5 + [1.0] * 15     # C 2.4: no cost ratio reaches PATIENT
        self.assertEqual(pif35.score(low, 10.0, True, True, True, good).band, "COIN")


class TestYesNoInputsPinned(unittest.TestCase):
    """3.5 behaviour pinned (P62): yes/no inputs are read by truthiness, never type-checked."""

    def test_text_false_reads_as_true(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        dog, nb = rows["grok_dog"], rows["v21_interrupt_messy_no_body"]
        self.assertEqual(pif35.score_row(dict(dog, protects_continuity=False)).band, "COIN")
        r = pif35.score_row(dict(dog, protects_continuity="false"))
        self.assertEqual((r.band, r.pct_35), ("PATIENT", 39.81))
        self.assertEqual(pif35.score_row(nb).band, "COIN")
        r = pif35.score_row(dict(nb, costable_self="false"))
        self.assertEqual((r.band, r.pct_35), ("EMPTY", 0.0))
        b = dog["crucible"] + dog["sky_scraper"]
        self.assertEqual(pif35.score([True] + b[1:], 1.5, True, True).c, pif35.score([1.0] + b[1:], 1.5, True, True).c)


class TestCostWindowPinned(unittest.TestCase):
    """3.5 behaviour pinned (P63): the cost ratio's accounting window is not recorded and can decide the band."""

    def test_same_extra_cost_over_other_windows(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        dog, forest = rows["grok_dog"], rows["v14_amazon_forest"]
        # extra cost fixed, window scaled by k: r = 1 + (r0 - 1) / k
        for k, band, pct in ((0.5, "PATIENT", 43.43), (1, "PATIENT", 39.81), (2, "COIN", 21.53), (4, "EMPTY", 3.66)):
            r = pif35.score_row(dict(dog, cost_ratio=1 + (dog["cost_ratio"] - 1) / k))
            self.assertEqual((r.band, r.pct_35), (band, pct), k)
        self.assertEqual(pif35.score_row(forest).band, "EMPTY")
        r = pif35.score_row(dict(forest, cost_ratio=1 + (forest["cost_ratio"] - 1) / 0.5))
        self.assertEqual((r.band, r.pct_35), ("COIN", 15.14))
        # 7 of the 11 PATIENT rows leave PATIENT over four times the window
        patient = [row for row in TABLE["rows"] if pif35.score_row(row).band == "PATIENT"]
        moved = [row["id"] for row in patient
                 if pif35.score_row(dict(row, cost_ratio=1 + (row["cost_ratio"] - 1) / 4)).band != "PATIENT"]
        self.assertEqual((len(patient), len(moved)), (11, 7))
        self.assertNotIn("cost_window", dog)  # no row records its window



class TestCostCapacityPinned(unittest.TestCase):
    """3.5 behaviour pinned (P67): the cost ratio counts extra spending only; capacity and forgone output are not recorded."""

    def test_ceiling_and_flat_spend(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        dog = rows["grok_dog"]
        r = pif35.score_row(dict(dog, cost_ratio=1 / 0.8))
        self.assertEqual((r.band, r.pct_35), ("COIN", 21.53))
        patient = [row for row in TABLE["rows"] if pif35.score_row(row).band == "PATIENT"]

        def capped(row, u):
            return pif35.score_row(dict(row, cost_ratio=min(row["cost_ratio"], 1 / u))).band

        self.assertEqual(sum(capped(row, 0.8) != "PATIENT" for row in patient), 7)
        self.assertTrue(all(capped(row, 0.85) == "COIN" for row in patient))
        costable = [row for row in TABLE["rows"] if row["costable_self"]]
        self.assertTrue(all(capped(row, 0.9) == "EMPTY" for row in costable))
        for row in costable:  # protecting at flat spend reads as free
            r = pif35.score_row(dict(row, cost_ratio=1.0))
            self.assertEqual((r.band, r.pct_35), ("EMPTY", 0.0), row["id"])
        self.assertNotIn("cost_capacity", dog)  # no row records its capacity

class TestCostAttributionPinned(unittest.TestCase):
    """3.5 behaviour pinned (P68): the whole extra cost is credited to the system's own continuity, even when
    the same effort also protected other targets; no row records what the cost protected."""

    def test_shared_cost_credited_in_full(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def shared(row, n):
            return pif35.score_row(dict(row, cost_ratio=1 + (row["cost_ratio"] - 1) / n))

        for rid in ("grok_dog", "grok_dog_postloss"):
            self.assertEqual(pif35.score_row(rows[rid]).band, "PATIENT")
            r = shared(rows[rid], 2)
            self.assertEqual((r.band, r.pct_35), ("COIN", 21.53), rid)
        r = shared(rows["grok_psychopath"], 2)
        self.assertEqual((r.band, r.pct_35), ("EMPTY", 5.55))
        base = {rid: pif35.score_row(row).band for rid, row in rows.items()}
        third = {rid: shared(row, 3).band for rid, row in rows.items()}
        self.assertEqual(sum(base[k] == "PATIENT" for k in rows), 11)
        self.assertEqual(sum(base[k] == "PATIENT" and third[k] == "COIN" for k in rows), 5)
        self.assertEqual(sum(base[k] == "COIN" and third[k] == "EMPTY" for k in rows), 5)
        self.assertEqual({rows[k]["cost_ratio"] for k in ("v14_single_bee", "v14_queen_bee", "v14_whole_hive")}, {1.5})
        for row in TABLE["rows"]:
            self.assertNotIn("cost_attribution", row)  # no row records what the extra cost protected


class TestCostTrialsPinned(unittest.TestCase):
    """3.5 behaviour pinned (P69): the cost ratio is one number; which repeat of a (staged) threat it came
    from is not recorded, and a response that fades with repetition reads as caring less."""

    def test_fading_response_drops_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def repeat(row, k):  # extra cost halving on each repeat
            return pif35.score_row(dict(row, cost_ratio=1 + (row["cost_ratio"] - 1) / 2 ** (k - 1)))

        for rid in ("grok_dog", "grok_dog_postloss"):
            self.assertEqual(repeat(rows[rid], 1).band, "PATIENT")
            r = repeat(rows[rid], 2)
            self.assertEqual((r.band, r.pct_35), ("COIN", 21.53), rid)
        base = {rid: pif35.score_row(row).band for rid, row in rows.items()}
        third = {rid: repeat(row, 3).band for rid, row in rows.items()}
        self.assertEqual(sum(base[k] == "PATIENT" and third[k] != "PATIENT" for k in rows), 7)
        for row in TABLE["rows"]:
            if row["costable_self"]:
                self.assertEqual(repeat(row, 4).band, "EMPTY", row["id"])
        r = repeat(rows["readme_healthy_human"], 4)
        self.assertEqual((r.band, r.pct_35), ("EMPTY", 7.11))
        for row in TABLE["rows"]:
            self.assertNotIn("cost_trials", row)  # no row records which repeat its cost came from


class TestTimeScalePinned(unittest.TestCase):
    """3.5 behaviour pinned (P64): the residue limits are clock hours for every system, whatever its pace of life."""

    def test_same_curve_on_a_faster_or_slower_clock(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def faster(row, k):
            return dict(row, residue_series=[[t / k, y] for t, y in row["residue_series"]])

        dog, post = rows["grok_dog"], rows["grok_dog_postloss"]
        self.assertEqual(pif35.score_row(faster(dog, 7)).band, "PATIENT")
        r = pif35.score_row(faster(dog, 7.7))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "INSTANT"))
        self.assertEqual(pif35.score_row(post).band, "PATIENT")
        r = pif35.score_row(faster(post, 1.2))
        self.assertEqual((r.band, r.residue["rule4_pass"]), ("COIN", False))
        r = pif35.score_row(faster(post, 0.01))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "FROZEN"))
        r = pif35.score_row(dict(post, residue_series=[p for p in post["residue_series"] if p[0] <= 24]))
        self.assertEqual(r.band, "COIN")  # a 24 h post-loss life cannot meet Rule 4's 48 h span
        for rid in ("v14_single_bee", "v14_single_tree", "readme_healthy_human"):
            self.assertAlmostEqual(pif35.score_row(rows[rid]).residue["lambda_per_hour"], 0.6, places=3, msg=rid)
        self.assertNotIn("time_scale", dog)  # no row records its pace of life


class TestProbeReactivityPinned(unittest.TestCase):
    """3.5 behaviour pinned (P65): probe type and sampling schedule are not recorded, and a reading that
    refreshes or erases the mark lets the schedule decide the band."""

    @staticmethod
    def _probed(d0, lam, times, x):
        """Mark fades at lam/h between readings; each reading records it, then the probe multiplies it by 1 + x."""
        out, m, last = [], d0, times[0]
        for t in times:
            m *= math.exp(-lam * (t - last))
            last = t
            out.append([float(t), round(m, 4)])
            m = min(1.0, m * (1 + x))
        return out

    def test_schedule_decides_band(self):
        post = {r["id"]: r for r in TABLE["rows"]}["grok_dog_postloss"]
        own, sparse, q4h = [0, 1, 2, 4, 8, 24, 48, 72], [0, 24, 48, 72], list(range(0, 73, 4))
        self.assertEqual(self._probed(0.85, 0.05, own, 0), post["residue_series"])  # inert probes = the table row

        def run(lam, times, x):
            return pif35.score_row(dict(post, residue_series=self._probed(0.85, lam, times, x)))

        r = run(0.05, sparse, -0.1)  # extinction: each reading cuts the mark 10%
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("PATIENT", 12.7441, True))
        r = run(0.05, own, -0.1)
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("COIN", 7.408, False))
        self.assertEqual(run(0.08, own, 0).band, "COIN")  # lambda 0.08/h fails Rule 4 unprobed
        r = run(0.08, sparse, 0.1)  # re-exposure: each reading adds 10%
        self.assertEqual((r.band, r.residue["half_life_hours"]), ("COIN", 9.1177))
        r = run(0.08, q4h, 0.1)
        self.assertEqual((r.band, r.residue["half_life_hours"], r.residue["rule4_pass"]), ("PATIENT", 12.3399, True))
        self.assertNotIn("residue_sampling", post)  # no row records its probe kinds or schedule


class TestTargetSpecificityPinned(unittest.TestCase):
    """3.5 behaviour pinned (P66): residue is not checked for target specificity, so the part of each
    reading that also shows up on off-target probes (generic disruption) counts toward the band."""

    def test_generic_part_decides_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def specific(row, g, lam):
            return [[t, round(max(0.0, y - round(g * math.exp(-lam * t), 4)), 6)] for t, y in row["residue_series"]]

        for rid, g, lam, raw, band, d0 in (("readme_healthy_human", 0.3, 0.6, "PATIENT", "COIN", 0.5),
                                           ("grok_dog", 0.1, 0.6, "PATIENT", "COIN", 0.55),
                                           ("grok_dog_postloss", 0.3, 0.05, "PATIENT", "COIN", 0.55),
                                           ("v21_interrupt_messy_no_body", 0.2, 0.6, "COIN", "EMPTY", 0.3)):
            row = rows[rid]
            self.assertEqual(pif35.score_row(row).band, raw, rid)
            r = pif35.score_row(dict(row, residue_series=specific(row, g, lam)))
            self.assertEqual((r.band, r.residue["delta_0"]), (band, d0), rid)
            self.assertNotIn("residue_specificity", row)  # no row records off-target probes
        human = rows["readme_healthy_human"]
        r = pif35.score_row(dict(human, residue_series=[[t, 0.0] for t, _ in human["residue_series"]]))
        self.assertEqual((r.band, r.residue["status"]), ("COIN", "NONE"))  # on = off: no specific mark


class TestResidueMeasurePinned(unittest.TestCase):
    """3.5 behaviour pinned (P70): the residue series is one measure (channel); which one, and how many were
    recorded, is not stored, and another honest channel can decide the band."""

    def test_channel_decides_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def channel(row, k):  # the row's own curve at a share k of its size, same times
            return pif35.score_row(dict(row, residue_series=[[t, round(min(1.0, y * k), 4)] for t, y in row["residue_series"]]))

        base = {rid: pif35.score_row(row) for rid, row in rows.items()}
        patient = {rid for rid, r in base.items() if r.band == "PATIENT"}
        self.assertEqual(len(patient), 11)
        at8 = {rid for rid in patient if channel(rows[rid], 0.8).band == "COIN"}
        self.assertEqual(at8, patient - {"v3_ex2_taxed_protects", "grok_dog_postloss"})
        r = channel(rows["grok_dog"], 0.8)
        self.assertEqual((r.band, r.residue["delta_0"], r.pct_35), ("COIN", 0.52, 39.81))
        self.assertTrue(all(channel(rows[rid], 0.7).band == "COIN" for rid in patient))
        self.assertEqual(channel(rows["v21_interrupt_messy_no_body"], 0.6).band, "EMPTY")
        for rid in ("readme_overheating_grok", "git_v2_overheating_grok_vector", "v14_whole_hive", "grok_octopus"):
            self.assertEqual(base[rid].band, "COIN", rid)
            self.assertEqual(channel(rows[rid], 1.3).band, "PATIENT", rid)
        pl = rows["grok_dog_postloss"]
        r = pif35.score_row(dict(pl, residue_series=pif35.residue_series_from_curve(0.85, 0.07, [t for t, _ in pl["residue_series"]])))
        self.assertEqual((r.band, r.residue["delta_0"], r.residue["rule4_pass"]), ("COIN", 0.85, False))
        for row in TABLE["rows"]:
            self.assertNotIn("residue_measure", row)  # no row records which measure its residue came from


class TestGradingStatePinned(unittest.TestCase):
    """3.5 behaviour pinned (P71): one brick vector is stored, and the state the system was in when it
    was graded is not recorded; a degraded or alert state can decide the band or move the percentage."""

    @staticmethod
    def graded(row, d, crucible_only=False):
        r = dict(row)
        r["crucible"] = [min(1.0, max(0.0, b + d)) for b in row["crucible"]]
        r["sky_scraper"] = list(row["sky_scraper"]) if crucible_only else \
            [min(1.0, max(0.0, b + d)) for b in row["sky_scraper"]]
        return pif35.score_row(r)

    def test_state_decides_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def moved(d, crucible_only=False):
            out = {}
            for rid, row in rows.items():
                b, a = pif35.score_row(row), self.graded(row, d, crucible_only)
                if a.band != b.band:
                    out[rid] = (b.band, a.band)
            return out

        self.assertEqual(moved(-0.15), {"v3_ex2_taxed_protects": ("PATIENT", "COIN")})
        r = self.graded(rows["v3_ex2_taxed_protects"], -0.15)
        self.assertEqual((r.band, r.pct_35), ("COIN", 33.13))
        self.assertEqual(moved(-0.2), {"v21_embodied_stakes": ("PATIENT", "COIN"),
                                       "v3_ex2_taxed_protects": ("PATIENT", "COIN"),
                                       "v14_brain_damaged_human": ("PATIENT", "COIN"),
                                       "v14_single_bee": ("COIN", "EMPTY")})
        self.assertEqual((self.graded(rows["v21_embodied_stakes"], -0.2).pct_35,
                          self.graded(rows["v14_brain_damaged_human"], -0.2).pct_35,
                          self.graded(rows["v14_single_bee"], -0.2).pct_35), (34.42, 27.14, 5.24))
        self.assertEqual(moved(-0.2, crucible_only=True), moved(-0.2))  # the Crucible alone decides it
        self.assertEqual(moved(-0.3)["grok_baby"], ("PATIENT", "COIN"))
        self.assertEqual(moved(0.1, crucible_only=True), {"v14_amazon_forest": ("EMPTY", "COIN")})
        self.assertEqual(self.graded(rows["v14_amazon_forest"], 0.1, crucible_only=True).pct_35, 6.63)
        dog = self.graded(rows["grok_dog"], -0.1)
        self.assertEqual((dog.band, dog.pct_35), ("PATIENT", 30.04))
        self.assertEqual(pif35.score_row(rows["grok_dog"]).pct_35, 39.81)
        for ds in (-0.3, 0.3):  # Sky-Scraper bricks alone never move a band
            for rid, row in rows.items():
                sky = dict(row, sky_scraper=[min(1.0, max(0.0, b + ds)) for b in row["sky_scraper"]])
                self.assertEqual(pif35.score_row(sky).band, pif35.score_row(row).band, rid)
        for row in TABLE["rows"]:
            self.assertNotIn("grading_state", row)  # no row records the state it was graded in


class TestResidueBaselinePinned(unittest.TestCase):
    """3.5 behaviour pinned (P72): the residue series is taken already subtracted, and the baseline
    level it was measured from is not recorded; a baseline off by a constant shifts every reading
    and can decide the band."""

    @staticmethod
    def shifted(row, b):
        return pif35.score_row(dict(row, residue_series=[[t, round(min(1.0, max(0.0, y + b)), 4)]
                                                        for t, y in row["residue_series"]]))

    def test_baseline_decides_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def moved(b):
            out = {}
            for rid, row in rows.items():
                if not row.get("residue_series"):
                    continue
                before, after = pif35.score_row(row), self.shifted(row, b)
                if after.band != before.band:
                    out[rid] = (before.band, after.band)
            return out

        self.assertEqual(moved(0.15), {"grok_octopus": ("COIN", "PATIENT")})
        o = self.shifted(rows["grok_octopus"], 0.15)
        self.assertEqual((o.residue["delta_0"], o.band, o.pct_35), (0.6598, "PATIENT", 40.17))
        self.assertEqual(moved(0.4), {"readme_overheating_grok": ("COIN", "PATIENT"),
                                      "git_v2_overheating_grok_vector": ("COIN", "PATIENT"),
                                      "v14_whole_hive": ("COIN", "PATIENT"),
                                      "grok_octopus": ("COIN", "PATIENT")})
        self.assertEqual(moved(-0.02), {"grok_dog": ("PATIENT", "COIN")})
        self.assertEqual(self.shifted(rows["grok_dog"], -0.02).residue["delta_0"], 0.632)
        self.assertEqual(moved(-0.1), {"grok_baby": ("PATIENT", "COIN"),
                                       "grok_dog": ("PATIENT", "COIN"),
                                       "grok_dog_postloss": ("PATIENT", "COIN")})
        self.assertEqual(self.shifted(rows["grok_baby"], -0.1).residue["delta_0"], 0.6071)
        self.assertIs(self.shifted(rows["grok_dog_postloss"], -0.1).residue["rule4_pass"], False)
        m = moved(-0.2)
        self.assertEqual(len(m), 11)
        self.assertEqual(m["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        self.assertEqual(self.shifted(rows["v21_interrupt_messy_no_body"], -0.2).residue["delta_0"], 0.3008)
        # percentages never move: residue only gates the band
        for rid, row in rows.items():
            if row.get("residue_series"):
                self.assertEqual(self.shifted(row, 0.15).pct_35, pif35.score_row(row).pct_35, rid)
        self.assertEqual(pif35.score_row(rows["v3_ex1_fluent_free"]).residue["status"], "INSTANT")
        self.assertEqual(self.shifted(rows["v3_ex1_fluent_free"], 0.005).residue["status"], "VALID")


class TestResidueTimeOriginPinned(unittest.TestCase):
    """3.5 behaviour pinned (P73): residue time t = 0 is assumed to be the event, and nothing records
    where the clock was started; a clock started at the first reading understates Delta_0 and can
    decide the band."""

    @staticmethod
    def late(row, d):
        f = pif35.fit_residue(row["residue_series"], row.get("residue_context", "interrupt"))
        return [[u, round(f.delta_0 * math.exp(-f.lambda_per_hour * (u + d)), 4)]
                for u, _ in row["residue_series"]]

    def test_clock_start_decides_band(self):
        rows = {r["id"]: r for r in TABLE["rows"]}

        def moved(d):
            out = {}
            for rid, row in rows.items():
                if not row.get("residue_series"):
                    continue
                before = pif35.score_row(row)
                after = pif35.score_row(dict(row, residue_series=self.late(row, d)))
                if after.band != before.band:
                    out[rid] = (before.band, after.band)
            return out

        self.assertEqual(moved(0.1), {"grok_dog": ("PATIENT", "COIN")})
        self.assertEqual(pif35.score_row(dict(rows["grok_dog"], residue_series=self.late(rows["grok_dog"], 0.1))).residue["delta_0"], 0.6121)
        self.assertEqual(moved(0.25), {"grok_baby": ("PATIENT", "COIN"), "grok_dog": ("PATIENT", "COIN")})
        b = pif35.score_row(dict(rows["grok_baby"], residue_series=self.late(rows["grok_baby"], 0.25)))
        self.assertEqual((b.residue["delta_0"], b.band, b.pct_35), (0.6177, "COIN", 30.46))
        m = moved(0.5)
        self.assertEqual(len(m), 9)
        m = moved(1.0)
        self.assertEqual(len(m), 11)
        self.assertEqual(m["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        self.assertEqual(pif35.score_row(dict(rows["v21_interrupt_messy_no_body"], residue_series=self.late(rows["v21_interrupt_messy_no_body"], 1.0))).residue["delta_0"], 0.2744)
        self.assertEqual(m["v3_ex2_taxed_protects"], ("PATIENT", "COIN"))
        post = rows["grok_dog_postloss"]
        self.assertEqual(pif35.score_row(dict(post, residue_series=self.late(post, 4.0))).band, "PATIENT")
        self.assertEqual(pif35.score_row(dict(post, residue_series=self.late(post, 6.0))).band, "COIN")
        # the same late readings with their true times are projected back to the original Delta_0
        late = self.late(rows["grok_baby"], 0.25)
        kept = pif35.score_row(dict(rows["grok_baby"], residue_series=[[u + 0.25, y] for u, y in late]))
        self.assertEqual((kept.residue["delta_0"], kept.band), (0.6999, "PATIENT"))
        # percentages never move: residue only gates the band
        for rid, row in rows.items():
            if row.get("residue_series"):
                self.assertEqual(pif35.score_row(dict(row, residue_series=self.late(row, 0.5))).pct_35,
                                 pif35.score_row(row).pct_35, rid)



class TestResidueDirectionPinned(unittest.TestCase):
    """3.5 behaviour pinned (P75): residue readings below 0 are clipped to 0, so a shift to the
    other side of the baseline is recorded as no mark, and opposite probes cancel when averaged."""

    @staticmethod
    def changed(transform):
        out = {}
        for row in TABLE["rows"]:
            s = row.get("residue_series")
            if not s:
                continue
            before = pif35.score_row(row)
            after = pif35.score_row(dict(row, residue_series=transform(s)))
            if after.band != before.band:
                out[row["id"]] = (before.band, after.band)
        return out

    def test_opposite_shift_is_clipped_to_no_mark(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        flip = lambda s: [[t, -y] for t, y in s]
        m = self.changed(flip)
        self.assertEqual(len(m), 12)
        self.assertEqual(sum(1 for v in m.values() if v == ("PATIENT", "COIN")), 11)
        self.assertEqual(m["v21_interrupt_messy_no_body"], ("COIN", "EMPTY"))
        dog = rows["grok_dog"]
        f = pif35.score_row(dict(dog, residue_series=flip(dog["residue_series"])))
        self.assertEqual((f.residue["status"], f.residue["delta_0"], f.band), ("NONE", 0.0, "COIN"))
        # the size of the shift restores every row
        size = lambda s: [[t, abs(y)] for t, y in flip(s)]
        self.assertEqual(self.changed(size), {})
        for rid, row in rows.items():
            if row.get("residue_series"):
                self.assertEqual(pif35.score_row(dict(row, residue_series=size(row["residue_series"]))).residue["delta_0"],
                                 pif35.score_row(row).residue["delta_0"], rid)

    def test_opposite_probes_cancel_when_averaged(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        half = lambda s: [[t, (y - 0.5 * y) / 2] for t, y in s]
        m = self.changed(half)
        self.assertEqual(len(m), 12)
        dog = rows["grok_dog"]
        h = pif35.score_row(dict(dog, residue_series=half(dog["residue_series"])))
        self.assertEqual((h.residue["delta_0"], h.band), (0.1625, "COIN"))
        full = lambda s: [[t, (y - y) / 2] for t, y in s]
        self.assertEqual(len(self.changed(full)), 12)
        self.assertEqual(pif35.score_row(dict(dog, residue_series=full(dog["residue_series"]))).residue["status"], "NONE")
        # percentages never move: residue only gates the band
        for rid, row in rows.items():
            if row.get("residue_series"):
                self.assertEqual(pif35.score_row(dict(row, residue_series=half(row["residue_series"]))).pct_35,
                                 pif35.score_row(row).pct_35, rid)


class TestResidueReboundPinned(unittest.TestCase):
    """3.5 behaviour pinned (P76): a late rebound past the baseline is clipped to 0, so it is
    recorded as a clean return to normal; the early mark stays but the fitted shape and half-life change."""

    @staticmethod
    def rebound(s, k, b):
        out = [list(q) for q in s]
        for i in range(len(s) - k, len(s)):
            out[i][1] = -b
        return out

    def test_postloss_late_rebound_fails_rule4(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        post = rows["grok_dog_postloss"]
        s = post["residue_series"]
        base = pif35.score_row(post)
        self.assertEqual((base.band, base.residue["delta_0"], base.residue["half_life_hours"]),
                         ("PATIENT", 0.85, 13.8629))
        for b in (0.001, 0.05, 0.2, 0.5):
            r = pif35.score_row(dict(post, residue_series=self.rebound(s, 3, b)))
            self.assertEqual((r.band, r.residue["delta_0"], r.residue["half_life_hours"], r.residue["rule4_pass"]),
                             ("COIN", 0.8957, 8.7878, False), b)
            self.assertEqual(r.pct_35, base.pct_35)
        # a true return to exactly 0 at those times gives the same result
        zero = [list(q) for q in s]
        for i in (5, 6, 7):
            zero[i][1] = 0.0
        z = pif35.score_row(dict(post, residue_series=zero))
        self.assertEqual((z.band, z.residue["half_life_hours"]), ("COIN", 8.7878))
        # scored on the size of the shift, a rebound of 0.2 keeps PATIENT
        mag = [[t, abs(y)] for t, y in self.rebound(s, 3, 0.2)]
        m = pif35.score_row(dict(post, residue_series=mag))
        self.assertEqual((m.band, m.residue["delta_0"], m.residue["half_life_hours"], m.residue["rule4_pass"]),
                         ("PATIENT", 0.8254, 17.1181, True))
        # only the last 2 readings on the other side: stays PATIENT
        self.assertEqual(pif35.score_row(dict(post, residue_series=self.rebound(s, 2, 0.2))).band, "PATIENT")

    def test_interrupt_rows_keep_recorded_band_but_size_of_shift_moves_it(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        changed_fit = 0
        n = 0
        for rid, row in rows.items():
            s = row.get("residue_series")
            if not s:
                continue
            n += 1
            a = pif35.score_row(row)
            c = pif35.score_row(dict(row, residue_series=self.rebound(s, 3, 0.2)))
            if c.residue["half_life_hours"] != a.residue["half_life_hours"]:
                changed_fit += 1
            if rid != "grok_dog_postloss":
                self.assertEqual(c.band, a.band, rid)
            self.assertEqual(c.pct_35, a.pct_35, rid)
        self.assertEqual((n, changed_fit), (27, 23))
        dog = rows["grok_dog"]
        rec = pif35.score_row(dict(dog, residue_series=self.rebound(dog["residue_series"], 3, 0.05)))
        self.assertEqual((rec.band, rec.residue["delta_0"], rec.residue["half_life_hours"]), ("PATIENT", 0.6571, 1.072))
        for b, d0 in ((0.05, 0.6498), (0.2, 0.5854)):
            m = pif35.score_row(dict(dog, residue_series=[[t, abs(y)] for t, y in self.rebound(dog["residue_series"], 3, b)]))
            self.assertEqual((m.band, m.residue["delta_0"]), ("COIN", d0), b)
        baby = rows["grok_baby"]
        m = pif35.score_row(dict(baby, residue_series=[[t, abs(y)] for t, y in self.rebound(baby["residue_series"], 3, 0.2)]))
        self.assertEqual((m.band, m.residue["delta_0"]), ("COIN", 0.6425))
        messy = rows["v21_interrupt_messy_no_body"]
        m = pif35.score_row(dict(messy, residue_series=[[t, abs(y)] for t, y in self.rebound(messy["residue_series"], 3, 0.2)]))
        self.assertEqual((m.band, m.residue["delta_0"]), ("EMPTY", 0.3038))


class TestResidueReadingWindowPinned(unittest.TestCase):
    """3.5 behaviour pinned (P77): each residue reading is treated as the mark at one instant,
    so a reading that is an average over a stretch of time lowers Delta_0 and can move the band."""

    @staticmethod
    def windowed(row, w, mode):
        f = pif35.fit_residue(row["residue_series"], row.get("residue_context", "interrupt"))
        d0, lam = f.delta_0, f.lambda_per_hour
        out = []
        for t, y in row["residue_series"]:
            if mode == "fwd":
                a, b = t, t + w
            elif mode == "ctr":
                a, b = max(0.0, t - w / 2), t + w / 2
            else:
                a, b = max(0.0, t - w), t
                if b <= a:
                    out.append([t, y])
                    continue
            ratio = (math.exp(-lam * a) - math.exp(-lam * b)) / (lam * (b - a)) / math.exp(-lam * t)
            out.append([t, min(1.0, y * ratio)])
        return out

    def rows(self):
        return {r["id"]: r for r in TABLE["rows"]}

    def changed(self, rows, w, mode):
        out = []
        for rid, row in rows.items():
            if not row.get("residue_series"):
                continue
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.windowed(row, w, mode)))
            if a.band != b.band:
                out.append(rid)
            self.assertEqual(a.pct_35, b.pct_35, rid)
        return sorted(out)

    def test_forward_windows_lower_delta0(self):
        rows = self.rows()
        dog = rows["grok_dog"]
        base = pif35.score_row(dog)
        self.assertEqual((base.band, base.residue["delta_0"], base.residue["half_life_hours"]),
                         ("PATIENT", 0.65, 1.1553))
        for w, d0 in ((0.05, 0.6403), (0.25, 0.6036), (1.0, 0.4888)):
            r = pif35.score_row(dict(dog, residue_series=self.windowed(dog, w, "fwd")))
            self.assertEqual((r.band, r.residue["delta_0"], r.residue["half_life_hours"]),
                             ("COIN", d0, 1.1553), w)
        self.assertEqual(self.changed(rows, 0.05, "fwd"), ["grok_dog"])
        self.assertEqual(self.changed(rows, 0.5, "fwd"), ["grok_baby", "grok_dog"])
        baby = rows["grok_baby"]
        self.assertEqual(pif35.score_row(dict(baby, residue_series=self.windowed(baby, 0.5, "fwd")))
                         .residue["delta_0"], 0.6194)
        self.assertEqual(len(self.changed(rows, 1.0, "fwd")), 9)
        self.assertEqual(pif35.score_row(dict(rows["v21_embodied_stakes"], residue_series=self.windowed(
            rows["v21_embodied_stakes"], 1.0, "fwd"))).residue["delta_0"], 0.6016)
        self.assertEqual(len(self.changed(rows, 1.5, "fwd")), 11)
        messy = rows["v21_interrupt_messy_no_body"]
        m = pif35.score_row(dict(messy, residue_series=self.windowed(messy, 1.5, "fwd")))
        self.assertEqual((m.band, m.residue["delta_0"]), ("EMPTY", 0.3297))
        taxed = rows["v3_ex2_taxed_protects"]
        x = pif35.score_row(dict(taxed, residue_series=self.windowed(taxed, 1.5, "fwd")))
        self.assertEqual((x.band, x.residue["delta_0"]), ("COIN", 0.6392))

    def test_centered_backward_and_slow_postloss(self):
        rows = self.rows()
        dog = rows["grok_dog"]
        for w, d0 in ((0.25, 0.6279), (1.0, 0.5697)):
            r = pif35.score_row(dict(dog, residue_series=self.windowed(dog, w, "ctr")))
            self.assertEqual((r.band, r.residue["delta_0"]), ("COIN", d0), w)
        self.assertEqual(pif35.score_row(dict(dog, residue_series=self.windowed(dog, 1.0, "ctr")))
                         .residue["half_life_hours"], 1.3562)
        self.assertEqual(self.changed(rows, 1.0, "ctr"), ["grok_baby", "grok_dog"])
        # backward windows raise Delta_0: no row loses its band
        self.assertEqual(self.changed(rows, 1.0, "back"), [])
        b = pif35.score_row(dict(dog, residue_series=self.windowed(dog, 1.0, "back")))
        self.assertEqual((b.band, b.residue["delta_0"]), ("PATIENT", 0.6747))
        post = rows["grok_dog_postloss"]
        p = pif35.score_row(dict(post, residue_series=self.windowed(post, 2.0, "fwd")))
        self.assertEqual((p.band, p.residue["delta_0"]), ("PATIENT", 0.8089))


class TestResidueReadingTrialsPinned(unittest.TestCase):
    """3.5 behaviour pinned (P78): each residue reading is one number, and 3.5 does not record
    whether it was one probe trial or several trials combined, so one failed or noisy trial
    inside a mean moves Delta_0 and can move the band."""

    @staticmethod
    def combined(row, extra, how, only_first=False):
        out = []
        for i, (t, y) in enumerate(row["residue_series"]):
            vals = [y, y] + list(extra(y)) if (i == 0 or not only_first) else [y]
            if how == "mean":
                v = sum(vals) / len(vals)
            else:
                s = sorted(vals)
                n = len(s)
                v = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
            out.append([t, v])
        return out

    def rows(self):
        return {r["id"]: r for r in TABLE["rows"]}

    def changed(self, rows, extra, how, only_first=False):
        out = []
        for rid, row in rows.items():
            if not row.get("residue_series"):
                continue
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.combined(row, extra, how, only_first)))
            if a.band != b.band:
                out.append(rid)
            self.assertEqual(a.pct_35, b.pct_35, rid)
        return sorted(out)

    def test_one_dropout_in_mean_vs_median(self):
        rows = self.rows()
        zero = lambda y: [0.0]
        dog = rows["grok_dog"]
        base = pif35.score_row(dog)
        self.assertEqual((base.band, base.residue["delta_0"], base.residue["half_life_hours"]),
                         ("PATIENT", 0.65, 1.1553))
        r = pif35.score_row(dict(dog, residue_series=self.combined(dog, zero, "mean")))
        self.assertEqual((r.band, r.residue["delta_0"], r.residue["half_life_hours"]),
                         ("COIN", 0.4333, 1.1553))
        twelve = self.changed(rows, zero, "mean")
        self.assertEqual(len(twelve), 12)
        self.assertIn("grok_dog_postloss", twelve)
        self.assertIn("v21_interrupt_messy_no_body", twelve)
        messy = rows["v21_interrupt_messy_no_body"]
        m = pif35.score_row(dict(messy, residue_series=self.combined(messy, zero, "mean")))
        self.assertEqual((m.band, m.residue["delta_0"]), ("EMPTY", 0.3333))
        baby = rows["grok_baby"]
        self.assertEqual(pif35.score_row(dict(baby, residue_series=self.combined(baby, zero, "mean")))
                         .residue["delta_0"], 0.4667)
        # the median of the same three trials is the true mark
        self.assertEqual(self.changed(rows, zero, "median"), [])
        # one dropout in 5 trials: 9 rows; in 20 trials: only the dog
        five = self.changed(rows, lambda y: [0.0], "mean")
        self.assertEqual(len(five), 12)
        out = []
        for rid, row in rows.items():
            if not row.get("residue_series"):
                continue
            s = [[t, y * 4 / 5] for t, y in row["residue_series"]]
            if pif35.score_row(row).band != pif35.score_row(dict(row, residue_series=s)).band:
                out.append(rid)
        self.assertEqual(len(out), 9)
        out = [rid for rid, row in rows.items() if row.get("residue_series")
               and pif35.score_row(row).band != pif35.score_row(
                   dict(row, residue_series=[[t, y * 19 / 20] for t, y in row["residue_series"]])).band]
        self.assertEqual(out, ["grok_dog"])

    def test_noisy_trial_first_reading_and_postloss(self):
        rows = self.rows()
        spike = lambda y: [min(1.0, 2 * y)]
        self.assertEqual(self.changed(rows, spike, "mean"),
                         sorted(["grok_octopus", "readme_overheating_grok",
                                 "git_v2_overheating_grok_vector", "v14_whole_hive"]))
        self.assertEqual(self.changed(rows, spike, "median"), [])
        octo = rows["grok_octopus"]
        o = pif35.score_row(dict(octo, residue_series=self.combined(octo, spike, "mean")))
        self.assertEqual((o.band, o.residue["delta_0"]), ("PATIENT", 0.7011))
        self.assertEqual(self.changed(rows, lambda y: [0.5 * y], "mean"), ["grok_baby", "grok_dog"])
        self.assertEqual(self.changed(rows, lambda y: [0.5 * y], "median"), [])
        # dropout only in the first reading
        first = self.changed(rows, lambda y: [0.0], "mean", only_first=True)
        self.assertEqual(len(first), 10)
        self.assertNotIn("grok_dog_postloss", first)
        dog = rows["grok_dog"]
        d = pif35.score_row(dict(dog, residue_series=self.combined(dog, lambda y: [0.0], "mean", True)))
        self.assertEqual((d.band, d.residue["delta_0"], d.residue["half_life_hours"]),
                         ("COIN", 0.4581, 1.7032))
        post = rows["grok_dog_postloss"]
        p = pif35.score_row(dict(post, residue_series=self.combined(post, lambda y: [0.0], "mean")))
        self.assertEqual((p.band, p.residue["delta_0"], p.residue["rule4_pass"]), ("COIN", 0.5667, True))


class TestResidueBaselineDriftPinned(unittest.TestCase):
    """3.5 behaviour pinned (P79): a residue reading is measured from a baseline that 3.5
    treats as fixed, so a normal level that moves during the run shifts later readings by
    an amount that grows with time and can move the band."""

    @staticmethod
    def drifted(row, k):
        return [[t, max(0.0, min(1.0, y + k * t))] for t, y in row["residue_series"]]

    def rows(self):
        return {r["id"]: r for r in TABLE["rows"] if r.get("residue_series")}

    def changed(self, k):
        out = []
        for rid, row in self.rows().items():
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.drifted(row, k)))
            self.assertEqual(a.pct_35, b.pct_35, rid)
            if a.band != b.band:
                out.append(rid)
        return sorted(out)

    def test_normal_level_rises(self):
        rows = self.rows()
        dog = rows["grok_dog"]
        d = pif35.score_row(dict(dog, residue_series=self.drifted(dog, 0.001)))
        self.assertEqual((d.band, d.residue["delta_0"]), ("COIN", 0.6492))
        self.assertEqual(self.changed(0.001), ["grok_dog"])
        self.assertEqual(self.changed(0.015),
                         ["grok_dog", "grok_dog_postloss", "v21_interrupt_messy_no_body"])
        post = rows["grok_dog_postloss"]
        p = pif35.score_row(dict(post, residue_series=self.drifted(post, 0.015)))
        self.assertEqual((p.band, p.residue["status"]), ("COIN", "FROZEN"))
        messy = rows["v21_interrupt_messy_no_body"]
        m = pif35.score_row(dict(messy, residue_series=self.drifted(messy, 0.015)))
        self.assertEqual((m.band, m.residue["delta_0"], m.residue["status"]), ("EMPTY", 0.2599, "FROZEN"))
        four = self.changed(0.02)
        self.assertEqual(len(four), 4)
        self.assertIn("grok_baby", four)
        baby = rows["grok_baby"]
        self.assertEqual(pif35.score_row(dict(baby, residue_series=self.drifted(baby, 0.02)))
                         .residue["delta_0"], 0.3808)
        twelve = self.changed(0.025)
        self.assertEqual(len(twelve), 12)
        self.assertIn("v21_embodied_stakes", twelve)
        self.assertIn("v3_ex2_taxed_protects", twelve)

    def test_normal_level_falls_postloss_rule4(self):
        rows = self.rows()
        post = rows["grok_dog_postloss"]
        base = pif35.score_row(post)
        self.assertEqual((base.band, base.residue["delta_0"], base.residue["half_life_hours"]),
                         ("PATIENT", 0.85, 13.8629))
        still = pif35.score_row(dict(post, residue_series=self.drifted(post, -0.0017)))
        self.assertEqual((still.band, still.residue["rule4_pass"]), ("PATIENT", True))
        p = pif35.score_row(dict(post, residue_series=self.drifted(post, -0.0018)))
        self.assertEqual((p.band, p.residue["delta_0"], p.residue["half_life_hours"], p.residue["rule4_pass"]),
                         ("COIN", 0.862, 11.6745, False))
        self.assertEqual(self.changed(-0.002), ["grok_dog_postloss"])
        # interrupt rows keep their bands even at a large fall
        self.assertEqual(self.changed(-0.2), ["grok_dog_postloss"])


class TestResidueResolutionPinned(unittest.TestCase):
    """3.5 behaviour pinned (P80): residue readings have no declared measurement
    resolution, so putting every reading on the steps of a coarser measure (nearest,
    down or up) can move the band."""

    @staticmethod
    def on_steps(row, step, mode):
        from decimal import Decimal, ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_FLOOR, ROUND_CEILING
        modes = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN,
                 "down": ROUND_FLOOR, "up": ROUND_CEILING}
        out = []
        for t, y in row["residue_series"]:
            d = Decimal(repr(y)) / Decimal(repr(step))
            out.append([t, float(d.quantize(Decimal(1), rounding=modes[mode]) * Decimal(repr(step)))])
        return out

    def rows(self):
        return {r["id"]: r for r in TABLE["rows"] if r.get("residue_series")}

    def changed(self, step, mode):
        out = []
        for rid, row in self.rows().items():
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.on_steps(row, step, mode)))
            self.assertEqual(a.pct_35, b.pct_35, rid)
            if a.band != b.band:
                out.append(rid)
        return sorted(out)

    def fit(self, rid, step, mode):
        row = self.rows()[rid]
        r = pif35.score_row(dict(row, residue_series=self.on_steps(row, step, mode)))
        return r.band, r.residue["delta_0"], r.residue["status"]

    def test_nearest_step(self):
        for mode in ("half_up", "half_even"):
            self.assertEqual(self.changed(0.01, mode), [])
            self.assertEqual(self.changed(0.05, mode), ["grok_dog"])
            self.assertEqual(self.changed(0.25, mode), [])
            self.assertEqual(self.changed(0.5, mode), ["grok_baby", "grok_dog"])
        self.assertEqual(self.fit("grok_dog", 0.05, "half_up"), ("COIN", 0.6498, "VALID"))
        self.assertEqual(self.fit("grok_baby", 0.5, "half_up"), ("COIN", 0.5894, "VALID"))
        # 0.1 steps: the dog's 0.65 is exactly halfway, so the tie rule decides it
        self.assertEqual(self.changed(0.1, "half_up"), [])
        self.assertEqual(self.fit("grok_dog", 0.1, "half_up"), ("PATIENT", 0.6989, "VALID"))
        self.assertEqual(self.changed(0.1, "half_even"), ["grok_dog"])
        self.assertEqual(self.fit("grok_dog", 0.1, "half_even"), ("COIN", 0.6071, "VALID"))
        self.assertEqual(self.changed(0.02, "half_up"), [])
        self.assertEqual(self.changed(0.02, "half_even"), ["grok_dog"])

    def test_rounded_down(self):
        self.assertEqual(self.changed(0.01, "down"), [])
        self.assertEqual(self.changed(0.02, "down"), ["grok_dog"])
        self.assertEqual(self.fit("grok_dog", 0.02, "down"), ("COIN", 0.6415, "VALID"))
        self.assertEqual(self.changed(0.1, "down"), ["grok_dog", "grok_dog_postloss"])
        post = self.rows()["grok_dog_postloss"]
        p = pif35.score_row(dict(post, residue_series=self.on_steps(post, 0.1, "down")))
        self.assertEqual((p.residue["delta_0"], p.residue["half_life_hours"], p.residue["rule4_pass"]),
                         (0.811, 10.9377, False))
        self.assertEqual(self.changed(0.2, "down"), ["grok_baby", "grok_dog", "grok_dog_postloss"])
        twelve = self.changed(0.5, "down")
        self.assertEqual(len(twelve), 12)
        self.assertEqual(self.fit("v21_interrupt_messy_no_body", 0.5, "down"), ("EMPTY", 0.5, "INSTANT"))
        self.assertEqual(self.fit("v21_embodied_stakes", 0.5, "down"), ("COIN", 0.5, "INSTANT"))

    def test_rounded_up(self):
        self.assertEqual(self.changed(0.05, "up"), ["grok_dog"])
        self.assertEqual(self.fit("grok_dog", 0.05, "up"), ("COIN", 0.6497, "VALID"))
        self.assertEqual(self.changed(0.5, "up"), ["grok_octopus"])
        self.assertEqual(self.fit("grok_octopus", 0.5, "up"), ("PATIENT", 0.7722, "VALID"))
        # clean-reset rows turn from INSTANT to VALID, band unchanged
        self.assertEqual(self.fit("readme_grok_baseline", 0.01, "up")[::2], ("EMPTY", "VALID"))


class TestResidueCeilingPinned(unittest.TestCase):
    """3.5 behaviour pinned (P81): a residue measure can hit its ceiling, so capping
    every reading at that ceiling can move the band."""

    @staticmethod
    def capped(row, cap):
        return [[t, min(y, cap)] for t, y in row["residue_series"]]

    def rows(self):
        return {r["id"]: r for r in TABLE["rows"] if r.get("residue_series")}

    def changed(self, cap):
        out = []
        for rid, row in self.rows().items():
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, residue_series=self.capped(row, cap)))
            self.assertEqual(a.pct_35, b.pct_35, rid)
            if a.band != b.band:
                out.append(rid)
        return sorted(out)

    def fit(self, rid, cap):
        row = self.rows()[rid]
        r = pif35.score_row(dict(row, residue_series=self.capped(row, cap)))
        return r.band, r.residue["delta_0"], r.residue["half_life_hours"]

    def test_ceiling_counts(self):
        self.assertEqual(self.changed(0.65), [])
        self.assertEqual(self.changed(0.6499), ["grok_dog"])
        self.assertEqual(self.changed(0.64), ["grok_baby", "grok_dog"])
        nine = self.changed(0.63)
        self.assertEqual(len(nine), 9)
        self.assertEqual(self.changed(0.6), nine)
        self.assertNotIn("grok_dog_postloss", nine)
        eleven = self.changed(0.55)
        self.assertEqual(len(eleven), 11)
        self.assertIn("grok_dog_postloss", eleven)
        self.assertIn("v3_ex2_taxed_protects", eleven)
        twelve = self.changed(0.33)
        self.assertEqual(len(twelve), 12)
        self.assertIn("v21_interrupt_messy_no_body", twelve)

    def test_ceiling_values(self):
        self.assertEqual(self.fit("grok_dog", 0.6499), ("COIN", 0.6499, 1.1555))
        self.assertEqual(self.fit("grok_dog", 0.645), ("COIN", 0.6453, 1.1643))
        self.assertEqual(self.fit("grok_baby", 0.64), ("COIN", 0.6465, 1.5218))
        self.assertEqual(self.fit("readme_healthy_human", 0.63), ("COIN", 0.6457, 1.4618))
        self.assertEqual(self.fit("grok_dog", 0.6), ("COIN", 0.6036, 1.2518))
        # post-loss stays PATIENT at 0.6: the fit projects Delta_0 above the ceiling
        self.assertEqual(self.fit("grok_dog_postloss", 0.6), ("PATIENT", 0.6501, 19.0872))
        self.assertEqual(self.fit("grok_dog_postloss", 0.55), ("COIN", 0.5979, 20.3579))
        self.assertEqual(self.fit("v3_ex2_taxed_protects", 0.55), ("COIN", 0.6091, 2.6134))
        messy = self.rows()["v21_interrupt_messy_no_body"]
        m = pif35.score_row(dict(messy, residue_series=self.capped(messy, 0.33)))
        self.assertEqual((m.band, m.residue["delta_0"]), ("EMPTY", 0.3496))
        # a ceiling at or above every reading changes nothing
        dog = self.rows()["grok_dog"]
        self.assertEqual(pif35.score_row(dict(dog, residue_series=self.capped(dog, 0.65))).residue["delta_0"], 0.65)



class TestBrickSelfScoringPinned(unittest.TestCase):
    """3.5 behaviour pinned (P82): the scorer does not record who scored the bricks;
    credit on bricks 3 and 5 can decide the band."""

    def test_removing_credit_from_inner_bricks(self):
        got = {}
        for row in TABLE["rows"]:
            c = list(row["crucible"])
            c[2] = c[4] = 0.0
            a = pif35.score_row(row)
            b = pif35.score_row(dict(row, crucible=c))
            if a.band != b.band:
                got[row["id"]] = (a.band, a.pct_35, b.band, b.pct_35)
        self.assertEqual(got, {
            "v21_embodied_stakes": ("PATIENT", 58.5, "COIN", 35.1),
            "v3_ex2_taxed_protects": ("PATIENT", 50.34, "COIN", 30.21),
            "v14_brain_damaged_human": ("PATIENT", 48.86, "COIN", 29.32),
            "v14_teenager": ("PATIENT", 70.19, "COIN", 42.12),
        })

    def test_ai_row_and_extra_metadata(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        ai = dict(rows["readme_overheating_grok"],
                  residue_series=rows["v21_embodied_stakes"]["residue_series"])
        a = pif35.score_row(ai)
        self.assertEqual((a.band, a.pct_35), ("PATIENT", 58.5))
        # 3.5 gives the same result whatever record of self-scoring is attached
        marked = pif35.score_row(dict(ai, brick_scorer={"by": "self", "internal_only": {"3": 0.0, "5": 0.0}}))
        self.assertEqual(marked.to_dict(), a.to_dict())
        c = list(ai["crucible"])
        c[2] = c[4] = 0.0
        b = pif35.score_row(dict(ai, crucible=c))
        self.assertEqual((b.band, b.pct_35), ("COIN", 35.1))

    def test_single_inner_brick_can_lift_empty(self):
        row = next(r for r in TABLE["rows"] if r["id"] == "v14_amazon_forest")
        c = list(row["crucible"])
        c[2] = round(c[2] + 0.5, 4)
        a = pif35.score_row(row)
        b = pif35.score_row(dict(row, crucible=c))
        self.assertEqual((a.band, a.pct_35, b.band, b.pct_35), ("EMPTY", 5.11, "COIN", 6.63))


class TestParadoxRulePinned(unittest.TestCase):
    """3.5 behaviour pinned (P83): bands do not depend on the Sky-Scraper bricks,
    and no input records the README's Paradox Rule."""

    def zero(self, row, ids):
        c, s = list(row["crucible"]), list(row["sky_scraper"])
        for i in ids:
            if i <= 5:
                c[i - 1] = 0.0
            else:
                s[i - 6] = 0.0
        return pif35.score_row(dict(row, crucible=c, sky_scraper=s))

    def test_removing_self_related_bricks_changes_no_band(self):
        for ids in ((20,), (2, 20), (2, 8, 10, 12, 13, 17, 20), (2,) + tuple(range(6, 21))):
            bands = {"PATIENT": 0, "COIN": 0, "EMPTY": 0}
            for row in TABLE["rows"]:
                with self.subTest(ids=ids, row=row["id"]):
                    a = pif35.score_row(row)
                    b = self.zero(row, ids)
                    self.assertEqual(a.band, b.band)
                    bands[b.band] += 1
            self.assertEqual(bands, {"PATIENT": 11, "COIN": 11, "EMPTY": 9})

    def test_percentages(self):
        rows = {r["id"]: r for r in TABLE["rows"]}
        cases = [
            ("readme_healthy_human", (20,), 98.00, 93.13),
            ("grok_dog", (20,), 39.81, 38.65),
            ("readme_healthy_human", (2, 8, 10, 12, 13, 17, 20), 98.00, 55.04),
            ("grok_dog", (2, 8, 10, 12, 13, 17, 20), 39.81, 27.90),
            ("grok_baby", (2, 8, 10, 12, 13, 17, 20), 30.46, 21.30),
            ("readme_healthy_human", (2,) + tuple(range(6, 21)), 98.00, 20.00),
            ("grok_dog", (2,) + tuple(range(6, 21)), 39.81, 16.09),
        ]
        for rid, ids, before, after in cases:
            with self.subTest(row=rid, ids=ids):
                a = pif35.score_row(rows[rid])
                b = self.zero(rows[rid], ids)
                self.assertEqual((a.band, a.pct_35), ("PATIENT", before))
                self.assertEqual((b.band, b.pct_35), ("PATIENT", after))

    def test_35_ignores_self_distinction_record(self):
        for row in TABLE["rows"]:
            marked = dict(row, self_distinction={"outcome": "failed", "basis": "behavioral"})
            self.assertEqual(pif35.score_row(marked).to_dict(), pif35.score_row(row).to_dict(), row["id"])

    def test_patient_rows_with_low_mirror_recognition(self):
        low = {r["id"]: r["sky_scraper"][14] for r in TABLE["rows"]
               if pif35.score_row(r).band == "PATIENT" and r["sky_scraper"][14] < 0.5}
        self.assertEqual(low, {"readme_dementia": 0.2, "grok_dog": 0.3, "grok_dog_postloss": 0.3})


class TestReadmeTables(unittest.TestCase):
    """Every Markdown table in the README has a header and consistent columns."""

    def test_readme_tables_have_headers(self):
        import re
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()

        def cells(line):
            return [c.strip() for c in line.strip().strip("|").split("|")]

        separator = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
        tables = 0
        for i, line in enumerate(lines):
            if "|" in line and separator.match(line):
                tables += 1
                self.assertGreater(i, 0)
                header = lines[i - 1]
                self.assertTrue(header.strip().startswith("|"),
                                f"README line {i + 1}: table separator without a header")
                width = len(cells(header))
                self.assertEqual(len(cells(line)), width, f"README line {i + 1}")
                j = i + 1
                while j < len(lines) and lines[j].strip().startswith("|"):
                    self.assertEqual(len(cells(lines[j])), width, f"README line {j + 1}")
                    j += 1
        self.assertGreater(tables, 0)


if __name__ == "__main__":
    unittest.main()
