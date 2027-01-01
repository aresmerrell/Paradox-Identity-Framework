"""Documentation links for the PIF simulations."""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSimulationDocs(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return f.read()

    def test_front_pages_link_to_simulations(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "simulations", "README.md")))
        self.assertIn("(simulations/README.md)", self.read("README.md"))
        self.assertIn("/blob/main/simulations/README.md)", self.read("llms.txt"))

    def test_every_simulation_is_listed(self):
        index = self.read("simulations/README.md")
        for name in sorted(os.listdir(os.path.join(ROOT, "simulations"))):
            if name.startswith("sim") and name.endswith((".py", ".md")):
                with self.subTest(name=name):
                    self.assertIn("(" + name + ")", index)
