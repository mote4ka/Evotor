"""Audit duplicate product families in the published top five on the team sheet."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re

from basket_model import BasketModel
from benchmark import WORKBOOK, read_receipts, write_csv


def family(name):
    """Two deliberately narrow labels; a ketchup-flavoured snack is not a ketchup."""
    name = name.casefold().lstrip(" -")
    if name.startswith(("кетчуп ", "хайнс кетчуп ")):
        return "кетчуп"
    if re.search(r"\b(макароны|спагетти)\b", name):
        return "макароны"
    return None


def audit(output=Path("results/final")):
    policy = json.loads((output / "policy.json").read_text())
    if policy["method"] != "frozen_rules":
        raise ValueError("This audit replays the frozen rules snapshot only")
    model = BasketModel.load(output / "model.json")
    baskets, _ = read_receipts(WORKBOOK)
    families = {sku: family(name) for sku, name in model.names.items()}
    counters = defaultdict(Counter)
    with (output / "recommendations.csv").open(encoding="utf-8") as file:
        for record in csv.DictReader(file):
            basket = baskets[record["receipt_id"]]
            visible = json.loads(record["input_basket"])
            seen = {family(basket[sku]) for sku in visible} - {None}
            top = json.loads(record["recommended_items"])[:5]
            duplicate = any(families[sku] in seen for sku in top)
            filtered = top
            if duplicate:
                ranked = model.recommend(visible, k=len(model.counts))
                filtered = [s.item for s in ranked if families[s.item] not in seen][:5]
            target = record["target"]
            c = counters[record["period"]]
            c["queries"] += 1
            c["visible_family"] += bool(seen)
            c["duplicate_in_top5"] += duplicate
            c["target_in_visible_family"] += family(basket[target]) in seen
            c["original_hits"] += target in top
            c["filtered_hits"] += target in filtered
    rows = [dict(period=period, **counts) for period, counts in sorted(counters.items())]
    write_csv(output / "family_audit.csv", rows)
    return rows


if __name__ == "__main__":
    for result in audit():
        print(result)
