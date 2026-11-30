"""Version 1 deterministic recognition decision."""

import numpy as np

MIN_CONFIDENCE = 0.60


def decide(probabilities, classes, minimum_confidence=MIN_CONFIDENCE):
    probabilities = np.asarray(probabilities, dtype=np.float64)
    if probabilities.ndim != 1 or probabilities.size != len(classes):
        raise ValueError("probabilities must match the class map")
    if not np.all(np.isfinite(probabilities)):
        return "not sure", [], None

    order = np.argsort(probabilities)[::-1]
    top = [(classes[index], float(probabilities[index])) for index in order[:3]]
    if top and top[0][1] >= minimum_confidence:
        return top[0][0], top, top[0][1]
    return "not sure", top, top[0][1] if top else None
