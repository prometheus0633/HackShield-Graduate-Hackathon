import statistics

import numpy as np


def accuracy(pairs):
    return (
        sum(predicted == expected for predicted, expected in pairs) / len(pairs) if pairs else None
    )


def latency(values):
    return {
        "mean_ms": statistics.mean(values) if values else None,
        "median_ms": statistics.median(values) if values else None,
        "p95_ms": float(np.percentile(values, 95)) if values else None,
    }


def binary_metrics(pairs):
    tp = sum(p is True and e is True for p, e in pairs)
    fp = sum(p is True and e is False for p, e in pairs)
    fn = sum(p is False and e is True for p, e in pairs)
    return {
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "evaluated_predictions": len(pairs),
    }
