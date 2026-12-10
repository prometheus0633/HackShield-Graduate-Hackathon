import math
import re
from collections import Counter

import numpy as np

from app.utils.normalization import fold


def tokens(text):
    return re.findall(r"[a-z0-9]+", fold(text))


def bm25(query, documents):
    query_tokens = set(tokens(query))
    counts = [Counter(tokens(doc)) for doc in documents]
    lengths = [sum(count.values()) for count in counts]
    avg = sum(lengths) / max(1, len(lengths)) or 1
    scores = []
    for count, length in zip(counts, lengths, strict=True):
        score = 0
        for term in query_tokens:
            df = sum(term in c for c in counts)
            idf = math.log(1 + (len(counts) - df + 0.5) / (df + 0.5))
            tf = count[term]
            score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / avg))
        scores.append(score)
    return scores


def retrieve(index, contract_id, query):
    clauses, vectors = index.get(contract_id)
    scores = bm25(query, [c.title + " " + c.text for c in clauses])
    method = "full_clause_lexical"
    if vectors is not None and index.embeddings.model is not None:
        query_vectors = index.embeddings.encode([query])
        matrix = np.asarray(vectors)
        if (
            query_vectors is None
            or matrix.ndim != 2
            or matrix.shape[0] != len(clauses)
            or matrix.shape[1] != query_vectors.shape[1]
            or not np.isfinite(matrix).all()
        ):
            order = sorted(range(len(clauses)), key=lambda i: (-scores[i], clauses[i].clause_id))
            return [clauses[i] for i in order], method
        semantic = matrix @ query_vectors[0]
        # Reciprocal rank fusion keeps lexical and cosine scales comparable.
        lexical_order = sorted(range(len(clauses)), key=lambda i: scores[i], reverse=True)
        semantic_order = sorted(range(len(clauses)), key=lambda i: semantic[i], reverse=True)
        scores = [
            1 / (60 + lexical_order.index(i) + 1) + 1 / (60 + semantic_order.index(i) + 1)
            for i in range(len(clauses))
        ]
        method = "hybrid_exhaustive"
    # Deliberately retain every clause, including low-ranking exclusions and mandatory conditions.
    order = sorted(range(len(clauses)), key=lambda i: (-scores[i], clauses[i].clause_id))
    return [clauses[i] for i in order], method
