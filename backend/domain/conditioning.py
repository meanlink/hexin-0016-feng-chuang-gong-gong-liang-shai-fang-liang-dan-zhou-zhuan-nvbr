import hashlib
import json

import numpy as np

from core.errors import DomainError

MIN_EFFECTIVE = 12


def local_observations(rows, weight_g, humidity_pct):
    if len(rows) < 20:
        raise DomainError(409, "insufficient history for this textile and bay exposure")
    feature_offsets = np.array([
        [(row["weight_g"] - weight_g) / 1250, (row["humidity_pct"] - humidity_pct) / 14]
        for row in rows
    ])
    log_weights = -0.5 * np.sum(feature_offsets ** 2, axis=1)
    weights = np.exp(log_weights - log_weights.max())
    weights /= weights.sum()
    effective = float(1 / np.sum(weights ** 2))
    if effective < MIN_EFFECTIVE or log_weights.max() < -2:
        raise DomainError(409, "too few comparable observations near this load and humidity")
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return weights, effective, digest
