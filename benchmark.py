"""Train and benchmark the team 15 recommender. Run from the repository root."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from math import log2
from pathlib import Path

from pyxlsb import convert_date, open_workbook

from basket_model import BasketModel

WORKBOOK = Path("materials/датасеты для команд 15-16.xlsb")
SHEET = "15_supermarket_2"
CATEGORIES = {
    "Бакалейные товары", "Хлеб и выпечка", "Молочная гастрономия", "Овощи",
    "Фрукты и ягоды", "Шоколад и шоколадные изделия", "Мучные кондитерские изделия",
    "Замороженные продукты", "Яйца",
}
START = date(2026, 5, 1)
VALID = date(2026, 9, 1)
TEST = date(2026, 10, 1)
END = date(2026, 11, 1)
KS = (1, 3, 5, 10)


def read_receipts(path):
    baskets = defaultdict(dict)
    dates = {}
    with open_workbook(str(path)) as book, book.get_sheet(SHEET) as sheet:
        rows = sheet.rows()
        headers = [cell.v for cell in next(rows)]
        for row in rows:
            r = dict(zip(headers, (cell.v for cell in row)))
            if r["shop_num"] != "store_43":
                raise ValueError("Unexpected store in team 15 sheet")
            if r["operation_type"] != "Приход" or r["category_1"] != "Продукты":
                continue
            if r["category_2"] not in CATEGORIES:
                continue
            receipt = r["receipt_id"]
            dates[receipt] = convert_date(r["req_doc_date_time"]).date()
            baskets[receipt][r["pn_id_external"]] = r["product_name_cleaned"]
    return baskets, dates


def hide_item(receipt, basket):
    return min(basket, key=lambda sku: hashlib.sha256((receipt + sku).encode()).digest())


def evaluate(model, baskets, dates):
    records = []
    for receipt, basket in sorted(baskets.items()):
        day = dates[receipt]
        if len(basket) < 2 or not VALID <= day < END:
            continue
        target = hide_item(receipt, basket)
        visible = sorted(basket.keys() - {target})
        for method in ("popularity", "pair_rules"):
            recs = model.recommend(visible, k=max(KS), use_rules=(method == "pair_rules"))
            records.append({
                "period": "validation" if day < TEST else "test", "method": method,
                "receipt_id": receipt, "input_basket": visible, "target": target,
                "recommended_items": [s.item for s in recs], "scores": [s.score for s in recs],
                "sources": [s.source for s in recs], "anchors": [s.anchor for s in recs],
            })
    return records


def metrics(records, model, *, catalogs=None):
    groups = defaultdict(list)
    for row in records:
        groups[row["period"], row["method"]].append(row)
    result = []
    for (period, method), group in sorted(groups.items()):
        n = len(group)
        for k in KS:
            hits = 0
            reciprocal = discounted = 0.0
            exposed = set()
            for row in group:
                top = row["recommended_items"][:k]
                exposed.update(top)
                if row["target"] in top:
                    rank = top.index(row["target"]) + 1
                    hits += 1
                    reciprocal += 1 / rank
                    discounted += 1 / log2(1 + rank)
            # One hidden relevant item per basket: AP equals reciprocal rank.
            result.append({
                "period": period, "method": method, "k": k, "queries": n, "hits": hits,
                "precision": hits / (k * n), "recall": hits / n, "hit_rate": hits / n,
                "map": reciprocal / n, "mrr": reciprocal / n, "ndcg": discounted / n,
                "catalog_coverage": len(exposed) / (len(model.counts) if catalogs is None else len(catalogs[period, method])),
                "unseen_targets": sum(not r["known_target"] if "known_target" in r else r["target"] not in model.counts for r in group),
            })
    return result


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v
                             for key, v in row.items()})


def run(output=Path("results")):
    baskets, dates = read_receipts(WORKBOOK)
    train = (items for receipt, items in baskets.items() if START <= dates[receipt] < VALID)
    model = BasketModel.fit(train)
    output.mkdir(parents=True, exist_ok=True)
    model.save(output / "basket_model.json")
    records = evaluate(model, baskets, dates)
    summary = metrics(records, model)
    write_csv(output / "metrics.csv", summary)
    write_csv(output / "recommendations.csv", records)
    return model, summary


if __name__ == "__main__":
    trained, summary = run()
    print(f"Training receipts: {trained.train_receipts}; SKUs: {len(trained.counts)}")
    for row in summary:
        if row["k"] == 5:
            print(row["period"], row["method"], row["hits"], "/", row["queries"],
                  f'HitRate@5 = {row["hit_rate"]:.2%}')
