"""Final calendar split and day-by-day replay for team 15, using completed days only."""

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
import json

from basket_model import BasketModel
from basket_neighbors import NeighborModel
from demo.replay import build
from benchmark import END, KS, START, WORKBOOK, hide_item, metrics, read_receipts, write_csv

VALID_START = date(2026, 9, 16)
TEST_START = date(2026, 10, 4)
METHODS = ("frozen_popularity", "frozen_rules", "daily_popularity", "daily_rules", "daily_recent_rules", "basket_neighbors")


def record(receipt, basket, day, model, method):
    target = hide_item(receipt, basket)
    visible = sorted(basket.keys() - {target})
    options = {} if method == "basket_neighbors" else {"use_rules": not method.endswith("popularity")}
    recs = model.recommend(visible, k=max(KS), **options)
    return {
        "period": "validation" if day < TEST_START else "test", "day": day.isoformat(),
        "method": method, "receipt_id": receipt, "input_basket": visible, "target": target,
        "recommended_items": [s.item for s in recs], "scores": [s.score for s in recs],
        "sources": [s.source for s in recs], "anchors": [s.anchor for s in recs],
        "known_target": target in model.counts,
    }


def replay(output=Path("results/final")):
    baskets, dates = read_receipts(WORKBOOK)
    by_day = defaultdict(list)
    for r, day in sorted(dates.items()):
        if START <= day < END:
            by_day[day].append(r)
    history = [(day, baskets[r]) for day in sorted(by_day) if day < VALID_START for r in by_day[day]]
    frozen = BasketModel.fit(b for _, b in history)
    neighbors = NeighborModel.fit(b for _, b in history)
    rows = []
    catalogs = defaultdict(set)
    names = {i: name for b in baskets.values() for i, name in b.items()}
    for day in sorted(d for d in by_day if d >= VALID_START):
        daily = BasketModel.fit(b for _, b in history)
        recent = fit_recent(history, day)
        models = (frozen, frozen, daily, daily, recent, neighbors)
        period = "validation" if day < TEST_START else "test"
        for method, model in zip(METHODS, models):
            catalogs[period, method].update(model.counts)
            for receipt in by_day[day]:
                if len(baskets[receipt]) >= 2:
                    rows.append(record(receipt, baskets[receipt], day, model, method))
        history.extend((day, baskets[r]) for r in by_day[day])

    output.mkdir(parents=True, exist_ok=True)
    summary = metrics(rows, frozen, catalogs=catalogs)
    # Choose the serving policy on validation only. A tie favours the earlier, simpler policy.
    candidates = [r for r in summary if r['period'] == 'validation' and r['k'] == 5]
    best = max(candidates, key=lambda r: (r['hits'], -METHODS.index(r['method'])))['method']
    if best == 'basket_neighbors':
        serving = neighbors
    elif best.startswith('frozen'):
        serving = frozen
    elif best == 'daily_recent_rules':
        serving = fit_recent(history, END)
    else:
        serving = BasketModel.fit(b for _, b in history)
    serving.save(output / 'model.json')
    (output / 'policy.json').write_text(json.dumps({
        'method': best, 'use_rules': not best.endswith('popularity'),
        'training_end_exclusive': (VALID_START if best.startswith('frozen') or best == 'basket_neighbors' else END).isoformat(), 'validation_start': VALID_START.isoformat(),
        'test_start': TEST_START.isoformat(), 'sheet': '15_supermarket_2',
    }, indent=2) + '\n')
    write_csv(output / 'metrics.csv', summary)
    selected = [r for r in rows if r['method'] == best]
    write_csv(output / 'recommendations.csv', selected)
    examples = select_examples(selected, names)
    (output / 'examples.json').write_text(json.dumps(examples, ensure_ascii=False, indent=2) + '\n')
    return best, summary, examples


def fit_recent(history, day):
    boundary = day - timedelta(days=30)
    return BasketModel.fit((b for _, b in history),
                           recent_baskets=(b for d, b in history if d >= boundary))


def select_examples(rows, names):
    # First chronological example for each scenario; scenarios are illustrative, not a random sample.
    examples = {}
    for r in rows:
        if r['period'] != 'test':
            continue
        top = r['recommended_items'][:5]
        rank = top.index(r['target']) + 1 if r['target'] in top else None
        if not r['known_target']:
            label = 'Новый товар'
        elif rank == 1 and r['sources'][0] != 'popularity':
            label = 'Точное первое место'
        elif rank and rank > 1:
            label = 'Попадание в пятёрку'
        elif not rank and all(s == 'popularity' for s in r['sources'][:5]):
            label = 'Популярность при отсутствии пары'
        elif not rank:
            label = 'Промах по известному товару'
        else:
            continue
        if label not in examples:
            examples[label] = dict(
                scenario=label, day=r['day'], receipt_id=r['receipt_id'],
                visible=[names[i] for i in r['input_basket']], target=names[r['target']], rank=rank,
                top=[dict(item=names[i], anchor=names.get(a), score=s, source=source)
                     for i, a, s, source in zip(top, r['anchors'][:5], r['scores'][:5], r['sources'][:5])],
            )
    return list(examples.values())


if __name__ == '__main__':
    method, summary, examples = replay()
    build(examples, Path('demo/team15_replay.html'))
    print('Selected on validation:', method)
    for row in summary:
        if row['k'] == 5:
            print(row['period'], row['method'], row['hits'], '/', row['queries'], round(row['hit_rate'], 4))
