import base64
import itertools

import numpy as np
import pandas as pd

from .settings import PHASES, ROOT, SEED, read_json, save_json


def compare_predictions(ids, phases, outcomes, context, players, replicates=1000):
    ids, phases, outcomes, context, players = map(
        np.asarray, (ids, phases, outcomes, context, players)
    )
    if not len(ids) or len({len(a) for a in (ids, phases, outcomes, context, players)}) != 1:
        raise ValueError("Predictions, outcomes, phases and match IDs must align.")
    if not np.isin(phases, [0, 1, 2]).all() or not np.isin(outcomes, [0, 1]).all():
        raise ValueError("Invalid phase or binary outcome.")
    if replicates < 2:
        raise ValueError("At least two bootstrap replicates are required.")
    for p in (context, players):
        if not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
            raise ValueError("Probabilities must be finite and between zero and one.")
    matches, codes = np.unique(ids, return_inverse=True)
    wins = np.bincount(codes, weights=outcomes)
    sizes = np.bincount(codes)
    if np.any((wins != 0) & (wins != sizes)):
        raise ValueError("A match must have one outcome.")
    p2, p3 = (np.clip(p.astype(float), 1e-6, 1 - 1e-6) for p in (context, players))
    l2, l3 = (-np.where(outcomes, np.log(p), np.log1p(-p)) for p in (p2, p3))
    b2, b3 = (np.square(p.astype(float) - outcomes) for p in (context, players))
    values = np.column_stack((l2, l3, b2, b3,
                              100 * np.abs(players.astype(float) - context),
                              100 * (players.astype(float) - context)))
    counts = np.zeros((4, len(matches)))
    sums = np.zeros((4, len(matches), values.shape[1]))
    for k, phase in enumerate((-1, 0, 1, 2)):
        take = np.ones(len(ids), dtype=bool) if phase == -1 else phases == phase
        counts[k] = np.bincount(codes[take], minlength=len(matches))
        for j in range(values.shape[1]):
            sums[k, :, j] = np.bincount(codes[take], weights=values[take, j], minlength=len(matches))
    rng = np.random.default_rng(SEED)
    boot = np.full((replicates, 4, 3), np.nan)
    for i in range(replicates):
        draw = rng.integers(len(matches), size=len(matches))
        den = counts[:, draw].sum(axis=1)
        means = np.divide(sums[:, draw].sum(axis=1), den[:, None],
                          out=np.full((4, values.shape[1]), np.nan), where=den[:, None] > 0)
        boot[i] = np.column_stack((means[:, 1] - means[:, 0], means[:, 3] - means[:, 2], means[:, 4]))
    rows = []
    for k, name in enumerate(("All", *PHASES)):
        n = counts[k].sum()
        if not n:
            continue
        avg = sums[k].sum(axis=0) / n
        row = dict(phase=name, states=int(n), matches=int((counts[k] > 0).sum()),
                   m2_log_loss=float(avg[0]), m3_log_loss=float(avg[1]),
                   delta_log_loss=float(avg[1] - avg[0]),
                   m2_brier=float(avg[2]), m3_brier=float(avg[3]),
                   delta_brier=float(avg[3] - avg[2]),
                   mean_abs_delta_pp=float(avg[4]), mean_delta_pp=float(avg[5]))
        for j, metric in enumerate(("delta_log_loss", "delta_brier", "mean_abs_delta_pp")):
            valid = boot[:, k, j][np.isfinite(boot[:, k, j])]
            row[metric + "_lo"], row[metric + "_hi"] = map(float, np.quantile(valid, [0.025, 0.975]))
            row[metric + "_replicates"] = int(len(valid))
        rows.append(row)
    contrasts = []
    for a, b in itertools.combinations(range(1, 4), 2):
        r = boot[:, a, 0] - boot[:, b, 0]
        valid = r[np.isfinite(r)]
        if len(valid):
            lo, hi = np.quantile(valid, [0.025, 0.975])
            contrasts.append(dict(first=PHASES[a - 1], second=PHASES[b - 1],
                                  lo=float(lo), hi=float(hi), replicates=len(valid)))
    return rows, boot, contrasts


def write_phase_comparison(fmt, refresh_curves=True):
    base = ROOT / "data/processed"
    frame = pd.read_parquet(base / f"{fmt.key}.parquet", columns=["id", "phase", "terminal"])
    meta = pd.DataFrame(read_json(base / f"meta_{fmt.key}.json")).set_index("id")
    p2, p3 = (np.load(base / f"{fmt.key}_{m}.npy") for m in ("m2", "m3"))
    if len(frame) != len(p2) or len(frame) != len(p3):
        raise ValueError("Saved forecast arrays do not match the state table.")
    selected = frame.id.map(meta.split).eq("test") & ~frame.terminal
    y = frame.id.map(meta.won).to_numpy()
    rows, boot, contrasts = compare_predictions(
        frame.loc[selected, "id"].to_numpy(), frame.loc[selected, "phase"].to_numpy(),
        y[selected], p2[selected], p3[selected]
    )
    bounds = [(1, fmt.first), (fmt.first + 1, fmt.second), (fmt.second + 1, fmt.overs)]
    for row in rows:
        if row["phase"] != "All":
            a, b = bounds[PHASES.index(row["phase"])]
            row["overs"] = f"{a}–{b}"
    result = dict(format=fmt.key, rows=rows, contrasts=contrasts, replicates=1000, seed=SEED,
                  comparison="M3 minus M2", weighting="Nonterminal state weighted; opening states included",
                  bootstrap="Paired whole-match resampling across all phases; percentile 95% intervals",
                  scope="2023–2026 evaluation split, through 2026-11-03",
                  limitations=[
                      "Exploratory analysis of an evaluation set previously used to diagnose state artifacts.",
                      "Later phases contain only chases still in progress; phase populations differ.",
                      "M3 adds historical profiles, limited-history indicators and current-innings batter experience.",
                      "Intervals condition on fitted models; phase and pairwise intervals are pointwise, not simultaneous.",
                      "A probability gap measures disagreement, not predictive improvement or a causal effect."
                  ])
    save_json(ROOT / f"results/phase_comparison_{fmt.key}.json", result)
    save_json(ROOT / f"docs/data/phase_comparison_{fmt.key}.json", result)
    pd.DataFrame(rows).to_csv(ROOT / f"results/phase_comparison_{fmt.key}.csv", index=False)
    pd.DataFrame(boot[:, :, 0], columns=["All", *PHASES]).to_csv(
        ROOT / f"results/phase_bootstrap_{fmt.key}.csv", index=False)
    if refresh_curves:
        for mid, indices in frame.groupby("id", sort=False).indices.items():
            path = ROOT / "docs/data/matches" / mid[-2:] / f"{mid}.json"
            raw = read_json(path)
            for key, values in (("p2", p2), ("p3", p3)):
                raw[key] = base64.b64encode(np.rint(values[indices] * 1000).astype("<u2").tobytes()).decode("ascii")
            save_json(path, raw)
    print(fmt.key, "phase comparison and model curves saved", flush=True)
    return result
