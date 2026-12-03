import itertools

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .settings import SEED, ROOT, PHASES, read_json, save_json

BASIC = ["runs_needed", "balls_left", "wickets", "required_rate"]
CONTEXT = BASIC + [
    "current_rate",
    "recent_rate",
    "recent_wickets",
    "target",
    "year",
    "elo",
]
PLAYERS = [
    "sr_hi",
    "sr_lo",
    "avg_hi",
    "avg_lo",
    "set_balls",
    "limited_bat",
    "bowl_econ",
    "bowl_bpw",
    "limited_bowl",
]
GRID = list(itertools.product((0.03, 0.06, 0.1), (15, 31, 63), (100, 400)))
EPS = 1e-6


def logloss(y, p):
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    return float(np.mean(-np.where(y, np.log(p), np.log1p(-p))))


def baseline_inputs(needed, left, wickets):
    n, b, w = (np.asarray(v, dtype=float) for v in (needed, left, wickets))
    rr = np.maximum(n, 0) * 6 / np.maximum(b, 1)
    return np.column_stack((n, b, w, np.log1p(rr), np.log1p(b), w * b))


def matrix(frame, key):
    if key == "m1":
        return baseline_inputs(frame.runs_needed, frame.balls_left, frame.wickets)
    return frame[CONTEXT + (PLAYERS if key == "m3" else [])].to_numpy(dtype=np.float32)


class Platt:
    def fit(self, p, y):
        self.estimator = LogisticRegression(C=1e4, max_iter=400, random_state=SEED)
        self.estimator.fit(self.logits(p), y)
        return self

    @staticmethod
    def logits(p):
        clipped = np.clip(p, EPS, 1 - EPS)
        return (np.log(clipped) - np.log1p(-clipped)).reshape(-1, 1)

    def predict(self, p):
        return self.estimator.predict_proba(self.logits(p))[:, 1]


def fit_calibrator(method, p, y):
    if method == "raw":
        return None
    if method == "platt":
        return Platt().fit(p, y)
    return IsotonicRegression(out_of_bounds="clip").fit(p, y)


def calibrate(p, cal):
    if cal is None:
        return np.clip(p, EPS, 1 - EPS)
    return np.clip(cal.predict(p), 0.002, 0.998)


def forecast(model, X, cal=None):
    return calibrate(model.predict_proba(X)[:, 1], cal)


def design(fmt):
    cols = [
        "id",
        "idx",
        "legal",
        "runs_needed",
        "balls_left",
        "wickets",
        "score",
        "phase",
        "terminal",
        "recent_runs",
        "recent_wickets",
        *PLAYERS,
    ]
    base = ROOT / "data/processed"
    s = pd.read_parquet(base / f"{fmt.key}.parquet", columns=cols)
    meta = pd.DataFrame(read_json(base / f"meta_{fmt.key}.json")).set_index("id")
    for c in ["date", "split", "target", "won", "elo"]:
        s[c] = s.id.map(meta[c])
    assert s["won"].notna().all() and meta.index.is_unique
    assert all(
        len(set(meta[meta.split == a].index) & set(meta[meta.split == b].index)) == 0
        for a, b in itertools.combinations(["train", "validation", "test"], 2)
    )
    s["required_rate"] = s.runs_needed.clip(lower=0) * 6 / s.balls_left.clip(lower=1)
    prior = s.target / fmt.balls
    window = fmt.window
    s["current_rate"] = 6 * (s.score + window * prior) / (s.legal + window)
    observed = s.legal.clip(upper=window)
    s["recent_rate"] = 6 * (s.recent_runs + (window - observed) * prior) / window
    s["year"] = s.date.str[:4].astype(int)
    return s, meta


def train_one(fmt, key, stride=6, threads=2):
    with threadpool_limits(limits=threads):
        _train_one(fmt, key, stride)


def _train_one(fmt, key, stride):
    frame, meta = design(fmt)
    live = ~frame.terminal
    train = frame.split.eq("train") & live
    tune = train & frame.date.ge("2021-01-01")
    inner = train & ~tune
    valid = frame.split.eq("validation") & live
    for name, mask in [
        ("inner training", inner),
        ("tuning", tune),
        ("calibration", valid),
    ]:
        if frame.loc[mask, "won"].nunique() != 2:
            raise ValueError(f"{fmt.key} {name} needs both outcomes")
    y = frame.won.to_numpy(dtype=int)
    X = matrix(frame, key)
    ranking = []
    if key == "m1":
        for c in (0.01, 0.1, 1.0, 10.0):
            model = make_pipeline(
                StandardScaler(),
                LogisticRegression(C=c, max_iter=400, random_state=SEED),
            )
            model.fit(X[inner], y[inner])
            ranking.append((logloss(y[tune], forecast(model, X[tune])), c, model))
        score, c, best = min(ranking, key=lambda t: t[0])
        grid = [dict(C=x[1], loss=x[0]) for x in ranking]
        param = {"C": c}
        best.fit(X[train], y[train])
    else:
        names = CONTEXT + (PLAYERS if key == "m3" else [])
        cons = [
            {"runs_needed": -1, "balls_left": 1, "wickets": 1, "required_rate": -1}.get(
                c, 0
            )
            for c in names
        ]
        sampled = inner & (
            ((frame.idx + frame.id.astype("int64") % stride) % stride == 0)
            | (frame.idx == 0)
        )
        xx, yy = X[sampled], y[sampled]
        xv, yv = X[tune], y[tune]
        grid = []
        for lr, leaves, mn in GRID:
            est = HistGradientBoostingClassifier(
                learning_rate=lr,
                max_leaf_nodes=leaves,
                min_samples_leaf=mn,
                max_iter=110,
                monotonic_cst=cons,
                early_stopping=True,
                n_iter_no_change=12,
                tol=0.00005,
                scoring="loss",
                random_state=SEED,
            )
            est.fit(xx, yy, X_val=xv, y_val=yv)
            vals = -np.array(est.validation_score_[1:])
            it = int(np.argmin(vals)) + 1
            grid.append(
                dict(
                    learning_rate=lr,
                    max_leaf_nodes=leaves,
                    min_samples_leaf=mn,
                    iterations=it,
                    loss=float(vals[it - 1]),
                )
            )
        winner = min(grid, key=lambda v: v["loss"])
        param = {k: v for k, v in winner.items() if k not in ("loss", "iterations")}
        param["max_iter"] = winner["iterations"]
        best = HistGradientBoostingClassifier(
            **param, monotonic_cst=cons, early_stopping=False, random_state=SEED
        )
        best.fit(X[train], y[train])
    raw_valid = forecast(best, X[valid])
    ids_valid = frame.loc[valid, "id"]
    dates = meta.loc[meta.split.eq("validation"), "date"]
    blocks = np.array_split(np.array(sorted(dates.unique())), 4)
    by_date = {date: i for i, days in enumerate(blocks) for date in days}
    fold = ids_valid.map(dates).map(by_date).to_numpy()
    yy = y[valid]
    methods = ("raw", "platt", "isotonic")
    oof = {method: np.empty_like(raw_valid) for method in methods}
    folds = []
    for i, days in enumerate(blocks):
        out = fold == i
        if len(np.unique(yy[~out])) < 2 or not out.any():
            raise ValueError(
                f"{fmt.key} lacks outcomes or observations for calibration fold {i}"
            )
        for method in methods:
            fitted = fit_calibrator(method, raw_valid[~out], yy[~out])
            oof[method][out] = calibrate(raw_valid[out], fitted)
        folds.append(
            dict(
                first=str(days[0]),
                last=str(days[-1]),
                matches=int(ids_valid[out].nunique()),
                states=int(out.sum()),
                losses={m: logloss(yy[out], oof[m][out]) for m in methods},
            )
        )
    scores = {method: logloss(yy, values) for method, values in oof.items()}
    selected = min(scores, key=scores.get)
    cal = fit_calibrator(selected, raw_valid, yy)
    res = ROOT / "results"
    work = ROOT / "data/processed"
    joblib.dump((best, cal), res / f"{fmt.key}_{key}.joblib", compress=3)
    pred = np.empty(len(frame))
    for start in range(0, len(frame), 75000):
        pred[start : start + 75000] = forecast(best, X[start : start + 75000], cal)
    pred[~live] = y[~live]
    np.save(work / f"{fmt.key}_{key}.npy", pred)
    np.save(work / f"{fmt.key}_{key}_oof.npy", oof[selected])
    pd.DataFrame(grid).to_csv(res / f"tuning_{fmt.key}_{key}.csv", index=False)
    info = dict(
        params=param,
        calibration=selected,
        selection_loss=scores[selected],
        validation_scores=scores,
        train_rows=int(train.sum()),
        tuning_stride=stride if key != "m1" else 1,
        tuning_matches=int(frame.loc[tune, "id"].nunique()),
        calibration_matches=int(ids_valid.nunique()),
        calibration_folds=folds,
    )
    save_json(res / f"fit_{fmt.key}_{key}.json", info)
    print(fmt.key, key, param, selected, flush=True)


def metrics(y, p, const):
    b = float(np.mean((p - y) ** 2))
    ref = float(np.mean((const - y) ** 2))
    return dict(
        log_loss=logloss(y, p), brier=b, brier_skill=1 - b / ref if ref else None
    )


def calibration(y, p):
    group = np.minimum((p * 10).astype(int), 9)
    return [
        dict(
            bin=i,
            count=int((group == i).sum()),
            predicted=float(np.mean(p[group == i])) if (group == i).any() else None,
            observed=float(np.mean(y[group == i])) if (group == i).any() else None,
        )
        for i in range(10)
    ]


def paired_interval(ids, yy, team, player):

    def loss_per_ball(p):
        p = np.clip(p, EPS, 1 - EPS)
        return -np.where(yy, np.log(p), np.log1p(-p))

    diff = loss_per_ball(player) - loss_per_ball(team)
    grouped = (
        pd.DataFrame({"id": ids, "delta": diff})
        .groupby("id")
        .delta.agg(["sum", "size"])
    )
    rng = np.random.default_rng(SEED)
    ds = grouped["sum"].to_numpy()
    ns = grouped["size"].to_numpy()
    reps = []
    for _ in range(1000):
        ids = rng.integers(len(ds), size=len(ds))
        reps.append(ds[ids].sum() / ns[ids].sum())
    ci = np.quantile(reps, [0.025, 0.975])
    boot = dict(
        difference=float(diff.mean()),
        bootstrap_mean=float(np.mean(reps)),
        lo=float(ci[0]),
        hi=float(ci[1]),
        replicates=1000,
        matches=len(ds),
    )
    return boot, reps


def evaluate(fmt):
    root = ROOT / "results"
    base = ROOT / "data/processed"
    frame, meta = design(fmt)
    y = frame.won.to_numpy()
    pred = {m: np.load(base / f"{fmt.key}_{m}.npy") for m in ["m1", "m2", "m3"]}
    sel = {m: read_json(root / f"fit_{fmt.key}_{m}.json") for m in pred}
    choice = min(("m2", "m3"), key=lambda m: sel[m]["selection_loss"])
    test = frame.split.eq("test") & ~frame.terminal
    valid = frame.split.eq("validation") & ~frame.terminal
    const = float(meta.loc[meta.split.eq("train"), "won"].mean())
    table = []
    reliability = {}
    for name, mask in [("test", test), ("validation", valid)]:
        reliability[name] = {}
        for m, p in {"constant": np.full(len(frame), const), **pred}.items():
            if name == "validation" and m != "constant":
                p = p.copy()
                p[mask] = np.load(base / f"{fmt.key}_{m}_oof.npy")
            if m != "constant":
                reliability[name][m] = calibration(y[mask], p[mask])
            for ph in (-1, 0, 1, 2):
                flag = mask if ph < 0 else mask & (frame.phase == ph)
                table.append(
                    dict(
                        split=name,
                        model=m,
                        phase="All" if ph < 0 else PHASES[ph],
                        states=int(flag.sum()),
                        matches=frame.loc[flag, "id"].nunique(),
                        **metrics(y[flag], p[flag], const),
                    )
                )
    statuses = frame.id.map(meta.status)
    subgroup_rows = []
    for status in ("Official", "Non-official", "Domestic"):
        mask = test & statuses.eq(status)
        if mask.any():
            for key, p in pred.items():
                subgroup_rows.append(
                    dict(
                        status=status,
                        model=key,
                        matches=int(frame.loc[mask, "id"].nunique()),
                        states=int(mask.sum()),
                        **metrics(y[mask], p[mask], const),
                    )
                )
    pd.DataFrame(subgroup_rows).to_csv(
        root / f"heldout_subgroups_{fmt.key}.csv", index=False
    )
    ids = frame.loc[test, "id"].to_numpy()
    yy = y[test]
    boot, reps = paired_interval(ids, yy, pred["m2"][test], pred["m3"][test])
    raw = {}
    with threadpool_limits(limits=2):
        for key in ("m2", "m3"):
            base_model, calibrator = joblib.load(root / f"{fmt.key}_{key}.joblib")
            raw[key] = (
                pred[key][test]
                if calibrator is None
                else forecast(base_model, matrix(frame.loc[test], key))
            )
    raw_boot, _ = paired_interval(ids, yy, raw["m2"], raw["m3"])
    save_json(
        root / f"uncalibrated_ablation_{fmt.key}.json",
        {
            "m2": logloss(yy, raw["m2"]),
            "m3": logloss(yy, raw["m3"]),
            "bootstrap": raw_boot,
        },
    )
    pd.DataFrame({"delta_m3_minus_m2": reps}).to_csv(
        root / f"bootstrap_{fmt.key}.csv", index=False
    )
    pd.DataFrame(table).to_csv(root / f"metrics_{fmt.key}.csv", index=False)
    save_json(
        root / f"evaluation_{fmt.key}.json",
        dict(
            chosen=choice,
            constant=const,
            bootstrap=boot,
            table=table,
            calibration=reliability,
            models=sel,
        ),
    )
    from .stability import write_audit

    write_audit(fmt.key)
    permutation_check(fmt, frame[test], y[test])
    print(fmt.key, "holdout evaluation saved; explorer:", choice, flush=True)


def permutation_check(fmt, frame, yy):
    groups = {
        "Player profiles and experience": PLAYERS,
        "Team Elo": ["elo"],
        "Recent scoring": ["recent_rate", "recent_wickets"],
    }
    model, cal = joblib.load(ROOT / f"results/{fmt.key}_m3.joblib")
    names = CONTEXT + PLAYERS
    rng = np.random.default_rng(SEED)
    picked = np.sort(rng.choice(len(frame), min(50000, len(frame)), replace=False))
    sample = frame.iloc[picked]
    yy = yy[picked]
    strata = list(sample.groupby("phase", sort=True).indices.values())
    arr = matrix(sample, "m3")
    rows = []
    with threadpool_limits(limits=2):
        base = logloss(yy, forecast(model, arr, cal))
        for group, columns in groups.items():
            positions = [names.index(c) for c in columns]
            losses = []
            for _ in range(5):
                shuffled = arr.copy()
                for ix in strata:
                    shuffled[np.ix_(ix, positions)] = arr[
                        np.ix_(rng.permutation(ix), positions)
                    ]
                losses.append(logloss(yy, forecast(model, shuffled, cal)) - base)
            rows.append(
                dict(
                    group=group,
                    states=len(yy),
                    repeats=len(losses),
                    baseline=base,
                    mean_increase=float(np.mean(losses)),
                    min_increase=min(losses),
                    max_increase=max(losses),
                )
            )
    pd.DataFrame(rows).to_csv(ROOT / f"results/permutation_{fmt.key}.csv", index=False)
