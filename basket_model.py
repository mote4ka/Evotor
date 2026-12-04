"""Item-to-item basket completion for store_43. Only Python's standard library is needed for inference."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path


@dataclass(frozen=True)
class Suggestion:
    item: str
    score: float
    source: str
    anchor: str | None = None


class BasketModel:
    def __init__(self, names, counts, pair_counts, train_receipts):
        self.names = names
        self.counts = counts
        self.train_receipts = train_receipts
        self.neighbours = defaultdict(dict)
        for a, b, count in pair_counts:
            self.neighbours[a][b] = count
            self.neighbours[b][a] = count
        self.popular = sorted(counts, key=lambda item: (-counts[item], item))

    @classmethod
    def fit(cls, baskets, min_pair_count=3):
        counts = Counter()
        pairs = Counter()
        names = {}
        n = 0
        for basket in baskets:
            # One presence per SKU and receipt, regardless of quantity.
            items = sorted(basket)
            counts.update(items)
            pairs.update(combinations(items, 2))
            names.update(basket)
            n += 1
        if not n:
            raise ValueError("No training receipts")
        kept = [(a, b, v) for (a, b), v in sorted(pairs.items()) if v >= min_pair_count]
        return cls(names, dict(counts), kept, n)

    def recommend(self, visible, k=5, *, use_rules=True):
        if k <= 0:
            return []
        visible = set(visible)
        rules = {}
        if use_rules:
            for a in sorted(visible):
                for b, joint in self.neighbours.get(a, {}).items():
                    if b in visible:
                        continue
                    confidence = joint / self.counts[a]
                    if b not in rules or confidence > rules[b].score:
                        rules[b] = Suggestion(b, confidence, "rule", a)
        ranked = sorted(rules.values(), key=lambda s: (-s.score, -self.counts[s.item], s.item))
        result = ranked[:k]
        for item in self.popular:
            if len(result) == k:
                break
            if item not in visible and item not in rules:
                result.append(Suggestion(item, self.counts[item] / self.train_receipts, "popularity"))
        return result

    def save(self, path):
        # Store each undirected pair once. Directional confidence is computed at inference.
        pairs = [(a, b, count) for a in sorted(self.neighbours)
                 for b, count in sorted(self.neighbours[a].items()) if a < b]
        data = {"names": self.names, "counts": self.counts, "pair_counts": pairs,
                "train_receipts": self.train_receipts}
        Path(path).write_text(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))
