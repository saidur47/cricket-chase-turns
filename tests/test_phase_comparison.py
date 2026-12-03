import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from chase.phase_comparison import compare_predictions


class PhaseComparisonTests(unittest.TestCase):
    def test_identical_predictions_have_zero_differences_and_intervals(self):
        rows, boot, _ = compare_predictions(
            ["a", "a", "b", "b"], [0, 2, 0, 1], [1, 1, 0, 0],
            [.7, .9, .4, .2], [.7, .9, .4, .2], replicates=60)
        for row in rows:
            for key in ("delta_log_loss", "delta_brier", "mean_abs_delta_pp"):
                self.assertEqual(row[key], 0)
                self.assertEqual(row[key + "_lo"], 0)
                self.assertEqual(row[key + "_hi"], 0)
        self.assertTrue(np.all(boot[np.isfinite(boot)] == 0))

    def test_state_weighting_sign_and_abs_gap(self):
        rows, _, _ = compare_predictions(
            ["a", "a", "b"], [0, 0, 0], [1, 1, 0],
            [.5, .5, .5], [.75, .75, .25], replicates=40)
        row = rows[0]
        self.assertAlmostEqual(row["delta_log_loss"], np.log(.5 / .75))
        self.assertAlmostEqual(row["delta_brier"], .0625 - .25)
        self.assertAlmostEqual(row["mean_abs_delta_pp"], 25)
        self.assertAlmostEqual(row["mean_delta_pp"], 25 / 3)
        self.assertEqual((row["matches"], row["states"]), (2, 3))

    def test_bootstrap_keeps_each_match_and_phase_together(self):
        args = (["a", "a", "b", "b"], [0, 1, 0, 1], [1, 1, 0, 0],
                [.4, .4, .3, .3], [.8, .8, .4, .4])
        _, boot, _ = compare_predictions(*args, replicates=100)
        np.testing.assert_allclose(boot[:, 1], boot[:, 2])
        _, repeated, _ = compare_predictions(*args, replicates=100)
        np.testing.assert_equal(boot, repeated)

    def test_invalid_inputs_are_rejected(self):
        for p in ([.5], [.5, float("nan")], [-.1, .8]):
            with self.assertRaises(ValueError):
                compare_predictions(["a", "b"], [0, 1], [1, 0], [.5, .5], p)
        with self.assertRaises(ValueError):
            compare_predictions(["a", "a"], [0, 1], [1, 0], [.5, .5], [.6, .4])

    def test_exported_phase_totals_reconcile_with_original_evaluation(self):
        for fmt in ("t20", "oneday"):
            result = json.loads((ROOT / f"results/phase_comparison_{fmt}.json").read_text())
            original = json.loads((ROOT / f"results/evaluation_{fmt}.json").read_text())
            all_row, *phases = result["rows"]
            self.assertEqual(sum(r["states"] for r in phases), all_row["states"])
            self.assertAlmostEqual(all_row["delta_log_loss"], original["bootstrap"]["difference"], places=12)
            for bound in ("lo", "hi"):
                self.assertAlmostEqual(all_row["delta_log_loss_" + bound], original["bootstrap"][bound], places=12)
            for row in result["rows"]:
                for m in ("m2", "m3"):
                    ref = next(r for r in original["table"] if r["split"] == "test" and
                               r["phase"] == row["phase"] and r["model"] == m)
                    self.assertEqual((row["matches"], row["states"]), (ref["matches"], ref["states"]))
                    self.assertAlmostEqual(row[m + "_log_loss"], ref["log_loss"], places=12)


if __name__ == "__main__":
    unittest.main()
