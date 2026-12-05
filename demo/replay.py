"""Generate the offline checkout demo from the held-out test examples."""

import json
from datetime import date
from html import escape
from pathlib import Path
from string import Template


TEMPLATE = Path(__file__).with_name("replay_template.html")
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
DEMO_ORDER = {"Точное первое место": 0, "Промах по известному товару": 1}


def item_count(count):
    if 11 <= count % 100 <= 14:
        word = "товаров"
    else:
        word = {1: "товар", 2: "товара", 3: "товара", 4: "товара"}.get(count % 10, "товаров")
    return f"{count} {word}"


def recommendation(candidate, position, matched):
    source = candidate["source"]
    if source == "rule":
        reason = f'Встречался вместе с «{candidate["anchor"]}»'
        score_label = "Доля обучающих чеков с указанным товаром"
    elif source == "neighbours":
        reason = "По голосам похожих чеков"
        score_label = "Доля взвешенных голосов похожих чеков"
    else:
        reason = "Популярный товар"
        score_label = "Доля всех чеков в истории популярности"
    score = f'{candidate["score"]:.1%}'.replace(".", ",")
    match_attr = ' data-match' if matched else ''
    match_label = '<span class="match-label" hidden>Товар из чека</span>' if matched else ''
    return f"""<li class="recommendation"{match_attr}>
        <span class="position" aria-hidden="true">{position:02d}</span>
        <div class="recommendation-copy">
          <strong>{escape(candidate["item"])}</strong>{match_label}
          <span class="reason">{escape(reason)}</span>
        </div>
        <span class="score"><span class="sr-only">{score_label}: </span>{score}</span>
      </li>"""


def render_example(example, number):
    day = date.fromisoformat(example["day"])
    day_label = f"{day.day} {MONTHS[day.month - 1]} {day.year}"
    basket = "".join(f"<li>{escape(name)}</li>" for name in example["visible"])
    rank = example["rank"]
    suggestions = "".join(
        recommendation(candidate, position, position == rank)
        for position, candidate in enumerate(example["top"], start=1)
    )
    if rank:
        verdict = "Попадание"
        result = f"Товар был на {rank}-м месте среди рекомендаций."
    else:
        verdict = "Промах"
        result = "Товара не было среди рекомендаций."
    first_item = example["visible"][0] if example["visible"] else "Пустая корзина"
    basket_count = item_count(len(example["visible"]))
    label = f"Чек {number:02d}"
    selected = number == 1
    button = f"""<button type="button" class="receipt-button" aria-pressed="{str(selected).lower()}"
        aria-controls="receipt-{number}" aria-label="{label}, {escape(first_item)}">
        <span class="receipt-number" aria-hidden="true">{number:02d}</span>
        <span class="receipt-copy"><strong title="{escape(first_item)}">{escape(first_item)}</strong>
          <span>{basket_count}</span></span>
        <span class="chevron" aria-hidden="true"></span>
      </button>"""
    hidden = '' if selected else ' hidden'
    basket_content = f'<ul class="basket-list">{basket}</ul>' if basket else '<p class="empty">Корзина пуста.</p>'
    recommendations = (
        f'<ol class="recommendation-list">{suggestions}</ol>'
        if suggestions else '<p class="empty">Для этого чека нет рекомендаций.</p>'
    )
    panel = f"""<article id="receipt-{number}" aria-labelledby="heading-{number}"{hidden}>
      <header class="receipt-header">
        <h2 id="heading-{number}">{label}</h2>
        <time datetime="{day.isoformat()}">{day_label}</time>
      </header>
      <div class="receipt-grid">
        <section class="basket card" aria-labelledby="basket-{number}">
          <header class="card-header">
            <h3 id="basket-{number}">В корзине</h3>
            <span class="count">{basket_count}</span>
          </header>
          {basket_content}
        </section>
        <section class="suggestions card" aria-labelledby="suggestions-{number}">
          <header class="card-header">
            <h3 id="suggestions-{number}">Рекомендации</h3>
            <span class="count">{item_count(len(example["top"]))}</span>
          </header>
          {recommendations}
        </section>
        <details class="reveal">
          <summary><span class="show-label">Показать товар из чека</span>
            <span class="hide-label">Скрыть товар из чека</span><span class="toggle-icon" aria-hidden="true"></span>
          </summary>
          <div class="outcome">
            <p class="verdict">{verdict}</p>
            <p class="actual-item">{escape(example["target"])}</p>
            <p class="result">{result}</p>
          </div>
        </details>
      </div>
    </article>"""
    return button, panel


def build(examples, path):
    ordered = sorted(examples, key=lambda example: DEMO_ORDER.get(example["scenario"], 2))
    buttons = []
    panels = []
    for number, example in enumerate(ordered, start=1):
        button, panel = render_example(example, number)
        buttons.append(button)
        panels.append(panel)
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    empty = '<p class="empty">Тестовых чеков пока нет.</p>'
    html = template.substitute(buttons="\n".join(buttons), panels="\n".join(panels) or empty)
    Path(path).write_text(html, encoding="utf-8")


if __name__ == "__main__":
    root = TEMPLATE.resolve().parent.parent
    examples = json.loads((root / "results/final/examples.json").read_text(encoding="utf-8"))
    build(examples, root / "demo/team15_replay.html")
