from pathlib import Path
from threading import Lock

import numpy as np


class LocalEmbeddings:
    """Load only a provisioned local directory; never implicitly download weights."""

    def __init__(self, model_path):
        self.model = None
        self.error = None
        self.lock = Lock()
        if model_path:
            try:
                if not Path(model_path).is_dir():
                    raise ValueError("Embedding model must be a local directory")
                from sentence_transformers import SentenceTransformer

                self.model = SentenceTransformer(model_path, local_files_only=True, device="cpu")
            except (ImportError, OSError, ValueError, RuntimeError):
                self.error = "Embedding model unavailable; exhaustive lexical retrieval is active."

    def encode(self, texts):
        with self.lock:
            if self.model is None:
                return None
            try:
                vectors = self.model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
                if (
                    vectors.ndim != 2
                    or vectors.shape[0] != len(texts)
                    or not np.isfinite(vectors).all()
                ):
                    raise ValueError("Invalid embedding vectors")
                return vectors
            except (ValueError, RuntimeError, OSError):
                self.model = None
                self.error = "Embedding inference failed; exhaustive lexical retrieval is active."
                return None
