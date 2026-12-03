"""Text embedders. Production: BAAI/bge-small-en-v1.5 via fastembed (ONNX, CPU, 384 dims), baked
into the image at build time so the pod needs no internet. Tests: a deterministic hash embedder."""

import hashlib
import math
import os
import re
from typing import Protocol

from ideadb.models import EMBED_DIM


class Embedder(Protocol):
    name: str

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedder:
    name = "BAAI/bge-small-en-v1.5"

    def __init__(self, cache_dir: str | None = None) -> None:
        from fastembed import TextEmbedding

        self._m = TextEmbedding(self.name, cache_dir=cache_dir or os.environ.get("FASTEMBED_CACHE_PATH"))

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._m.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._m.query_embed([text]))).tolist()  # type: ignore[no-any-return]


class HashEmbedder:
    """Bag-of-words hashed into EMBED_DIM buckets and L2-normalised. Not semantic, but documents
    sharing words land close together, which is enough for tests and the offline CI fixture."""

    name = "hash-bow@v1"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * EMBED_DIM
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(tok.encode(), usedforsecurity=False).hexdigest(), 16)
            v[h % EMBED_DIM] += 1.0 if (h >> 9) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def make_embedder() -> Embedder:
    kind = os.environ.get("EMBEDDER", "fastembed")
    if kind == "hash":
        return HashEmbedder()
    return FastEmbedder()
