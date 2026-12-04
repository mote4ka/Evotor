"""Compare basket scorers on September, then check only the winner on October."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations, product

from basket_model import BasketModel
from benchmark import END, START, TEST, VALID, WORKBOOK, hide_item, read_receipts


@dataclass(frozen=True)
class Variant:
    support: int
    prior_weight: int
    pooling: str
    half_life: int | None


class History:
    def __init__(self, baskets, dates, half_life):
        self.items = Counter()
        self.joint = defaultdict(Counter)
        self.support = Counter()
        self.weight = 0.0
        for receipt, basket in sorted(baskets.items()):
            day = dates[receipt]
            if not START <= day < VALID:
                continue
            age = (VALID - day).days - 1
            weight = 1.0 if half_life is None else 0.5 ** (age / half_life)
            self.weight += weight
            for item in basket:
                self.items[item] += weight
            for a, b in combinations(sorted(basket), 2):
                self.support[a, b] += 1
                self.joint[a][b] += weight
                self.joint[b][a] += weight
        self.prior = {item: count / self.weight for item, count in self.items.items()}
        self.popular = sorted(self.items, key=lambda i: (-self.items[i], i))

    def predict(self, visible, variant, k=5):
        # Candidates without positive pair evidence keep their popularity score.
        bonus = defaultdict(float)
        for a in sorted(visible):
            for b, joint in self.joint.get(a, {}).items():
                if b in visible or self.support[tuple(sorted((a, b)))] < variant.support:
                    continue
                excess = joint - self.items[a] * self.prior[b]
                lift_above_prior = max(0.0, excess) / (self.items[a] + variant.prior_weight)
                if variant.pooling == "sum":
                    bonus[b] += lift_above_prior
                else:
                    bonus[b] = max(bonus[b], lift_above_prior)
        # Only the first k eligible unboosted items can reach the top k.
        pool = set(bonus)
        pool.update(i for i in self.popular[:k + len(visible)] if i not in visible)
        return sorted(pool, key=lambda i: (-(self.prior[i] + bonus.get(i, 0.0)), -self.items[i], i))[:k]


def queries(baskets, dates, start, end):
    cases = []
    for receipt, basket in sorted(baskets.items()):
        if start <= dates[receipt] < end and len(basket) >= 2:
            target = hide_item(receipt, basket)
            cases.append((basket.keys() - {target}, target))
    return cases


def ranks(cases, predict):
    result = []
    for visible, target in cases:
        items = predict(visible)
        result.append(items.index(target) + 1 if target in items else 0)
    return result


def selection_key(result):
    return sum(bool(r) for r in result), result.count(1)


def replay_daily(baskets, dates):
    """Compare frozen and daily-refitted V1 on identical queries, before seeing that day's sales."""
    by_day = defaultdict(list)
    for receipt, day in dates.items():
        by_day[day].append(receipt)
    history = [baskets[r] for r, day in dates.items() if START <= day < VALID]
    frozen = BasketModel.fit(history)
    stats = defaultdict(Counter)
    paired = defaultdict(Counter)
    for day in sorted(d for d in by_day if VALID <= d < END):
        current = BasketModel.fit(history)
        period = "September" if day < TEST else "October"
        for receipt in by_day[day]:
            basket = baskets[receipt]
            if len(basket) < 2:
                continue
            target = hide_item(receipt, basket)
            visible = basket.keys() - {target}
            for use_rules in (False, True):
                hits = []
                for mode, model in (("frozen", frozen), ("daily", current)):
                    preds = [s.item for s in model.recommend(visible, use_rules=use_rules)]
                    group = stats[period, "rules" if use_rules else "popularity", mode]
                    group["cases"] += 1
                    group["unknown"] += target not in model.counts
                    group["hit@1"] += preds[:1] == [target]
                    group["hit@5"] += target in preds
                    hits.append(target in preds)
                if use_rules:
                    paired[period][tuple(hits)] += 1
        history.extend(baskets[r] for r in by_day[day])
    for key, counts in sorted(stats.items()):
        print(key, dict(counts))
    print("Paired rule hits @5 (frozen, daily):", dict(paired))


def compare(baskets, dates):
    valid = queries(baskets, dates, VALID, TEST)
    original = BasketModel.fit(items for r, items in baskets.items() if START <= dates[r] < VALID)

    def baseline(visible):
        return [r.item for r in original.recommend(visible)]

    original_valid = ranks(valid, baseline)
    print("V1 validation (hits@5, hits@1):", selection_key(original_valid))
    histories = {h: History(baskets, dates, h) for h in (None, 30)}
    trials = []
    for h, support, weight, pooling in product(histories, (3, 1), (5, 25), ("max", "sum")):
        v = Variant(support, weight, pooling, h)
        scores = ranks(valid, lambda visible: histories[h].predict(visible, v))
        trials.append((selection_key(scores), v))
        print(v, selection_key(scores))

    # When all metrics tie, keep the first variant in the declared grid.
    score, winner = max(trials, key=lambda trial: trial[0])
    if selection_key(original_valid) >= score:
        print("Keep V1 on validation.")
        return
    test = queries(baskets, dates, TEST, END)
    before = ranks(test, baseline)
    after = ranks(test, lambda visible: histories[winner.half_life].predict(visible, winner))
    print("Winner:", winner, "validation", score, "/", len(valid))
    print("October before / after:", selection_key(before), selection_key(after), "/", len(test))
    print("October paired outcomes @5 (before_hit, after_hit):",
          Counter((bool(b), bool(a)) for b, a in zip(before, after)))


if __name__ == "__main__":
    baskets, dates = read_receipts(WORKBOOK)
    compare(baskets, dates)
    replay_daily(baskets, dates)
