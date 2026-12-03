import base64
import itertools
from collections import defaultdict, deque

import joblib
import numpy as np
import pandas as pd

from .model import baseline_inputs, forecast
from .pressure import BANDS, HEADLINES, band, match_weights, median_interval
from .settings import EVENTS, PHASES, ROOT, read_json, save_json

KINDS = [
    "Wicket",
    "Six",
    "Four",
    "Dot",
    "Runs",
    "Extras",
    "Other",
    "Finishing ball",
    "Whole over",
    "Big over",
    "Dot-ball sequence",
    "Three-ball sequence",
]
CONTESTS = {"t20": "1415755", "oneday": "1384439"}


def encode(values, dtype="u1"):
    arr = np.asarray(values)
    if arr.size and (arr.min() < 0 or arr.max() > np.iinfo(dtype).max):
        raise ValueError(f"Cannot pack {arr.min()} to {arr.max()} as {dtype}")
    return base64.b64encode(arr.astype(dtype).tobytes()).decode("ascii")


def spans(legal, over, score, event, ph, p):
    n = len(p)
    delta = np.diff(p, prepend=p[0]) * 100
    for i in range(1, n):
        k = "Finishing ball" if i == n - 1 else EVENTS[event[i]]
        yield k, int(ph[i]), i, i, float(delta[i]), ""
    for _, items in itertools.groupby(range(1, n), key=lambda i: over[i]):
        ids = list(items)
        a, b = ids[0], ids[-1]
        if b == n - 1 or legal[b] - legal[a - 1] != 6:
            continue
        val = float(100 * (p[b] - p[a - 1]))
        yield "Whole over", int(ph[b]), a, b, val, ""
        if score[b] - score[a - 1] >= 12:
            yield "Big over", int(ph[b]), a, b, val, ""
    run = []
    for i in range(1, n + 1):
        if i < n and event[i] == 1:
            run.append(i)
        else:
            if len(run) >= 3 and run[-1] != n - 1:
                a, b = run[0], run[-1]
                yield (
                    "Dot-ball sequence",
                    int(ph[b]),
                    a,
                    b,
                    float(100 * (p[b] - p[a - 1])),
                    "",
                )
            run = []
    tri = deque(maxlen=3)
    for i in range(1, n - 1):
        if legal[i] == legal[i - 1]:
            continue
        tri.append(i)
        if len(tri) == 3:
            a, _, b = tri
            name = " / ".join(EVENTS[event[j]] for j in tri)
            yield (
                "Three-ball sequence",
                int(ph[b]),
                a,
                b,
                float(100 * (p[b] - p[a - 1])),
                name,
            )


def describe(vals):
    q = np.quantile(vals, [0.25, 0.5, 0.75])
    return dict(
        count=len(vals),
        q1=round(float(q[0]), 4),
        median=round(float(q[1]), 4),
        q3=round(float(q[2]), 4),
        p90abs=round(float(np.quantile(np.abs(vals), 0.9)), 4),
        p90=round(float(np.quantile(vals, 0.9)), 4),
    )


def heatmap(fmt):
    run_step, ball_step, max_runs = (1, 1, 250) if fmt.key == "t20" else (3, 6, 450)
    nn, bb = np.meshgrid(
        np.arange(0, max_runs + 1, run_step),
        np.arange(0, fmt.balls + 1, ball_step),
        indexing="ij",
    )
    n, b = nn.flatten(), bb.flatten()
    model, cal = joblib.load(ROOT / f"results/{fmt.key}_m1.joblib")
    grids = []
    for wickets in range(11):
        p = forecast(model, baseline_inputs(n, b, np.full(len(b), wickets)), cal)
        p[(b == 0) | (wickets == 0)] = 0
        p[n == 0] = 1
        grids.append(encode(np.rint(p * 1000), "<u2"))
    return dict(
        runs_step=run_step,
        balls_step=ball_step,
        max_runs=max_runs,
        max_balls=fmt.balls,
        nr=len(nn),
        nb=nn.shape[1],
        grids=grids,
    )


def export_format(fmt):
    base = ROOT / "data/processed"
    out = ROOT / "docs/data"
    res = ROOT / "results"
    info = read_json(res / f"evaluation_{fmt.key}.json")
    winner = info["chosen"]
    frame = pd.read_parquet(base / f"{fmt.key}.parquet")
    frame["p"] = np.load(base / f"{fmt.key}_{winner}.npy")
    for key in ("m2", "m3"):
        frame[key] = np.load(base / f"{fmt.key}_{key}.npy")
    names = read_json(base / f"names_{fmt.key}.json")
    metadata = {m["id"]: m for m in read_json(base / f"meta_{fmt.key}.json")}
    acc = defaultdict(list)
    clusters = defaultdict(list)
    match_index = {
        mid: i
        for i, mid in enumerate(
            m["id"] for m in metadata.values() if m["split"] == "test"
        )
    }
    weights = match_weights(len(match_index))
    tactics = defaultdict(list)
    index = []
    sums = np.zeros((2, fmt.balls + 1))
    n_out = np.zeros(2, dtype=int)
    presets = {}
    eda = defaultdict(lambda: np.zeros(4, dtype=np.int64))
    statuses = defaultdict(lambda: [0, 0])
    sitefiles = 0
    for mid, g in frame.groupby("id", sort=False):
        m = metadata[mid]
        p = g.p.to_numpy()
        legal = g.legal.to_numpy()
        score = g.score.to_numpy()
        wk = g.wickets.to_numpy()
        event = g.event.to_numpy()
        ph = g.phase.to_numpy()
        over = g.over.to_numpy()
        delta = np.diff(p, prepend=p[0])
        if not (
            bool(m["won"]) == (g.runs_needed.iloc[-1] <= 0)
            and g.terminal.sum() == 1
            and g.terminal.iloc[-1]
        ):
            raise ValueError("Unverified chase " + mid)
        mask = [0] * 3
        pressure_masks = [[0] * 3 for _ in BANDS]
        for k, phase, a, b, val, pattern in spans(legal, over, score, event, ph, p):
            mask[phase] |= 1 << KINDS.index(k)
            if m["split"] == "test":
                level = band(p[a - 1])
                pressure_masks[level][phase] |= 1 << KINDS.index(k)
                for group in ("all", BANDS[level]):
                    acc[k, phase, group].append(val)
                    if k in HEADLINES:
                        clusters[k, phase, group].append(match_index[mid])
                if pattern:
                    tactics[phase, pattern].append(val)
        targets = (*g.striker.to_numpy(), *g.partner.to_numpy(), *g.bowler.to_numpy())
        players = ["", *sorted(set(targets) - {""})]
        codes = {who: i for i, who in enumerate(players)}

        def playercode(col):
            return encode([codes[who] for who in g[col]])

        events = dict()
        for j, k, x, who in zip(g.idx, g.wicket_kind, g.extras, g.player_out):
            if k or x:
                events[int(j)] = [k, x, who] if who else [k, x]
        transitions = np.where(np.diff(over, prepend=-1) != 0)[0].tolist()
        starts = [[int(i), int(over[i])] for i in transitions if i > 0]
        payload = dict(
            id=mid,
            format=fmt.key,
            players=[names.get(k, k) for k in players],
            p=encode(np.rint(p * 1000), "<u2"),
            p2=encode(np.rint(g.m2.to_numpy() * 1000), "<u2"),
            p3=encode(np.rint(g.m3.to_numpy() * 1000), "<u2"),
            score=encode(np.diff(score, prepend=0)),
            wickets=encode(wk),
            legal=encode(np.diff(legal, prepend=0)),
            event=encode(event),
            a=playercode("striker"),
            b=playercode("partner"),
            bow=playercode("bowler"),
            wide=[k for k in ("r1", "b1", "r2", "b2") if g[k].max() > 255],
            **{
                k: encode(g[k], "<u2" if g[k].max() > 255 else "u1")
                for k in ("r1", "b1", "r2", "b2")
            },
            bat=encode(g.bat_runs),
            overs=starts,
            detail=events,
        )
        path = out / "matches" / mid[-2:] / f"{mid}.json"
        save_json(path, payload)
        sitefiles += path.stat().st_size
        index.append(
            [
                mid,
                m["date"],
                m["chase"],
                m["defend"],
                m["competition"],
                m["venue"],
                m["target"],
                m["won"],
                m["split"],
                m["status"],
                mask,
                m["season"],
                pressure_masks if m["split"] == "test" else [],
            ]
        )
        y = m["won"]
        status = statuses[(m["status"], m["split"])]
        status[0] += 1
        status[1] += y
        for h in range(3):
            sel = (ph == h) & (g.idx.to_numpy() > 0)
            eda[(int(m["date"][:4]), h)] += np.array(
                [
                    g.team_runs.to_numpy()[sel].sum(),
                    np.diff(legal, prepend=0)[sel].sum(),
                    np.sum(event[sel] == 1),
                    np.sum(-np.diff(wk, prepend=10)[sel]),
                ],
                dtype=np.int64,
            )
        if m["split"] == "test":
            ls = np.searchsorted(legal, np.arange(fmt.balls + 1), side="right") - 1
            sums[y] += p[ls]
            n_out[y] += 1
            if mid == CONTESTS[fmt.key]:
                presets["World Cup final"] = mid
            if (
                "Close win" not in presets
                and y
                and legal[-1] >= fmt.balls - 1
                and score[-2] < m["target"]
                and wk[-1] <= 4
            ):
                presets["Close win"] = mid
            if "Collapse" not in presets and not y and p.max() >= 0.86 and wk[-1] <= 2:
                presets["Collapse"] = mid
            if (
                "Comfortable win" not in presets
                and y
                and wk[-1] >= 8
                and legal[-1] <= 0.74 * fmt.balls
            ):
                presets["Comfortable win"] = mid
    aggregate = []
    for (event, phase, group), vals in acc.items():
        row = dict(event=event, phase=PHASES[phase], band=group, **describe(vals))
        if event in HEADLINES:
            row["lo"], row["hi"] = median_interval(
                vals, clusters[event, phase, group], weights
            )
        aggregate.append(row)
    patterns = [
        dict(phase=PHASES[h], pattern=k, **describe(vals))
        for (h, k), vals in tactics.items()
    ]
    patterns.sort(key=lambda m: -m["count"])
    eda_rows = [
        dict(
            year=y,
            phase=PHASES[h],
            runs=int(v[0]),
            balls=int(v[1]),
            dots=int(v[2]),
            wickets=int(v[3]),
            runs_per_over=6 * v[0] / max(1, v[1]),
            dots_per_100=100 * v[2] / max(1, v[1]),
        )
        for (y, h), v in eda.items()
    ]
    pd.DataFrame(eda_rows).to_csv(res / f"eda_{fmt.key}.csv", index=False)
    pd.DataFrame(
        [
            dict(status=k, split=s, chases=v[0], wins=v[1])
            for (k, s), v in statuses.items()
        ]
    ).to_csv(res / f"subgroups_{fmt.key}.csv", index=False)
    table = pd.DataFrame(aggregate)
    table[table.band.eq("all")].to_csv(
        res / f"turning_points_{fmt.key}.csv", index=False
    )
    table[table.band.ne("all")].to_csv(res / f"pressure_{fmt.key}.csv", index=False)
    pd.DataFrame(patterns).to_csv(
        res / f"three_ball_patterns_{fmt.key}.csv", index=False
    )
    save_json(
        out / f"turning_points_{fmt.key}.json",
        {"events": KINDS, "stats": aggregate, "patterns": patterns[:25]},
    )
    save_json(
        out / f"index_{fmt.key}.json",
        {
            "columns": [
                "id",
                "date",
                "chase",
                "defend",
                "competition",
                "venue",
                "target",
                "won",
                "split",
                "status",
                "mask",
                "season",
                "pressure_masks",
            ],
            "matches": sorted(index, key=lambda r: (r[1], r[0]), reverse=True),
            "presets": presets,
        },
    )
    save_json(out / f"heatmap_{fmt.key}.json", heatmap(fmt))
    save_json(out / f"calibration_{fmt.key}.json", info["calibration"]["test"])
    save_json(
        out / f"compare_{fmt.key}.json",
        {
            "balls": fmt.balls,
            "matches": n_out.tolist(),
            "curves": [
                np.around(v / max(1, n), 5).tolist() for v, n in zip(sums, n_out)
            ],
        },
    )
    from .phase_comparison import write_phase_comparison

    write_phase_comparison(fmt, refresh_curves=False)
    print(
        fmt.key,
        "exported",
        len(index),
        "chases,",
        round(sitefiles / 1e6, 1),
        "MB decoded JSON",
        flush=True,
    )


def summary():
    src = read_json(ROOT / "results/source.json")
    metrics = {}
    for fmt in ("t20", "oneday"):
        p = ROOT / f"results/evaluation_{fmt}.json"
        if not p.exists() or not (ROOT / f"docs/data/index_{fmt}.json").exists():
            continue
        v = read_json(p)
        metrics[fmt] = {
            "rows": [r for r in v["table"] if r["split"] == "test"],
            "bootstrap": v["bootstrap"],
            "chosen": v["chosen"],
            "cohort": read_json(ROOT / f"results/cohort_{fmt}.json"),
        }
    save_json(
        ROOT / "docs/data/metrics.json", dict(cutoff=src["cutoff"], formats=metrics)
    )
