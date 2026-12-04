"""Item recommendations from the 40 closest historical baskets with known overlap."""

from collections import Counter, defaultdict
from heapq import nlargest
import json
from math import log, sqrt
from pathlib import Path

from basket_model import Suggestion


class NeighborModel:
    def __init__(self, names, baskets, n_neighbors=40):
        self.names = names
        self.baskets = baskets
        self.n_neighbors = n_neighbors
        self.train_receipts = len(baskets)
        self.counts = Counter(i for b in baskets for i in b)
        self.popular = sorted(self.counts, key=lambda i: (-self.counts[i], i))
        self.weights = {i: 1 + log((1 + len(baskets)) / (1 + n)) for i, n in self.counts.items()}
        self.index = defaultdict(list)
        self.norms = []
        for j, items in enumerate(baskets):
            self.norms.append(sqrt(sum(self.weights[i] for i in items)))
            for i in items:
                self.index[i].append(j)

    @classmethod
    def fit(cls, history):
        names = {}
        baskets = []
        for receipt in history:
            names.update(receipt)
            baskets.append(sorted(receipt))
        return cls(names, baskets)

    def recommend(self, visible, k=5):
        if k <= 0:
            return []
        visible = set(visible)
        overlap = Counter()
        for i in sorted(visible):
            for j in self.index.get(i, []):
                overlap[j] += self.weights[i]
        # Query norm is constant for all neighbours of one basket and cancels in ranking.
        distances = ((weight / self.norms[j], j) for j, weight in overlap.items()
                     if any(i not in visible for i in self.baskets[j]))
        nearest = nlargest(self.n_neighbors, distances, key=lambda p: (p[0], -p[1]))
        votes = Counter()
        total = sum(sim ** 2 for sim, _ in nearest)
        for sim, j in nearest:
            for i in self.baskets[j]:
                if i not in visible:
                    votes[i] += sim ** 2
        order = sorted(votes, key=lambda i: (-votes[i], -self.counts[i], i))
        result = [Suggestion(i, votes[i] / total, "neighbours") for i in order[:k]]
        for i in self.popular:
            if len(result) == k:
                break
            if i not in visible and i not in votes:
                result.append(Suggestion(i, self.counts[i] / self.train_receipts, "popularity"))
        return result

    def save(self, path):
        data = {"names": self.names, "baskets": self.baskets, "n_neighbors": self.n_neighbors}
        Path(path).write_text(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text()))
