"""Reproduce the paired quality audit for the two fixed recommendation methods."""

import csv
import json
from pathlib import Path

from basket_model import BasketModel
from benchmark import END, KS, START, WORKBOOK, read_receipts, write_csv
from final_benchmark import VALID_START, record


REFERENCE = Path("results/final")
OUTPUT = Path("results/quality")
METHODS = ("frozen_rules", "frozen_popularity")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def target_rank(prediction):
    items = prediction["recommended_items"]
    target = prediction["target"]
    return items.index(target) + 1 if target in items else None


def audit_receipts(reference):
    baskets, dates = read_receipts(WORKBOOK)
    training = [baskets[receipt] for receipt in sorted(baskets) if START <= dates[receipt] < VALID_START]
    model = BasketModel.fit(training)
    saved = BasketModel.load(reference / "model.json")
    if model.counts != saved.counts or model.neighbours != saved.neighbours:
        raise ValueError("Rebuilt counts or pairs differ from the published fixed model.")

    published_rows = read_csv(reference / "recommendations.csv")
    by_receipt = {row["receipt_id"]: row for row in published_rows}
    if len(by_receipt) != len(published_rows):
        raise ValueError("Published recommendations contain duplicate receipt IDs.")

    audited = []
    for receipt, day in sorted(dates.items(), key=lambda entry: (entry[1], entry[0])):
        basket = baskets[receipt]
        if not VALID_START <= day < END or len(basket) < 2:
            continue
        rules, popularity = (record(receipt, basket, day, model, method) for method in METHODS)
        published = by_receipt.pop(receipt, None)
        if published is None or any(
            rules[field] != published[field] for field in ("period", "day", "method", "target")
        ) or any(
            rules[field] != json.loads(published[field])
            for field in ("input_basket", "recommended_items", "scores", "sources", "anchors")
        ):
            raise ValueError(f"Fixed-rule replay differs from published receipt {receipt}.")

        for prediction in (rules, popularity):
            items = prediction["recommended_items"]
            visible = set(prediction["input_basket"])
            if len(items) != len(set(items)) or visible.intersection(items):
                raise ValueError(f"Repeated or already visible SKU for receipt {receipt}.")
        if any(rules[field] != popularity[field] for field in ("target", "input_basket")):
            raise ValueError(f"Methods received different requests for receipt {receipt}.")

        audited.append({
            "period": rules["period"],
            "day": rules["day"],
            "receipt_id": receipt,
            "target": rules["target"],
            "known_target": rules["known_target"],
            "rules_rank": target_rank(rules),
            "popularity_rank": target_rank(popularity),
        })
    if by_receipt:
        raise ValueError("Published recommendations contain receipts outside the audit.")
    return audited


def summarize(audited, reference):
    expected = {
        (row["period"], row["method"], int(row["k"])): row
        for row in read_csv(reference / "metrics.csv")
    }
    summary = []
    for period in ("validation", "test"):
        receipts = [row for row in audited if row["period"] == period]
        total = len(receipts)
        if not total:
            raise ValueError(f"No receipts for period {period}.")
        unseen = sum(not row["known_target"] for row in receipts)
        for k in KS:
            from_rules = {row["receipt_id"] for row in receipts if row["rules_rank"] in range(1, k + 1)}
            from_popularity = {
                row["receipt_id"] for row in receipts if row["popularity_rank"] in range(1, k + 1)
            }
            hits = (len(from_rules), len(from_popularity))
            for method, count in zip(METHODS, hits):
                saved = expected[period, method, k]
                if (total, count, unseen) != tuple(
                    int(saved[field]) for field in ("queries", "hits", "unseen_targets")
                ):
                    raise ValueError(f"Published counts differ for {period}, {method}, K={k}.")
            summary.append({
                "period": period, "k": k, "queries": total,
                "rules_hits": hits[0], "popularity_hits": hits[1],
                "rules_hit_rate": hits[0] / total, "popularity_hit_rate": hits[1] / total,
                "delta_pp": 100 * (hits[0] - hits[1]) / total,
                "both": len(from_rules & from_popularity),
                "only_rules": len(from_rules - from_popularity),
                "only_popularity": len(from_popularity - from_rules),
                "neither": total - len(from_rules | from_popularity),
                "unseen_targets": unseen,
            })
    return summary


def main():
    rows = audit_receipts(REFERENCE)
    summary = summarize(rows, REFERENCE)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUTPUT / "receipt_ranks.csv", rows)
    write_csv(OUTPUT / "paired_summary.csv", summary)
    print(f"Verified {len(rows)} receipts and {len(summary)} paired comparisons. Results: {OUTPUT}")


if __name__ == "__main__":
    main()
