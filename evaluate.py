"""Reproduce the team 15 supermarket basket-completion experiment."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from zipfile import BadZipFile

from pyxlsb import convert_date, open_workbook


DEFAULT_BOOK = Path(__file__).resolve().parent / "materials" / "датасеты для команд 15-16.xlsb"
SHEET = "15_supermarket_2"
TRAIN_START = date(2026, 5, 1)
SEPTEMBER_START = date(2026, 9, 1)
OCTOBER_START = date(2026, 10, 1)
TEST_END = date(2026, 11, 1)
MIN_PAIR_COUNT = 3
CUTOFFS = (3, 5)

REQUIRED_COLUMNS = (
    "receipt_id", "pn_id_external", "req_doc_date_time",
    "operation_type", "category_1", "category_2",
)
FOOD_CATEGORIES = {
    "Бакалейные товары",
    "Хлеб и выпечка",
    "Молочная гастрономия",
    "Овощи",
    "Фрукты и ягоды",
    "Шоколад и шоколадные изделия",
    "Мучные кондитерские изделия",
    "Замороженные продукты",
    "Яйца",
}


@dataclass
class Basket:
    day: date
    items: set[str] = field(default_factory=set)


def load_baskets(path):
    baskets = {}
    with open_workbook(str(path)) as workbook:
        if SHEET not in workbook.sheets:
            raise ValueError(f"В книге отсутствует лист «{SHEET}».")
        with workbook.get_sheet(SHEET) as sheet:
            rows = sheet.rows(sparse=True)
            headers = [cell.v for cell in next(rows, [])]
            invalid_columns = [column for column in REQUIRED_COLUMNS if headers.count(column) != 1]
            if invalid_columns:
                raise ValueError(f"Столбцы отсутствуют или повторяются: {', '.join(invalid_columns)}.")
            positions = [headers.index(column) for column in REQUIRED_COLUMNS]

            for row in rows:
                receipt, item, timestamp, operation, group, category = (row[i].v for i in positions)
                if operation != "Приход" or group != "Продукты" or category not in FOOD_CATEGORIES:
                    continue
                day = convert_date(timestamp)
                if not receipt or not item or day is None:
                    raise ValueError(f"Строка {row[0].r + 1}: нужен ID чека, ID товара и дата.")
                day = day.date()
                basket = baskets.setdefault(receipt, Basket(day))
                if basket.day != day:
                    raise ValueError(f"Строка {row[0].r + 1}: у одного чека разные даты.")
                basket.items.add(item)
    return baskets


class Recommender:
    def __init__(self, baskets):
        counts = Counter()
        pairs = Counter()
        for products in baskets:
            counts.update(products)
            pairs.update(combinations(sorted(products), 2))
        self.popular = sorted(counts, key=lambda item: (-counts[item], item))
        self.priority = {item: rank for rank, item in enumerate(self.popular)}
        self.rules = defaultdict(dict)
        for (first, second), count in pairs.items():
            if count >= MIN_PAIR_COUNT:
                self.rules[first][second] = count / counts[first]
                self.rules[second][first] = count / counts[second]

    def recommend(self, visible, limit, *, use_rules):
        scores = {}
        if use_rules:
            for anchor in visible:
                for candidate, score in self.rules.get(anchor, {}).items():
                    if candidate not in visible:
                        scores[candidate] = max(score, scores.get(candidate, 0))
        ranked = sorted(scores, key=lambda item: (-scores[item], self.priority[item]))[:limit]
        for item in self.popular:
            if len(ranked) == limit:
                break
            if item not in visible and item not in scores:
                ranked.append(item)
        return ranked


@dataclass
class Metrics:
    hits: int = 0
    reciprocal_rank: float = 0.0
    recommended: set[str] = field(default_factory=set)

    def record(self, target, recommendations):
        self.recommended.update(recommendations)
        if target in recommendations:
            self.hits += 1
            self.reciprocal_rank += 1 / (recommendations.index(target) + 1)


def hidden_item(receipt, items):
    def order(item):
        return sha256((receipt + item).encode("utf-8")).digest(), item

    return min(items, key=order)


def evaluate(model, baskets):
    results = {(use_rules, k): Metrics() for use_rules in (False, True) for k in CUTOFFS}
    total = unseen = 0
    for receipt, basket in baskets:
        if len(basket.items) < 2:
            continue
        total += 1
        target = hidden_item(receipt, basket.items)
        unseen += target not in model.priority
        visible = basket.items - {target}
        for use_rules in (False, True):
            recommendations = model.recommend(visible, max(CUTOFFS), use_rules=use_rules)
            for k in CUTOFFS:
                results[use_rules, k].record(target, recommendations[:k])
    return total, unseen, results


def show_results(label, model, baskets):
    total, unseen, results = evaluate(model, baskets)
    print(f"\n{label} — {total} корзин, {unseen} скрытых товаров вне обучающего каталога")
    if not total:
        return
    print(f"{'Метод':25} {'K':>2} {'Попадания':>12} {'Hit Rate':>9} {'MAP':>8} {'Покрытие':>9}")
    for (use_rules, k), metrics in results.items():
        name = "Парные правила" if use_rules else "Популярность"
        hits = f"{metrics.hits}/{total}"
        print(
            f"{name:25} {k:2} {hits:>12} {metrics.hits / total:9.2%} "
            f"{metrics.reciprocal_rank / total:8.2%} "
            f"{len(metrics.recommended) / len(model.popular):9.2%}"
        )


def main():
    parser = argparse.ArgumentParser(description=f"Офлайн-проверка рекомендаций на листе {SHEET}.")
    parser.add_argument("workbook", nargs="?", type=Path, default=DEFAULT_BOOK, help="Путь к книге XLSB")
    args = parser.parse_args()
    try:
        baskets = load_baskets(args.workbook)
    except (OSError, BadZipFile, KeyError, ValueError, OverflowError) as error:
        parser.error(f"Ошибка чтения «{args.workbook}»: {error}")

    train = [basket.items for basket in baskets.values() if TRAIN_START <= basket.day < SEPTEMBER_START]
    if not train:
        parser.error("В мае–августе нет обучающих чеков с выбранными товарами.")
    model = Recommender(train)
    print(f"Обучение: {len(train)} чеков, {len(model.popular)} товаров")
    for label, start, end in (
        ("Сентябрь", SEPTEMBER_START, OCTOBER_START),
        ("Октябрь", OCTOBER_START, TEST_END),
    ):
        show_results(label, model, (
            (receipt, basket) for receipt, basket in baskets.items() if start <= basket.day < end
        ))


if __name__ == "__main__":
    main()
