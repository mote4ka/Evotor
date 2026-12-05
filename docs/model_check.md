# Проверка подсказок к корзине

Используем сохранённую модель команды № 15 для супермаркета `store_43`. Она обучена на 12 123 чеках с товарами из девяти продуктовых подкатегорий листа `15_supermarket_2` за 1 мая — 15 сентября 2026 года. Все примеры ниже работают на этом снимке модели. [Код модели](../basket_model.py) · [Снимок](../results/final/model.json)

Чтобы выполнить примеры и сверить фактическую выдачу с ожидаемой, запустите из корня репозитория в Python 3.10 или новее следующую команду. Достаточно стандартной библиотеки Python.

```sh
python3 -m doctest -v docs/model_check.md
```

### Обычная корзина из двух товаров

Касса передаёт артикулы. Для читаемости найдём их по названиям из каталога, затем запросим первые три дополнения к «Твиксу» и банановому печенью. Поле `item` содержит предложенный артикул, `anchor` — товар в корзине, который объясняет рекомендацию.

```pycon
>>> from basket_model import BasketModel
>>> model = BasketModel.load("results/final/model.json")
>>> sku = {name: item for item, name in model.names.items()}
>>> biscuit = sku["HELLEY Choco day ULKER сэндвич-печенье банан 28г"]
>>> cart = [sku["Твикс мал"], biscuit]
>>> top = model.recommend(cart, k=3)
>>> for s in top:
...     print(model.names[s.item], s.source, f"{s.score:.2%}", sep=" | ")
HELLEY Choco day ULKER сэндвич-печенье с карамелью 30г | rule | 38.46%
Сникерс мал | rule | 12.75%
Баунти мал | rule | 11.76%

```

Оценка карамельного печенья равна **5 / 13 = 38,46%**. В 13 обучающих чеках было банановое печенье, в пяти из них купили также карамельное. Для каждого кандидата модель выбирает наибольшую условную частоту среди правил от видимых товаров.

```pycon
>>> first = top[0]
>>> first.anchor == biscuit
True
>>> joint = model.neighbours[first.anchor][first.item]
>>> joint, model.counts[first.anchor], first.score == joint / model.counts[first.anchor]
(5, 13, True)

```

### Как популярные товары заполняют свободные места

У бананового печенья есть одно подходящее правило. При лимите в три подсказки второе и третье места занимают лидеры магазина. У подсказки с источником `popularity` поле `anchor` пустое. Её оценка — доля обучающих чеков, в которых встречался предложенный товар. Например, банан купили в 611 из 12 123 чеков.

```pycon
>>> mixed = model.recommend([biscuit], k=3)
>>> for s in mixed:
...     print(model.names[s.item], s.source, f"{s.score:.2%}", sep=" | ")
HELLEY Choco day ULKER сэндвич-печенье с карамелью 30г | rule | 38.46%
БАНАН | popularity | 5.04%
Хлеб заводской Колос | popularity | 4.90%
>>> banana = sku["БАНАН"]
>>> model.counts[banana], model.train_receipts, mixed[1].anchor is None
(611, 12123, True)
>>> assert mixed[1].score == model.counts[banana] / model.train_receipts

```

### Редкий товар, неизвестный артикул и пустая корзина

«Хлеб Столичный 410г» встретился в одном обучающем чеке. Для парного правила нужны как минимум три совместные покупки. Поэтому для этого хлеба, неизвестного артикула и пустой корзины получаем одну и ту же пару популярных рекомендаций. Если рядом с неизвестным артикулом есть знакомый товар с правилами, модель использует его.

```pycon
>>> rare = sku["Хлеб Столичный 410г"]
>>> unknown = "unknown-sku-for-model-check"
>>> assert model.counts[rare] == 1 and unknown not in model.counts
>>> for visible in ([rare], [unknown], []):
...     print([(model.names[s.item], s.source) for s in model.recommend(visible, k=2)])
[('БАНАН', 'popularity'), ('Хлеб заводской Колос', 'popularity')]
[('БАНАН', 'popularity'), ('Хлеб заводской Колос', 'popularity')]
[('БАНАН', 'popularity'), ('Хлеб заводской Колос', 'popularity')]
>>> assert model.recommend([unknown, biscuit], k=3) == mixed

```

### Исключение выбранных товаров, уникальность и лимит

Один артикул можно передать строкой или списком из одного элемента. Раньше строка разбивалась на символы, поэтому модель могла предложить уже отсканированный банан. Проверяем обе формы ввода, в том числе при выдаче только по популярности.

```pycon
>>> for use_rules in (True, False):
...     single = model.recommend(banana, k=3, use_rules=use_rules)
...     assert single == model.recommend([banana], k=3, use_rules=use_rules)
...     assert banana not in [s.item for s in single]
>>> for k in (0, 1, 3, 10):
...     suggestions = model.recommend(cart + cart, k=k)
...     items = [s.item for s in suggestions]
...     assert suggestions == model.recommend(cart, k=k)
...     assert len(items) == len(set(items)) == k
...     assert set(items).isdisjoint(cart)
>>> almost_full = set(model.counts) - {banana}
>>> [s.item for s in model.recommend(almost_full, k=5)] == [banana]
True
>>> model.recommend(set(model.counts), k=5)
[]

```

Если подходящих артикулов меньше лимита, касса получает только оставшиеся. Проверки относятся к точным SKU. Насколько часто подсказка повторяет уже выбранное семейство товаров, команда исследовала отдельно. [Проверка заменителей](../results/final/family_audit.csv)

### Сверка после исправления

Для каждого из 1 897 артикулов обучающего каталога проверили корзину из одного товара с лимитом 5, с правилами и с выдачей только по популярности. Во всех случаях строка и список дали одинаковые подсказки, выбранный SKU был исключён, а резервные позиции шли в порядке популярности.

Также сверили первые 10 подсказок с сохранённой выдачей по листу команды. Артикулы, порядок, оценки, источники и основания совпали во всех 490 корзинах валидации (16 сентября — 3 октября 2026 года) и 652 корзинах теста (4–31 октября). [Выдача по чекам](../results/final/recommendations.csv)
