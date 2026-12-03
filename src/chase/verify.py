import base64

from .settings import ROOT, read_json


def verify():
    data = ROOT / "docs/data"
    metric = read_json(data / "metrics.json")
    expected_case = {
        "t20": ("1415755", 169, 8, 120),
        "oneday": ("1384439", 241, 4, 258),
    }
    total = 0
    for fmt, limit in [("t20", 120), ("oneday", 300)]:
        index = read_json(data / f"index_{fmt}.json")
        keys = index["columns"]
        ids = set()
        seen = {}
        counts = {"train": 0, "validation": 0, "test": 0}
        for row in index["matches"]:
            m = dict(zip(keys, row))
            mid = m["id"]
            assert mid not in ids
            ids.add(mid)
            raw = read_json(data / "matches" / mid[-2:] / (mid + ".json"))
            assert raw["id"] == mid and raw["format"] == fmt

            def unpack(k):
                return base64.b64decode(raw[k], validate=True)

            legal = unpack("legal")
            sc = unpack("score")
            wk = unpack("wickets")
            pp = unpack("p")
            n = len(legal)
            assert n > 1 and len(pp) == 2 * n and len(wk) == n and len(sc) == n
            assert all(
                len(unpack(k)) == n * (2 if k in raw["wide"] else 1)
                for k in ("event", "r1", "r2", "b1", "b2", "a", "b", "bow", "bat")
            )
            assert legal[0] == 0 and wk[0] == 10
            assert all(unpack(k)[0] > 0 for k in ("a", "b", "bow"))
            assert all(unpack(k)[0] == 0 for k in ("r1", "r2", "b1", "b2"))
            assert all(all(v > 0 for v in unpack(k)[:-1]) for k in ("a", "b", "bow"))
            assert all(
                int.from_bytes(pp[j : j + 2], "little") <= 1000
                for j in range(0, len(pp), 2)
            )
            if m["split"] == "test":
                assert len(m["pressure_masks"]) == 3
                for phase in range(3):
                    low, close, high = [group[phase] for group in m["pressure_masks"]]
                    assert low | close | high == m["mask"][phase]
            p_end = int.from_bytes(pp[-2:], "little")
            for key in ("p2", "p3"):
                curve = unpack(key)
                assert len(curve) == 2 * n
                assert all(int.from_bytes(curve[j:j + 2], "little") <= 1000
                           for j in range(0, len(curve), 2))
                assert int.from_bytes(curve[-2:], "little") == 1000 * m["won"]
            chosen_key = "p2" if metric["formats"][fmt]["chosen"] == "m2" else "p3"
            assert unpack(chosen_key) == pp
            runs, balls = sum(sc), sum(legal)
            assert 0 <= balls <= limit and min(wk) >= 0 and max(wk) <= 10
            assert p_end == 1000 * m["won"] and (runs >= m["target"]) == bool(m["won"])
            assert runs >= m["target"] or wk[-1] == 0 or balls == limit
            counts[m["split"]] += 1
            if mid == expected_case[fmt][0]:
                seen[mid] = (runs, 10 - wk[-1], balls)
        cohort = metric["formats"][fmt]["cohort"]
        assert len(ids) == cohort["kept"] and counts == cohort["splits"]
        ref = expected_case[fmt]
        if ref[0] in ids:
            assert seen[ref[0]] == ref[1:]
        h = read_json(data / f"heatmap_{fmt}.json")
        assert h["max_balls"] == limit
        for w, encoded in enumerate(h["grids"]):
            data16 = base64.b64decode(encoded)
            grid = [
                int.from_bytes(data16[j : j + 2], "little")
                for j in range(0, len(data16), 2)
            ]
            assert len(grid) == h["nb"] * h["nr"] and all(0 <= x <= 1000 for x in grid)
            assert all(v == 1000 for v in grid[: h["nb"]])
            assert all(grid[i * h["nb"]] == 0 for i in range(1, h["nr"]))
            if w == 0:
                assert all(v == 0 for v in grid[h["nb"] :])
        events = read_json(data / f"turning_points_{fmt}.json")["stats"]
        for row in events:
            if row["band"] == "all":
                strata = [
                    s
                    for s in events
                    if s["event"] == row["event"]
                    and s["phase"] == row["phase"]
                    and s["band"] != "all"
                ]
                assert row["count"] == sum(s["count"] for s in strata)
            if row["event"] in ("Wicket", "Big over", "Dot-ball sequence"):
                assert row["lo"] <= row["hi"]
        ev = metric["formats"][fmt]
        cal = read_json(data / f"calibration_{fmt}.json")
        for r in ev["rows"]:
            if r["phase"] == "All" and r["model"] in cal:
                assert sum(x["count"] for x in cal[r["model"]]) == r["states"]
        assert ev["bootstrap"]["matches"] == counts["test"]
        phase_data = read_json(data / f"phase_comparison_{fmt}.json")
        phases = phase_data["rows"]
        assert len(phases) == 4 and phases[0]["phase"] == "All"
        assert sum(r["states"] for r in phases[1:]) == phases[0]["states"]
        assert phases[0]["matches"] == counts["test"]
        assert abs(phases[0]["delta_log_loss"] - ev["bootstrap"]["difference"]) < 1e-10
        for row in phases:
            assert 0 < row["matches"] <= counts["test"]
            for key in ("delta_log_loss", "delta_brier", "mean_abs_delta_pp"):
                assert row[key + "_lo"] <= row[key + "_hi"]
                assert row[key + "_replicates"] == phase_data["replicates"]
        print(
            fmt,
            len(ids),
            "trajectories checked; grid boundaries and evaluation counts passed.",
            flush=True,
        )
        total += len(ids)
    return total
