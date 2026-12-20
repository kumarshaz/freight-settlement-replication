"""Pure-Python Seeded Deterministic Isolation Forest (Liu, Ting, & Zhou 2008).

Zero external ML library bloat: provides a 100% deterministic, strictly typed
unsupervised anomaly baseline (`Baseline 3`) for comparing black-box per-invoice
ML outlier scoring against deterministic EBFA 4-way matching & Plane 2 governance.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

EULER_MASCHERONI = 0.5772156649015329


def _average_path_length(n: int) -> float:
    """Expected unsuccessful BST search path length c(n) from Liu et al. (2008)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    harmonic = math.log(n - 1) + EULER_MASCHERONI
    return 2.0 * harmonic - (2.0 * (n - 1) / n)


@dataclass(frozen=True)
class _IsoNode:
    size: int
    feature_idx: int = -1
    split_val: float = 0.0
    left: _IsoNode | None = None
    right: _IsoNode | None = None

    @property
    def is_leaf(self) -> bool:
        return self.left is None or self.right is None


class DeterministicIsolationForest:
    """Seeded Isolation Forest producing normalized anomaly scores in (0, 1]."""

    def __init__(
        self,
        n_trees: int = 80,
        subsample_size: int = 256,
        seed: int = 42,
    ) -> None:
        if n_trees <= 0 or subsample_size < 4:
            raise ValueError("n_trees must be > 0 and subsample_size >= 4.")
        self.n_trees = n_trees
        self.subsample_size = subsample_size
        self.seed = seed
        self._trees: list[_IsoNode] = []
        self._effective_psi: int = subsample_size

    def fit(self, rows: Sequence[Sequence[float]]) -> DeterministicIsolationForest:
        """Fit isolation trees on unsupervised feature matrix `rows`."""
        n_rows = len(rows)
        if n_rows == 0:
            self._trees = []
            return self
        n_features = len(rows[0])
        psi = min(self.subsample_size, n_rows)
        self._effective_psi = psi
        height_limit = max(1, math.ceil(math.log2(max(2, psi))))
        rng = random.Random(self.seed)

        trees: list[_IsoNode] = []
        for _ in range(self.n_trees):
            sample = rng.sample(rows, k=psi) if n_rows > psi else list(rows)
            trees.append(self._build_tree(sample, n_features, 0, height_limit, rng))
        self._trees = trees
        return self

    def _build_tree(
        self,
        subset: list[Sequence[float]],
        n_features: int,
        depth: int,
        height_limit: int,
        rng: random.Random,
    ) -> _IsoNode:
        n = len(subset)
        if depth >= height_limit or n <= 1:
            return _IsoNode(size=n)

        # Try up to n_features random columns to find a non-constant split
        feat_order = list(range(n_features))
        rng.shuffle(feat_order)
        for feat in feat_order:
            col_min = min(row[feat] for row in subset)
            col_max = max(row[feat] for row in subset)
            if col_max > col_min:
                split = rng.uniform(col_min, col_max)
                left_rows = [row for row in subset if row[feat] < split]
                right_rows = [row for row in subset if row[feat] >= split]
                if left_rows and right_rows:
                    return _IsoNode(
                        size=n,
                        feature_idx=feat,
                        split_val=split,
                        left=self._build_tree(
                            left_rows, n_features, depth + 1, height_limit, rng
                        ),
                        right=self._build_tree(
                            right_rows, n_features, depth + 1, height_limit, rng
                        ),
                    )
        return _IsoNode(size=n)

    def _path_length(self, row: Sequence[float], node: _IsoNode, depth: int) -> float:
        if node.is_leaf:
            return depth + _average_path_length(node.size)
        if row[node.feature_idx] < node.split_val:
            assert node.left is not None
            return self._path_length(row, node.left, depth + 1)
        assert node.right is not None
        return self._path_length(row, node.right, depth + 1)

    def score_samples(self, rows: Sequence[Sequence[float]]) -> list[float]:
        """Compute normalized anomaly scores s(x) in (0, 1]; higher means more anomalous."""
        if not self._trees or not rows:
            return [0.0 for _ in rows]
        c_psi = _average_path_length(self._effective_psi)
        if c_psi <= 0.0:
            return [0.5 for _ in rows]
        n_trees = float(len(self._trees))
        scores: list[float] = []
        for row in rows:
            avg_h = sum(self._path_length(row, tree, 0) for tree in self._trees) / n_trees
            scores.append(2.0 ** (-avg_h / c_psi))
        return scores
