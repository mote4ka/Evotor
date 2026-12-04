"""Write a self-contained HTML replay of the exact five held-out queries."""

from html import escape
from pathlib import Path


def build(examples, path):
    panels = []
    tabs = []
    for number, example in enumerate(examples):
        tabs.append(f'<button type="button" aria-pressed="{str(number == 0).lower()}" data-index="{number}">{escape(example["scenario"])}</button>')
        items = []
        for candidate in example['top']:
            source = candidate['source']
            if source == 'rule':
                why = f'{candidate["score"]:.1%} прошлых чеков с «{candidate["anchor"]}» содержали эту позицию.'
            elif source == 'neighbours':
                why = f'Доля взвешенных голосов похожих чеков: {candidate["score"]:.1%}.'
            else:
                why = f'Доля чеков в истории популярности: {candidate["score"]:.1%}.'
            items.append(f'<li><b>{escape(candidate["item"])}</b><br><span>{escape(why)}</span></li>')
        basket = ''.join(f'<li>{escape(name)}</li>' for name in example['visible'])
        outcome = f'Место в выдаче — {example["rank"]}.' if example['rank'] else 'В первую пятёрку не попал.'
        hidden = ' hidden' if number else ''
        panels.append(f'<article{hidden}><h2>{escape(example["scenario"])}</h2><p>{example["day"]} · магазин store_43</p><div class="cols"><section><h3>Видимая корзина</h3><ul>{basket}</ul></section><section><h3>Пять подсказок</h3><ol>{"".join(items)}</ol></section></div><details><summary>Открыть товар из чека</summary><p><strong>{escape(example["target"])}</strong>. {outcome}</p></details></article>')
    css = """*{box-sizing:border-box}body{margin:0;background:#f4f6f2;color:#192f2a;font:17px/1.5 system-ui,sans-serif}
main{max-width:1020px;margin:42px auto;padding:0 24px}h1{font-size:clamp(28px,5vw,47px);line-height:1.12}h2,h3{line-height:1.2}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:26px 0}button,summary{cursor:pointer;font:inherit}
button{border:1px solid #788d84;border-radius:8px;background:white;padding:7px 12px;color:#213e34}
button[aria-pressed=true]{color:white;background:#225640}article{background:white;border:1px solid #bdcbbf;padding:22px;border-radius:12px}
.cols{display:grid;grid-template-columns:1fr 1.4fr;gap:22px}li{margin:8px 0}li span{color:#425a50}summary{font-weight:bold;color:#1b6149}
details{border-top:1px solid #bdcbbf;padding-top:16px}@media(max-width:650px){.cols{grid-template-columns:1fr}main{margin:20px auto}}"""
    js = """const tabs=[...document.querySelectorAll('nav button')], panels=[...document.querySelectorAll('article')];
tabs.forEach((b,i)=>b.onclick=()=>{tabs.forEach((x,j)=>x.setAttribute('aria-pressed',String(i===j)));panels.forEach((p,j)=>p.hidden=j!==i);});"""
    Path(path).write_text('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ЧекПлюс · проверка на чеках</title><style>'+css+'</style><main><h1>Что модель предложила к покупке?</h1><p>Команда № 15. Выберите тестовую корзину, изучите выдачу модели и откройте скрытый товар.</p><nav aria-label="Примеры">' + ''.join(tabs)+'</nav>'+''.join(panels)+'</main><script>'+js+'</script></html>', encoding='utf-8')
