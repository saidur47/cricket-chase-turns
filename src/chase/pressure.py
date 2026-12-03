import numpy as np

from .settings import SEED

BANDS = ("low", "close", "high")
HEADLINES = {"Wicket", "Big over", "Dot-ball sequence"}


def band(p):
    return 0 if p < 0.3 else 2 if p > 0.7 else 1


def match_weights(n, draws=1000):
    rng = np.random.default_rng(SEED)
    return np.array(
        [np.bincount(rng.integers(n, size=n), minlength=n) for _ in range(draws)],
        dtype=np.uint16,
    )


def median_interval(values, match_ids, weights):
    order = np.argsort(values)
    v = np.asarray(values)[order]
    owners = np.asarray(match_ids, dtype=int)[order]
    medians = []
    for replicate in weights:
        counts = np.cumsum(replicate[owners], dtype=np.int64)
        n = counts[-1]
        if n:
            low, high = np.searchsorted(counts, [(n + 1) // 2, (n + 2) // 2])
            medians.append((v[low] + v[high]) / 2)
    if not medians:
        return None, None
    return [round(float(x), 4) for x in np.quantile(medians, [0.025, 0.975])]
