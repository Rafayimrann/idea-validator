"""Cluster card embeddings into niches and describe each cluster with its top keywords."""

import math
import os

import numpy as np
from numpy.typing import NDArray
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.decomposition import PCA
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

Vectors = NDArray[np.float64]

# Words that come from the sources' formats, not from what the products do.
SOURCE_WORDS = {
    "show",
    "ask",
    "tell",
    "hn",
    "hacker",
    "news",
    "dev",
    "devto",
    "github",
    "repo",
    "repository",
    "stars",
    "language",
    "topics",
    "website",
    "built",
    "build",
    "building",
    "made",
    "make",
    "launch",
    "launched",
    "open",
    "source",
    "free",
    "app",
    "tool",
    "project",
    "projects",
    "week",
    "weeks",
    "submission",
    "challenge",
    "using",
    "use",
    "new",
    "simple",
    "just",
    "like",
    "reactions",
    "tags",
}


def normalise(v: Vectors) -> Vectors:
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return v / norms


def cluster(vectors: Vectors, k: int | None = None, method: str | None = None, min_size: int = 8) -> NDArray[np.int_]:
    """Group cards into niches. Returns one label per row; -1 means no niche.

    Default: k-means on normalised embeddings with k = sqrt(n / 2), at most 40, and
    clusters smaller than `min_size` dissolved (their cards get -1). HDBSCAN is available
    (CLUSTER_METHOD=hdbscan) but on our data it either merged almost everything into one cluster
    or left 80 %+ of cards as noise; see docs/decisions/0008. Deterministic (fixed random_state)."""
    n = len(vectors)
    if n < 10:
        return np.full(n, -1)
    x = normalise(vectors)
    method = method or os.environ.get("CLUSTER_METHOD", "kmeans")
    if method == "hdbscan":
        reduced = PCA(n_components=min(30, n - 1, x.shape[1]), random_state=0).fit_transform(x)
        labels: NDArray[np.int_] = HDBSCAN(
            min_cluster_size=max(8, n // 80), min_samples=3, cluster_selection_method="leaf", copy=True
        ).fit_predict(reduced)
        return labels
    k = k or int(min(40, max(2, round(math.sqrt(n / 2)))))
    k = min(k, n // 2)
    min_size = min(min_size, max(3, n // (4 * k)))  # small datasets get small clusters
    labels = KMeans(n_clusters=k, random_state=0, n_init=5).fit_predict(x)
    sizes = np.bincount(labels, minlength=k)
    small = np.where(sizes < min_size)[0]
    labels[np.isin(labels, small)] = -1
    return labels


def centroid(vectors: Vectors) -> list[float]:
    c = vectors.mean(axis=0)
    norm = np.linalg.norm(c) or 1.0
    return [float(x) for x in c / norm]


def top_keywords(texts_by_cluster: dict[int, list[str]], k: int = 6) -> dict[int, list[str]]:
    """Words that are frequent in a cluster but not everywhere (TF-IDF over one document per cluster)."""
    ids = list(texts_by_cluster)
    docs = [" ".join(texts_by_cluster[c]) for c in ids]
    if not docs:
        return {}
    stop = list(ENGLISH_STOP_WORDS | SOURCE_WORDS)
    vec = TfidfVectorizer(stop_words=stop, max_df=0.6, min_df=1, token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]{2,}\b")  # noqa: S106
    try:
        m = vec.fit_transform(docs)
    except ValueError:  # all words filtered out
        return {c: [] for c in ids}
    vocab = np.array(vec.get_feature_names_out())
    out: dict[int, list[str]] = {}
    for i, c in enumerate(ids):
        row = m.getrow(i).toarray().ravel()
        out[c] = [str(vocab[j]) for j in row.argsort()[::-1][:k] if row[j] > 0]
    return out
