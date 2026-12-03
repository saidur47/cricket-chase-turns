import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from chase.settings import FORMATS, SEED, read_json, save_json
from chase.model import design, forecast, matrix


def main():
    report = {}
    with threadpool_limits(limits=2):
        for f, fmt in FORMATS.items():
            s, meta = design(fmt)
            s = s[
                (s["split"] == "test")
                & (~s.terminal)
                & (s.balls_left < fmt.balls)
                & (s.wickets < 10)
            ]
            sample = s.sample(n=min(5000, len(s)), random_state=SEED)
            scores = {}
            for key in ("m2", "m3"):
                model, cal = joblib.load(ROOT / f"results/{f}_{key}.joblib")
                p = forecast(model, matrix(sample, key), cal)
                for col, sign in (
                    ("runs_needed", -1),
                    ("balls_left", 1),
                    ("wickets", 1),
                ):
                    moved = sample.copy()
                    moved[col] += 1
                    moved["required_rate"] = 6 * moved.runs_needed / moved.balls_left
                    q = forecast(model, matrix(moved, key), cal)
                    violations = int(np.sum((q - p) * sign < -1e-9))
                    scores[key + "_" + col] = violations
                    assert violations == 0
            kept = pd.DataFrame(read_json(ROOT / f"data/processed/meta_{f}.json"))
            scores["sample_states"] = len(sample)
            scores["eligible_start"] = kept.date.min()
            scores["eligible_end"] = kept.date.max()
            report[f] = scores
            df = pd.read_parquet(ROOT / f"data/processed/{f}.parquet")
            ids = kept.sort_values("date").groupby("split").head(7).id.to_list()[:20]
            df[df.id.isin(ids)].to_parquet(
                ROOT / f"data/processed/sample_{f}.parquet", index=False
            )
    save_json(ROOT / "results/diagnostics.json", report)


if __name__ == "__main__":
    main()
