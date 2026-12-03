import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from chase.settings import FORMATS
from chase.parse import History, is_legal, dismissals, event_code, states, eligibility
from chase.export import spans
import numpy as np


def delivery(bat=0, extras=None, wickets=None):
    e = extras or {}
    return dict(
        batter="A",
        non_striker="B",
        bowler="X",
        runs=dict(batter=bat, extras=sum(e.values()), total=bat + sum(e.values())),
        extras=e,
        wickets=wickets or [],
    )


def match(ds):
    return {
        "info": {
            "registry": {"people": {"A": "aa", "B": "bb", "X": "xx"}},
            "teams": ["U", "V"],
            "overs": 20,
            "outcome": {"winner": "V", "by": {"wickets": 10}},
        },
        "innings": [
            {"team": "U", "overs": [{"over": 0, "deliveries": [delivery(4)]}]},
            {
                "team": "V",
                "target": {"overs": 20, "runs": 5},
                "overs": [{"over": 0, "deliveries": ds}],
            },
        ],
    }


class ScoreTests(unittest.TestCase):
    def test_extras(self):
        self.assertFalse(is_legal(delivery(extras={"wides": 1})))
        self.assertFalse(is_legal(delivery(extras={"noballs": 1})))
        self.assertTrue(is_legal(delivery(extras={"legbyes": 1})))
        d = delivery(4)
        d["runs"]["non_boundary"] = True
        self.assertNotEqual(event_code(d), 3)

    def test_retirements(self):
        for kind, n in [
            ("retired hurt", 0),
            ("retired not out", 0),
            ("retired out", 1),
        ]:
            self.assertEqual(
                len(dismissals(delivery(wickets=[{"player_out": "A", "kind": kind}]))),
                n,
            )

    def test_illegal_winning_delivery(self):
        from chase.parse import COLUMNS

        m = match(
            [
                delivery(extras={"wides": 1}),
                delivery(2, {"noballs": 1}),
                delivery(extras={"wides": 1}),
            ]
        )
        rows, err = states(m, FORMATS["t20"], 5, History())
        self.assertEqual(err, "")
        final = dict(zip(COLUMNS, rows[-1]))
        self.assertEqual(
            (final["score"], final["legal"], final["b1"], final["terminal"]),
            (5, 0, 1, True),
        )

    def test_missing_target_and_rain(self):
        m = match([delivery(6)])
        del m["innings"][1]["target"]
        self.assertEqual(
            eligibility(m, FORMATS["t20"])[1], "missing_or_ambiguous_target"
        )
        m["info"]["outcome"]["method"] = "D/L"
        self.assertEqual(eligibility(m, FORMATS["t20"])[1], "adjusted_or_other_method")

    def test_same_day_and_reserve_day(self):
        h = History()
        m = match([delivery(6)])
        h.schedule("2022-01-03", "001", m)
        for date in ["2022-01-02", "2022-01-03"]:
            h.advance(date)
            self.assertEqual(h.teams["V"], 1500)
            self.assertNotIn("aa", h.player)
        h.advance("2022-01-04")
        self.assertGreater(h.teams["V"], 1500)
        self.assertEqual(h.player["aa"][1], 2)
        self.assertEqual(h.profiles(["new"])["new"][2], 1)

    def test_span_and_finish(self):
        legal = np.array([0, 1, 2, 3, 3, 4, 5, 6, 7])
        event = np.array([0, 1, 1, 1, 6, 2, 5, 3, 3])
        over = np.array([0] * 8 + [1])
        score = np.array([0, 0, 0, 0, 1, 3, 3, 7, 11])
        p = np.array([0.5, 0.48, 0.46, 0.44, 0.45, 0.5, 0.2, 0.6, 1])
        got = list(spans(legal, over, score, event, [0] * 9, p))
        dot = next(r for r in got if r[0] == "Dot-ball sequence")
        self.assertAlmostEqual(dot[4], -6)
        self.assertEqual(dot[2:4], (1, 3))
        self.assertEqual(sum(r[0] == "Finishing ball" for r in got), 1)
        self.assertTrue(all(r[3] != 8 for r in got if r[0] != "Finishing ball"))
        firsttri = next(r for r in got if r[0] == "Three-ball sequence")
        self.assertEqual(firsttri[-1], "Dot / Dot / Dot")

    def test_phase_boundaries(self):
        self.assertEqual(
            [FORMATS["t20"].phase(x) for x in (35, 36, 89, 90)], [0, 1, 1, 2]
        )
        self.assertEqual(
            [FORMATS["oneday"].phase(x) for x in (59, 60, 239, 240)], [0, 1, 1, 2]
        )


if __name__ == "__main__":
    unittest.main()
