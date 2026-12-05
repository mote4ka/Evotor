"""Chronological replay of basket and recency signals on team 15 supermarket receipts."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path
from random import Random

from basket_model import BasketModel
from benchmark import END, START, WORKBOOK, hide_item, read_receipts, write_csv
from final_benchmark import TEST_START, VALID_START, fit_recent


EARLY_START = date(2026, 8, 24)
REFERENCES = ("frozen_rules", "daily_recent_rules")
CHALLENGERS = ("smoothed_max", "smoothed_sum", "sum_with_triples", "sum_week_prior")
METHODS = REFERENCES + CHALLENGERS
K = 10


class ContextCounts:
    """Count basket-level presence. Calling add() is the only way to advance history."""

    def __init__(self):
        self.items = Counter()
        self.pairs = defaultdict(Counter)
        self.triples = defaultdict(Counter)
        self.receipts = 0

    def add(self, basket):
        items = sorted(basket)
        self.items.update(items)
        self.receipts += 1
        for a, b in combinations(items, 2):
            self.pairs[a][b] += 1
            self.pairs[b][a] += 1
        for a, b, c in combinations(items, 3):
            self.triples[a, b][c] += 1
            self.triples[a, c][b] += 1
            self.triples[b, c][a] += 1

    def recommend(self, visible, prior, popular, method, k=K):
        """Rank recent popularity plus positive, shrunk co-purchase evidence."""
        bonus = Counter()
        for a in sorted(visible):
            for b, joint in self.pairs.get(a, {}).items():
                if joint < 2 or b in visible:
                    continue
                excess = joint - self.items[a] * self.items[b] / self.receipts
                increment = max(0.0, excess) / (self.items[a] + 20)
                if method == "smoothed_max":
                    bonus[b] = max(bonus[b], increment)
                else:
                    bonus[b] += increment

        # All other candidates keep their prior. Only the leading eligible ones can enter top k.
        pool = {i for i in popular[:k + len(visible)] if i not in visible}
        scores = {i: prior[i] + bonus[i] for i in pool.union(bonus)}
        if method == "sum_with_triples":
            adjusted = scores.copy()
            for a, b in combinations(sorted(visible), 2):
                for c, joint in self.triples.get((a, b), {}).items():
                    if joint >= 2 and c not in visible:
                        # Two joint triples guarantee both constituent item pairs have support >= 2.
                        backoff = scores[c]
                        conditional = (joint + 8 * backoff) / (self.pairs[a][b] + 8)
                        adjusted[c] = max(adjusted[c], conditional)
            scores = adjusted
        return sorted(scores, key=lambda i: (-scores[i], -self.items[i], i))[:k]


def recent_prior(stats, recent):
    counts = Counter(i for basket in recent for i in basket)
    # Ten pseudo-receipts distribute some mass to items absent from the recent window.
    prior = {i: (counts[i] + 10 * n / stats.receipts) / (len(recent) + 10)
             for i, n in stats.items.items()}
    ordered = sorted(prior, key=lambda i: (-prior[i], -stats.items[i], i))
    return prior, ordered


def replay_period(by_day, start, end, methods, frozen):
    history = [(day, basket) for day, entries in sorted(by_day.items()) if day < start
               for _, basket in entries]
    stats = ContextCounts()
    for _, basket in history:
        stats.add(basket)
    rows = []
    triple_checks = Counter()
    for day in sorted(d for d in by_day if start <= d < end):
        daily = fit_recent(history, day)
        windows = {7 if method == "sum_week_prior" else 30 for method in methods
                   if method in CHALLENGERS}
        priors = {n: recent_prior(stats, [b for d, b in history if d >= day - timedelta(days=n)])
                  for n in windows}
        for receipt, basket in by_day[day]:
            if len(basket) < 2:
                continue
            target = hide_item(receipt, basket)
            visible = basket.keys() - {target}
            row = dict(day=day.isoformat(), receipt_id=receipt, visible_items=len(visible))
            predictions = {}
            for method in methods:
                if method in REFERENCES:
                    model = frozen if method == "frozen_rules" else daily
                    items = [s.item for s in model.recommend(visible, k=K)]
                else:
                    window = 7 if method == "sum_week_prior" else 30
                    prior, popular = priors[window]
                    items = stats.recommend(visible, prior, popular, method)
                if len(items) != K or len(set(items)) != K or visible.intersection(items):
                    raise ValueError(f"Invalid recommendations for {method} on {receipt}")
                row[method] = items.index(target) + 1 if target in items else 0
                predictions[method] = items
            if "smoothed_sum" in predictions and "sum_with_triples" in predictions and len(visible) >= 2:
                plain = predictions["smoothed_sum"][:5]
                triples = predictions["sum_with_triples"][:5]
                triple_checks["multi_item_queries"] += 1
                triple_checks["eligible_triple_rule"] += any(
                    n >= 2 and c not in visible for pair in combinations(sorted(visible), 2)
                    for c, n in stats.triples.get(pair, {}).items())
                triple_checks["changed_first"] += plain[0] != triples[0]
                triple_checks["changed_top5_order_or_members"] += plain != triples
                triple_checks["changed_top5_members"] += set(plain) != set(triples)
                triple_checks["gained_hits_5"] += target not in plain and target in triples
                triple_checks["lost_hits_5"] += target in plain and target not in triples
            rows.append(row)
        for _, basket in by_day[day]:
            history.append((day, basket))
            stats.add(basket)
    return rows, triple_checks


def summary(rows, method):
    ranks = [r[method] for r in rows]
    return dict(queries=len(ranks), hits_1=ranks.count(1), hits_5=sum(0 < r <= 5 for r in ranks),
                hits_10=sum(r > 0 for r in ranks),
                mrr_5=sum(1 / r for r in ranks if 0 < r <= 5) / len(ranks))


def paired(rows, method, reference, k=5):
    """Paired differences in hit rate, resampling whole observed days with replacement."""
    days = defaultdict(list)
    gains = losses = 0
    for r in rows:
        delta = int(0 < r[method] <= k) - int(0 < r[reference] <= k)
        days[r["day"]].append(delta)
        gains += delta == 1
        losses += delta == -1
    blocks = [(sum(values), len(values)) for values in days.values()]
    rng = Random(15)
    changes = []
    for _ in range(5000):
        sample = rng.choices(blocks, k=len(blocks))
        changes.append(100 * sum(d for d, _ in sample) / sum(n for _, n in sample))
    changes.sort()
    return dict(reference=reference, method=method, k=k, queries=len(rows), days=len(blocks),
                gains=gains, losses=losses, change_pp=100 * (gains - losses) / len(rows),
                lower_95_pp=changes[124], upper_95_pp=changes[4874])


def run(output=Path("results/basket_context")):
    baskets, dates = read_receipts(WORKBOOK)
    by_day = defaultdict(list)
    for r, day in sorted(dates.items()):
        if START <= day < END:
            by_day[day].append((r, baskets[r]))

    def freeze(start):
        return BasketModel.fit(b for d, entries in sorted(by_day.items()) if d < start for _, b in entries)

    # The earlier block is diagnostic. Only the designated validation block selects a challenger.
    early, early_triples = replay_period(by_day, EARLY_START, VALID_START, METHODS, freeze(EARLY_START))
    frozen = freeze(VALID_START)
    valid, valid_triples = replay_period(by_day, VALID_START, TEST_START, METHODS, frozen)
    valid_scores = {m: summary(valid, m) for m in CHALLENGERS}
    winner = max(CHALLENGERS, key=lambda m: (valid_scores[m]["hits_5"], valid_scores[m]["hits_1"]))
    test_methods = REFERENCES + (winner,)
    test, _ = replay_period(by_day, TEST_START, END, test_methods, frozen)

    stats = []
    for period, cases, methods in (("early", early, METHODS), ("validation", valid, METHODS),
                                   ("test", test, test_methods)):
        for group, subset in (("all", cases), ("one", [r for r in cases if r["visible_items"] == 1]),
                              ("multiple", [r for r in cases if r["visible_items"] > 1])):
            for m in methods:
                stats.append(dict(period=period, group=group, method=m, **summary(subset, m)))
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "metrics.csv", stats)
    write_csv(output / "triple_diagnostics.csv", [dict(period="early", **early_triples),
                                                  dict(period="validation", **valid_triples)])
    write_csv(output / "test_ranks.csv", test)
    write_csv(output / "paired_test.csv", [paired(test, winner, ref, k) for ref in REFERENCES for k in (1, 5)])
    print("Selected challenger:", winner)
    for r in stats:
        if r["group"] == "all":
            print(r["period"], r["method"], r["queries"], r["hits_1"], r["hits_5"], r["hits_10"])


if __name__ == "__main__":
    run()
