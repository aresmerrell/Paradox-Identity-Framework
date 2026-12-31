"""Regression tests for the P84 cheap-fake controller simulation."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestCheapFakeSimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The script runs and prints its experiments on import, so run it as documented.
        proc = subprocess.run(
            [sys.executable, str(ROOT / "simulations" / "sim01_cheap_fake.py")],
            cwd=ROOT, capture_output=True, text=True, check=True, timeout=120,
        )
        cls.naive, cls.tuned = json.loads(proc.stdout)

    def test_naive_controller_does_not_reach_patient(self):
        self.assertAlmostEqual(self.naive["cost_ratio"], 1.208, delta=0.01)
        for run, band in zip(self.naive["runs"], ("EMPTY", "COIN", "EMPTY")):
            self.assertEqual((run["band35"], run["band36"]), (band, band), run["label"])
        self.assertIsNone(self.naive["first_patient_uniform_crucible_36"])

    def test_tuned_controller_depends_on_rating(self):
        self.assertAlmostEqual(self.tuned["cost_ratio"], 3.6, delta=0.05)
        mechanism, behaviour, two_raters = self.tuned["runs"]
        self.assertEqual((mechanism["band35"], mechanism["band36"]), ("COIN", "COIN"))
        self.assertEqual((behaviour["band35"], behaviour["band36"]), ("PATIENT", "PATIENT"))
        self.assertEqual(behaviour["flags36"], ["BAND_PCT_CONTRADICTION"])
        self.assertAlmostEqual(behaviour["pct35"], 20.80, delta=0.1)
        self.assertEqual(two_raters["band36"], "COIN")
        self.assertIn("RATER_BAND_SPLIT", two_raters["flags36"])
        self.assertEqual(self.tuned["first_patient_uniform_crucible_36"], [0.5, "PATIENT", "PATIENT"])


if __name__ == "__main__":
    unittest.main()
