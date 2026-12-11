#!/usr/bin/env python3
"""Собирает public/ для GitLab Pages из data/domains.csv.

Запуск: python3 -I build.py (из корня репозитория).
Большие файлы датасета не кладём в репозиторий, ссылки ведут в S3 PR-CY.
"""
import csv
import html
import json
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "public")

SITE_URL = "https://costeels.github.io/ai-citations/"
REPO_URL = "https://github.com/costeels/ai-citations"
S3 = "https://selstorage.pr-cy.ru/research/datasets/ai-citations-2026-11-20/"
ARTICLE = "https://pr-cy.ru/news/p/10760-ai-citations-alice-google-research"
TOOL = "https://pr-cy.ru/ai-serp/"

NICHES = [
    ("medicine", "Медицина"),
    ("finance", "Финансы"),
    ("ecommerce", "Электроника и техника"),
    ("realty", "Недвижимость и ремонт"),
    ("auto", "Авто"),
    ("travel", "Туризм"),
    ("education", "Образование"),
    ("legal", "Юридические вопросы"),
]
ENGINES = [("google_ai_overview", "Google AI Overview"), ("yandex_alice", "Алиса")]
TYPES = {
    "business": "сайт компании",
    "aggregator": "каталог, сравнение",
    "marketplace": "маркетплейс",
    "media": "СМИ",
    "ugc": "UGC, видео",
    "gov": "госсайт",
    "wiki": "вики",
    "reference": "правовая база, справочник",
}
FILES = [
    ("queries", 5000, "запросы: ниша, интент, частотность, статус по каждому срезу"),
    ("answers", 13965, "ответы нейросетей целиком, в Markdown"),
    ("sources", 119644, "ссылки-источники с позицией в ответе, типом сайта и страницы"),
    ("domains", 51703, "рейтинг доменов по нишам, поисковикам и срезам"),
    ("pages", 54563, "процитированные страницы, Москва, десктоп"),
]


def esc(s):
    return html.escape(str(s), quote=True)


def fmt_int(n):
    return f"{n:,}".replace(",", " ")


def load():
    rows = list(csv.DictReader(open(os.path.join(DATA, "domains.csv"), encoding="utf-8-sig")))
    return [r for r in rows if r["region"] == "Москва" and r["device"] == "desktop"]


def md5s():
    out = {}
    for line in open(os.path.join(DATA, "MD5SUMS.txt"), encoding="utf-8"):
        h, path = line.split()
        out[os.path.basename(path)] = h
    return out


def sizes():
    # размеры из локальной копии датасета, если она рядом; иначе пусто
    base = os.path.join(HERE, "..", "dataset-v2")
    out = {}
    for name, _, _ in FILES:
        for ext in ("csv", "jsonl"):
            p = os.path.join(base, f"{name}.{ext}")
            if os.path.exists(p):
                out[f"{name}.{ext}"] = os.path.getsize(p)
    return out


def human(n):
    if not n:
        return ""
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} МБ".replace(".", ",")
    return f"{n / 1024:.0f} КБ"


def build_index(rows):
    """Компактный индекс для поиска домена: доли по нишам и место в общем рейтинге."""
    totals = defaultdict(dict)
    dom = {}
    eidx = {e: i for i, (e, _) in enumerate(ENGINES)}
    nidx = {n: i for i, (n, _) in enumerate(NICHES + [("all", "Все ниши")])}
    for r in rows:
        e, n = r["engine"], r["niche"]
        totals[e][n] = int(r["answers_total"])
        d = dom.setdefault(r["domain"], {"t": r["source_type"], "c": {}, "r": {}})
        d["c"][f"{eidx[e]}{nidx[n]}"] = int(r["answers_cited"])
        if n == "all":
            d["r"][str(eidx[e])] = int(r["rank"])
    items = sorted(dom.items(), key=lambda kv: -sum(kv[1]["c"].get(f"{i}8", 0) for i in range(2)))
    return {
        "niches": [n for n, _ in NICHES] + ["all"],
        "engines": [e for e, _ in ENGINES],
        "totals": totals,
        "domains": {k: v for k, v in items},
    }


def top_tables(rows):
    by = defaultdict(list)
    for r in rows:
        by[(r["niche"], r["engine"])].append(r)
    for k in by:
        by[k].sort(key=lambda r: int(r["rank"]))
    blocks = []
    for niche, label in NICHES + [("all", "Все ниши")]:
        g = by[(niche, "google_ai_overview")][:10]
        y = by[(niche, "yandex_alice")][:10]
        gt = g[0]["answers_total"] if g else "0"
        yt = y[0]["answers_total"] if y else "0"
        trs = []
        for i in range(10):
            gr = g[i] if i < len(g) else None
            yr = y[i] if i < len(y) else None
            def cell(r):
                if not r:
                    return "<td></td><td></td>"
                share = round(float(r["share"]) * 100)
                return (f'<td class="d">{esc(r["domain"])}</td>'
                        f'<td class="n"><span class="bar" style="--w:{share}%"></span>{share}&nbsp;%</td>')
            trs.append(f"<tr><td class=\"n dim\">{i + 1}</td>{cell(gr)}{cell(yr)}</tr>")
        blocks.append(f"""
<details class="niche"{' open' if niche in ('all', 'finance') else ''}>
  <summary><h3>{esc(label)}</h3><span class="dim">ответов: Google {fmt_int(int(gt))}, Алиса {fmt_int(int(yt))}</span></summary>
  <div class="scroll"><table class="top">
    <thead><tr><th>#</th><th>Google AI Overview</th><th>Доля ответов</th><th>Алиса</th><th>Доля ответов</th></tr></thead>
    <tbody>{''.join(trs)}</tbody>
  </table></div>
</details>""")
    return "\n".join(blocks)


def files_table():
    m = md5s()
    sz = sizes()
    trs = []
    for name, n, desc in FILES:
        links = " · ".join(
            f'<a href="{S3}{name}.{ext}" download>{ext.upper()}</a> <span class="dim">{human(sz.get(f"{name}.{ext}"))}</span>'
            for ext in ("csv", "jsonl"))
        trs.append(f"""<tr><td><code>{name}</code></td><td>{esc(desc)}</td><td class="n">{fmt_int(n)}</td>
<td class="nowrap">{links}</td><td class="md5"><code>{m.get(name + '.csv', '')}</code><br><code>{m.get(name + '.jsonl', '')}</code></td></tr>""")
    return "\n".join(trs)


def jsonld():
    dist = []
    for name, _, desc in FILES:
        dist.append({"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": f"{S3}{name}.csv", "name": f"{name}.csv"})
        dist.append({"@type": "DataDownload", "encodingFormat": "application/jsonl", "contentUrl": f"{S3}{name}.jsonl", "name": f"{name}.jsonl"})
    data = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": "Кого цитируют нейросети в поиске: ответы Google AI Overview и Алисы с источниками",
        "alternateName": "AI citations in Russian search: Google AI Overview and Yandex Alice, 5000 queries",
        "description": (
            "Открытый датасет PR-CY: 5 000 популярных запросов из Вордстата в восьми нишах, "
            "13 965 ответов Google AI Overview и Алисы в поиске Яндекса с полными текстами "
            "и 119 644 ссылками-источниками. Москва и Санкт-Петербург, десктоп и мобильная выдача, ноябрь 2026."
        ),
        "url": SITE_URL,
        "sameAs": REPO_URL,
        "version": "2.0",
        "datePublished": "2026-11-20",
        "temporalCoverage": "2026-11-17/2026-11-20",
        "spatialCoverage": {"@type": "Place", "name": "Россия: Москва, Санкт-Петербург"},
        "inLanguage": "ru",
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "isAccessibleForFree": True,
        "keywords": ["генеративный поиск", "Google AI Overview", "Алиса", "Яндекс", "GEO", "источники ответов нейросетей", "цитирование"],
        "creator": {"@type": "Organization", "name": "PR-CY", "url": "https://pr-cy.ru/"},
        "citation": ARTICLE,
        "distribution": dist,
        "variableMeasured": ["answers_cited", "answers_total", "share", "position", "source_type", "page_type"],
    }
    return json.dumps(data, ensure_ascii=False, indent=1)


def main():
    rows = load()
    os.makedirs(OUT, exist_ok=True)
    idx = build_index(rows)
    with open(os.path.join(OUT, "domains-msk-desktop.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    page = (tpl.replace("{{TOP_TABLES}}", top_tables(rows))
               .replace("{{FILES}}", files_table())
               .replace("{{JSONLD}}", jsonld())
               .replace("{{S3}}", S3)
               .replace("{{ARTICLE}}", ARTICLE)
               .replace("{{TOOL}}", TOOL)
               .replace("{{REPO}}", REPO_URL)
               .replace("{{SITE}}", SITE_URL)
               .replace("{{NICHES_JSON}}", json.dumps(dict(NICHES + [("all", "Все ниши")]), ensure_ascii=False))
               .replace("{{TYPES_JSON}}", json.dumps(TYPES, ensure_ascii=False)))
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(page)
    open(os.path.join(OUT, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
    open(os.path.join(OUT, "sitemap.xml"), "w").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{SITE_URL}</loc><lastmod>2026-12-11</lastmod></url></urlset>\n")
    print("ok", len(idx["domains"]), "domains")


if __name__ == "__main__":
    main()
