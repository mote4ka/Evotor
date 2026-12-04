"""Descriptive statistics for all positions on the team sheet, before modelling filters."""

from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
from statistics import median

from pyxlsb import convert_date, open_workbook
from benchmark import SHEET, WORKBOOK


def profile():
    receipts = {}
    seen_rows = set()
    duplicates = 0
    missing = Counter()
    category_sales = Counter()
    items = set()
    days = set()
    anomalies = Counter()
    line_counts = Counter()
    with open_workbook(str(WORKBOOK)) as book, book.get_sheet(SHEET) as sheet:
        rows = sheet.rows()
        headers = [c.v for c in next(rows)]
        for row in rows:
            values = tuple(c.v for c in row)
            r = dict(zip(headers, values))
            duplicates += values in seen_rows
            seen_rows.add(values)
            missing.update(h for h in headers if r[h] is None or r[h] == '')
            op = r['operation_type']
            line_counts[op] += 1
            date_time = convert_date(r['req_doc_date_time'])
            days.add(date_time.date())
            sku = r['pn_id_external']
            items.add(sku)
            amount = Decimal(str(r['line_total'])).quantize(Decimal('.01'))
            anomalies['nonpositive_quantity'] += r['quantity'] <= 0
            anomalies['nonpositive_price'] += r['unit_price'] <= 0
            receipt = receipts.setdefault(r['receipt_id'], [op, date_time, r['pay_method'], set(), Decimal(0)])
            if receipt[:3] != [op, date_time, r['pay_method']]:
                raise ValueError('Inconsistent receipt header')
            receipt[3].add(sku)
            receipt[4] += amount
            if op == 'Приход':
                category_sales[r['category_2']] += amount
    months = defaultdict(list)
    sizes, payments, hours = Counter(), Counter(), Counter()
    totals = []
    for op, stamp, pay, skus, amount in receipts.values():
        if op == 'Приход':
            months[stamp.strftime('%Y-%m')].append(amount)
            sizes[len(skus)] += 1
            payments[pay] += 1
            hours[stamp.hour] += 1
            totals.append(amount)
    ordered = sorted(totals)
    return dict(lines=dict(line_counts), receipts=len(receipts), products=len(items), days=len(days),
                purchases=len(totals), returns=len(receipts)-len(totals), duplicate_rows=duplicates,
                missing=dict(missing), anomalies=anomalies, mean=float(sum(totals)/len(totals)),
                median=float(median(totals)), min=float(min(totals)), max=float(max(totals)),
                p99=float(ordered[(99*len(ordered)+99)//100-1]),
                months={m: [len(v), float(sum(v))] for m, v in sorted(months.items())},
                sizes=sizes, payments=payments, hours=hours,
                category_sales={k:float(v) for k,v in category_sales.most_common(5)})


if __name__ == '__main__':
    out = Path('results/final/eda.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(profile(), ensure_ascii=False, indent=2, sort_keys=True) + '\n')
