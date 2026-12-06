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


def _threads() -> int | None:
    """ONNX starts one thread per host core by default. Under a Kubernetes CPU limit those threads are
    throttled against each other and embedding gets many times slower, so k8s sets EMBED_THREADS to the
    pod's CPU limit. Unset (Compose, local) means the library default."""
    v = os.environ.get("EMBED_THREADS", "").strip()
    return int(v) if v else None


class FastEmbedder:
    name = "BAAI/bge-small-en-v1.5"

    def __init__(self, cache_dir: str | None = None) -> None:
        from fastembed import TextEmbedding

        self._m = TextEmbedding(
            self.name, cache_dir=cache_dir or os.environ.get("FASTEMBED_CACHE_PATH"), threads=_threads()
        )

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


class Reranker(Protocol):
    name: str

    def score(self, query: str, texts: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    """Cross-encoder: reads query and passage together, so it judges relevance better than comparing
    two separate embeddings. Slower, so it only re-orders the top candidates."""

    name = "Xenova/ms-marco-MiniLM-L-6-v2"

    def __init__(self, cache_dir: str | None = None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._m = TextCrossEncoder(
            self.name, cache_dir=cache_dir or os.environ.get("FASTEMBED_CACHE_PATH"), threads=_threads()
        )

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(x) for x in self._m.rerank(query, texts)]


class OverlapReranker:
    """Word-overlap scorer for tests (no model download)."""

    name = "overlap@v1"

    def score(self, query: str, texts: list[str]) -> list[float]:
        q = set(re.findall(r"[a-z0-9]+", query.lower()))
        return [len(q & set(re.findall(r"[a-z0-9]+", t.lower()))) / (len(q) or 1) for t in texts]


def make_reranker() -> Reranker:
    kind = os.environ.get("RERANKER", "cross-encoder")
    if kind == "overlap":
        return OverlapReranker()
    return CrossEncoderReranker()
