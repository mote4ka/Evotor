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
    def __init__(self, names, counts, pair_counts, train_receipts, fallback_counts=None, fallback_receipts=None):
        self.names = names
        self.counts = counts
        self.train_receipts = train_receipts
        self.neighbours = defaultdict(dict)
        for a, b, count in pair_counts:
            self.neighbours[a][b] = count
            self.neighbours[b][a] = count
        self.fallback_counts = counts if fallback_counts is None else fallback_counts
        self.fallback_receipts = train_receipts if fallback_receipts is None else fallback_receipts
        self.popular = sorted(counts, key=lambda i: (-self.fallback_counts.get(i, 0), -counts[i], i))

    @classmethod
    def fit(cls, baskets, min_pair_count=3, *, recent_baskets=None):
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
        recent_counts = Counter()
        recent_n = 0
        if recent_baskets is not None:
            for basket in recent_baskets:
                recent_counts.update(basket.keys())
                recent_n += 1
        return cls(names, dict(counts), kept, n, dict(recent_counts) if recent_n else None, recent_n or n)

    def recommend(self, visible, k=5, *, use_rules=True):
        """Return up to k additions for one SKU string or an iterable of SKU strings."""
        if k <= 0:
            return []
        visible = {visible} if isinstance(visible, str) else set(visible)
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
                result.append(Suggestion(item, self.fallback_counts.get(item, 0) / self.fallback_receipts, "popularity"))
        return result

    def save(self, path):
        # Store each undirected pair once. Directional confidence is computed at inference.
        pairs = [(a, b, count) for a in sorted(self.neighbours)
                 for b, count in sorted(self.neighbours[a].items()) if a < b]
        data = {"names": self.names, "counts": self.counts, "pair_counts": pairs,
                "train_receipts": self.train_receipts}
        if self.fallback_counts is not self.counts:
            data.update(fallback_counts=self.fallback_counts, fallback_receipts=self.fallback_receipts)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))
