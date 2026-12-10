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
    decided = [(p, e) for p, e in pairs if isinstance(p, bool)]
    tp = sum(p is True and e is True for p, e in pairs)
    fp = sum(p is True and e is False for p, e in pairs)
    fn = sum(p is False and e is True for p, e in pairs)
    return {
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": sum(p is False and e is False for p, e in pairs),
        "evaluated_predictions": len(decided),
        "labeled_attempts": len(pairs),
        "abstentions": len(pairs) - len(decided),
        "prediction_coverage": len(decided) / len(pairs) if pairs else None,
        "accuracy_on_decided": accuracy(decided),
        "recall_including_abstentions": (
            tp / sum(e is True for _, e in pairs)
            if decided and any(e is True for _, e in pairs)
            else None
        ),
        "precision_recall_scope": "Boolean predictions only; inspect coverage and abstentions.",
    }
