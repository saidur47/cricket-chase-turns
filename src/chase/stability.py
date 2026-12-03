import numpy as np
import pandas as pd

from .settings import ROOT, read_json, save_json


def audit(fmt):
    base = ROOT / "data/processed"
    held = {
        m["id"] for m in read_json(base / f"meta_{fmt}.json") if m["split"] == "test"
    }
    columns = [
        "id",
        "idx",
        "terminal",
        "phase",
        "event",
        "player_out",
        "score",
        "legal",
        "wickets",
    ]
    states = pd.read_parquet(base / f"{fmt}.parquet", columns=columns)
    mask = states.id.isin(held).to_numpy()
    states = states.loc[mask].reset_index(drop=True)
    opening = states.idx.eq(1) & ~states.terminal
    later = states.idx.gt(1) & ~states.terminal
    following = states.event.eq(5).shift(fill_value=False) & later
    power = following & states.phase.shift(fill_value=0).eq(0)
    out = {}
    for key in ("m1", "m2", "m3"):
        p = pd.Series(np.load(base / f"{fmt}_{key}.npy", mmap_mode="r")[mask])
        delta = 100 * p.diff()
        case_id = "1415755" if fmt == "t20" else "1384439"
        case = states.loc[states.id.eq(case_id)].copy()
        case["p"] = p[case.index]
        case["swing_pp"] = delta[case.index]
        case.loc[case.idx.eq(0), "swing_pp"] = 0
        case = case[
            case.event.eq(5)
            | case.idx.isin([0, 1, 76, 77, 93, 117, 118])
            | case.terminal
        ]
        out[key] = dict(
            opening_n=int(opening.sum()),
            later_n=int(later.sum()),
            opening_over_10_pct=float(100 * delta[opening].abs().gt(10).mean()),
            later_over_10_pct=float(100 * delta[later].abs().gt(10).mean()),
            opening_median_pp=float(delta[opening].median()),
            next_after_wicket_n=int(following.sum()),
            next_after_wicket_median_pp=float(delta[following].median()),
            powerplay_wicket_pp=float(delta.shift()[power].median()),
            powerplay_two_ball_pp=float((delta + delta.shift())[power].median()),
            case=case.drop(columns=["id"]).to_dict("records"),
        )
    out["m3_minus_m2"] = read_json(ROOT / f"results/evaluation_{fmt}.json")["bootstrap"]
    return out


def write_audit(fmt):
    save_json(ROOT / f"results/stability_{fmt}.json", audit(fmt))
