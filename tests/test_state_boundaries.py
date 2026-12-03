import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from chase.parse import COLUMNS, History, states
from chase.pressure import band, median_interval
from chase.settings import FORMATS
from test_cricket import delivery, match


class BoundaryTests(unittest.TestCase):
    def extract(self, dismissal, leaving, next_pair, next_runs=6, over_change=False):
        opening = delivery(wickets=[{"player_out": leaving, "kind": dismissal}])
        end = dict(
            delivery(next_runs),
            batter=next_pair[0],
            non_striker=next_pair[1],
            bowler="Y",
        )
        m = match([opening, end])
        if over_change:
            m["innings"][1]["overs"] = [
                {"over": 0, "deliveries": [delivery()] * 5 + [opening]},
                {"over": 1, "deliveries": [end]},
            ]
        m["info"]["registry"]["people"].update(C="cc", Y="yy")
        m["info"]["outcome"]["by"]["wickets"] = 10 if dismissal == "retired hurt" else 9
        rows, error = states(m, FORMATS["t20"], 5, History())
        self.assertEqual(error, "")
        return [dict(zip(COLUMNS, r)) for r in rows]

    def test_opening_identity_and_wicket_context(self):
        rows = self.extract("caught", "A", ("B", "C"), over_change=True)
        opening, wicket = rows[0], rows[-2]
        self.assertEqual(
            [opening[k] for k in ("striker", "partner", "bowler")], ["aa", "bb", "xx"]
        )
        self.assertEqual(
            [opening[k] for k in ("score", "b1", "b2", "r1", "r2")], [0] * 5
        )
        self.assertEqual(
            [wicket[k] for k in ("striker", "partner", "bowler")], ["bb", "cc", "xx"]
        )
        self.assertEqual((wicket["b2"], wicket["r2"], wicket["score"]), (0, 0, 0))

    def test_nonstriker_runout_and_retirement(self):
        for kind in ("run out", "retired hurt"):
            with self.subTest(kind=kind):
                wicket = self.extract(kind, "B", ("C", "A"))[1]
                self.assertEqual((wicket["striker"], wicket["partner"]), ("cc", "aa"))
                self.assertEqual((wicket["b1"], wicket["b2"]), (0, 1))
                self.assertEqual(wicket["wickets"], 10 if kind == "retired hurt" else 9)

    def test_next_scores_do_not_change_prior_state(self):
        self.assertEqual(
            self.extract("bowled", "A", ("C", "B"), 6)[:-1],
            self.extract("bowled", "A", ("C", "B"), 5)[:-1],
        )

    def test_clustered_median_even_and_odd(self):
        values, matches = [1, 2, 4, 10], [1, 1, 0, 2]
        for weights in ([[1, 1, 1]], [[2, 0, 1]], [[1, 2, 0]]):
            w = np.array(weights)
            expected = np.median(np.repeat(values, w[0][matches]))
            self.assertEqual(median_interval(values, matches, w), [expected, expected])
        self.assertEqual(
            [band(x) for x in (0, 0.299, 0.3, 0.7, 0.701, 1)], [0, 0, 1, 1, 2, 2]
        )


if __name__ == "__main__":
    unittest.main()
