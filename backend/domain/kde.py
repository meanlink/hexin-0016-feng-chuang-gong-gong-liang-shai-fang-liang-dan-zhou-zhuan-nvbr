from math import ceil

import numpy as np
from sklearn.neighbors import KernelDensity

from domain.conditioning import local_observations


def estimate_window(rows, weight_g, humidity_pct):
    weights, effective, digest = local_observations(rows, weight_g, humidity_pct)
    durations = np.log(np.array([row["duration_minutes"] for row in rows], dtype=float))
    mean = float(np.average(durations, weights=weights))
    deviation = float(np.sqrt(np.average((durations - mean) ** 2, weights=weights)))
    bandwidth = max(0.08, 1.06 * deviation * effective ** -0.2)
    model = KernelDensity(kernel="gaussian", bandwidth=bandwidth).fit(
        durations.reshape(-1, 1), sample_weight=weights
    )
    grid = np.linspace(
        min(float(durations.min()), mean) - 6 * bandwidth,
        max(float(durations.max()), mean) + 6 * bandwidth,
        2048,
    )
    density = np.exp(model.score_samples(grid.reshape(-1, 1)))
    cdf = np.concatenate(([0], np.cumsum((density[:-1] + density[1:]) / 2)))
    cdf /= cdf[-1]
    p50, p90 = (max(5, ceil(value)) for value in np.exp(np.interp([0.5, 0.9], cdf, grid)))
    return {
        "algorithm": "conditional_gaussian_kde_log_minutes",
        "p50_minutes": p50,
        "p90_minutes": p90,
        "history_rows": len(rows),
        "effective_rows": round(effective, 2),
        "bandwidth_log_minutes": round(bandwidth, 6),
        "observation_digest": digest,
    }
