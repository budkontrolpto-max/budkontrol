#!/usr/bin/env python3
"""Збирає розділ «Новини нормування» (/novyny/) з файлів _novyny/*.md.

Формат файлу _novyny/РРРР-ММ-ДД-slug.md:

    ---
    date: 2026-12-17
    slug: 2026-12-17-sverdlovyny-bez-dozvolu
    title: Заголовок H1 на сторінці
    seo_title: Заголовок для пошуку, до 65 символів
    description: Опис для пошуку, до 155 символів
    lead: Вступний абзац під заголовком
    ---
    Markdown-текст статті (## і ### заголовки, списки, таблиці, **жирний**, [посилання](url)).

Запуск: python3 _tools/build_novyny.py
Сторінки, стилі, меню і підвал беруться з наявної статті сайту, тож оформлення збігається.
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

try:
    import markdown
except ImportError:  # pragma: no cover
    sys.exit("Потрібен пакет markdown: pip install markdown")

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_novyny"
OUT = ROOT / "novyny"
SITE = "https://budkontrol.com.ua"
TEMPLATE_PAGE = ROOT / "statti" / "chomu-tekhnahliad-povertaie-akty" / "index.html"
MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
          "серпня", "вересня", "жовтня", "листопада", "грудня"]
REQUIRED = ["date", "slug", "title", "seo_title", "description", "lead"]

CSP = ("default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; base-uri 'none'; "
       "form-action 'none'; object-src 'none'; upgrade-insecure-requests")

EXTRA_CSS = (".prose table{font-size:15px}.prose blockquote{margin:16px 0;padding:12px 16px;"
             "background:var(--card);border-left:6px solid var(--yel);border-radius:4px}"
             ".newslist{list-style:none;padding:0;margin:0}.newslist li{padding:18px 0;"
             "border-bottom:1px solid var(--line)}.newslist time{display:block;font-size:14px;"
             "color:var(--mute);margin-bottom:4px}.newslist h2{font-size:clamp(22px,2.6vw,28px);"
             "margin-bottom:6px}.newslist p{color:var(--mute);margin:0}")

RELATED = ('<ul class="related"><li><a href="/akty-prykhovanykh-robit/">Акти прихованих робіт</a></li>'
           '<li><a href="/zahalnyi-zhurnal-robit/">Загальний журнал робіт</a></li>'
           '<li><a href="/zhurnal-vkhidnoho-kontroliu/">Журнал вхідного контролю</a></li>'
           '<li><a href="/perevirka-vykonavchoi-dokumentatsii/">Перевірка виконавчої документації</a></li>'
           '<li><a href="/statti/">Статті</a></li></ul>')


# Теми для автоматичних посилань «Дивіться також», коли в статті немає поля related
TOPICS = [
    ("/vykonavcha-dokumentatsiia-ukryttia/", "Виконавча документація на укриття", ["укритт", "захисн споруд", "сховищ"]),
    ("/vykonavcha-dokumentatsiia-dorohy/", "Виконавча документація на дороги і тротуари", ["асфальт", "дорог"]),
    ("/vykonavcha-dokumentatsiia-merezhi/", "Виконавча документація на зовнішні мережі", ["свердловин", "тепломереж", "теплових мереж", "водопровід", "водопостачан", "каналізац", "трубопровод"]),
    ("/vykonavcha-dokumentatsiia-pokrivlia/", "Виконавча документація на покрівлю", ["покрівл"]),
    ("/zhurnal-betonnykh-robit/", "Журнал бетонних робіт", [r"(?<!асфальто)бетон"]),
    ("/pvr/", "Проєкт виконання робіт (ПВР)", ["пвр", "проєкт виконання робіт", "проєкту виконання робіт"]),
]


def related_html(a) -> str:
    """Поле related у front matter: «/url/ Назва | /url/ Назва». Ці посилання йдуть першими, далі загальні."""
    items = []
    if not a.get("related", "").strip():
        text = (a["title"] + " " + re.sub(r"<[^>]+>", " ", a["body"])).lower()
        scores = []
        for url, name, keys in TOPICS:
            n = sum(len(re.findall(k, text)) for k in keys)
            if n >= 3:
                scores.append((n, url, name))
        for n, url, name in sorted(scores, reverse=True)[:3]:
            items.append(f'<li><a href="{url}">{esc(name)}</a></li>')
    for part in a.get("related", "").split("|"):
        part = part.strip()
        if part:
            url, _, name = part.partition(" ")
            items.append(f'<li><a href="{esc(url)}">{esc(name.strip())}</a></li>')
    used = {re.search(r'href="([^"]+)"', i).group(1) for i in items}
    base = [li for li in re.findall(r"<li>.*?</li>", RELATED) if re.search(r'href="([^"]+)"', li).group(1) not in used]
    return '<ul class="related">' + "".join(items + base) + "</ul>"


def ua_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def parse(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{path.name}: немає блоку --- на початку")
    meta = {}
    for line in m.group(1).splitlines():
        if line.strip():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        raise ValueError(f"{path.name}: бракує полів {missing}")
    if not re.fullmatch(r"[a-z0-9-]+", meta["slug"]):
        raise ValueError(f"{path.name}: slug лише латиниця, цифри і дефіс")
    meta["date"] = date.fromisoformat(meta["date"])
    if len(meta["seo_title"]) > 70:
        print(f"Увага: {path.name}: seo_title довший за 70 символів", file=sys.stderr)
    if len(meta["description"]) > 160:
        print(f"Увага: {path.name}: description довший за 160 символів", file=sys.stderr)
    body = markdown.markdown(m.group(2), extensions=["tables", "sane_lists"], output_format="html")
    body = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', body)
    meta["body"] = body
    meta["src"] = path.name
    return meta


def template_parts():
    s = TEMPLATE_PAGE.read_text(encoding="utf-8")
    head_assets = s[s.index('<link rel="icon"'):s.index("</style>")] + EXTRA_CSS + "\n</style>\n</head>\n"
    body_start = s[s.index("<body>"):s.index('<main id="main">')]
    footer = s[s.index("</main>"):]
    return head_assets, body_start, footer


def page(head_assets, body_start, footer, *, title, description, url, og_type, ld, main_html):
    return (
        '<!DOCTYPE html>\n<html lang="uk">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{esc(title)}</title>\n"
        f'<meta name="description" content="{esc(description)}">\n'
        '<meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large">\n'
        '<meta name="referrer" content="strict-origin-when-cross-origin">\n'
        '<meta name="theme-color" content="#1d2024">\n'
        f'<link rel="canonical" href="{url}">\n'
        f'<meta property="og:title" content="{esc(title)}">\n'
        f'<meta property="og:description" content="{esc(description)}">\n'
        f'<meta property="og:url" content="{url}">\n'
        f'<meta property="og:type" content="{og_type}">\n'
        '<meta property="og:locale" content="uk_UA">\n'
        '<meta property="og:site_name" content="БудКонтроль">\n'
        f'<meta property="og:image" content="{SITE}/og-image.png">\n'
        '<meta property="og:image:width" content="1200">\n'
        '<meta property="og:image:height" content="630">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta name="twitter:image" content="{SITE}/og-image.png">\n'
        f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>\n'
        + head_assets + body_start + '<main id="main">\n' + main_html + "\n" + footer
    )


def article_html(a):
    crumb = esc(a["title"] if len(a["title"]) < 60 else a["title"][:57].rstrip() + "…")
    return (
        '<header class="band"><div class="wrap"><p class="crumbs"><a href="/">БудКонтроль</a> / '
        f'<a href="/novyny/">Новини нормування</a> / {crumb}</p>'
        f'<h1>{esc(a["title"])}</h1>'
        f'<p class="crumbs mt16"><time datetime="{a["date"].isoformat()}">{ua_date(a["date"])}</time></p>'
        f'<p class="lead">{esc(a["lead"])}</p></div></header>\n'
        f'<section class="band zone"><div class="wrap prose">{a["body"]}</div></section>\n'
        '<section class="band"><div class="wrap prose"><h2>Потрібна виконавча документація?</h2>'
        '<p>Підготуємо загальний журнал робіт, журнал вхідного контролю, акти прихованих робіт і перевіримо '
        'готову документацію перед здачею об\'єкта чи перевіркою. Працюємо дистанційно по всій Україні.</p>'
        '<div class="ctabox"><a class="btn pri" href="/#contact">Залишити заявку</a>'
        '<a class="btn sec" href="https://t.me/budkontrol_bot?start=novyny" target="_blank" rel="noopener">'
        'Написати в Telegram</a></div>'
        f'<h3>Дивіться також</h3>{related_html(a)}</div></section>'
    )


def build():
    head_assets, body_start, footer = template_parts()
    items = sorted((parse(p) for p in SRC.glob("*.md")), key=lambda a: (a["date"], a["slug"]), reverse=True)
    slugs = [a["slug"] for a in items]
    if len(slugs) != len(set(slugs)):
        sys.exit("Помилка: повторюється slug")

    OUT.mkdir(exist_ok=True)
    for a in items:
        url = f"{SITE}/novyny/{a['slug']}/"
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "NewsArticle", "headline": a["title"], "description": a["description"],
             "inLanguage": "uk", "mainEntityOfPage": url,
             "datePublished": a["date"].isoformat(), "dateModified": a["date"].isoformat(),
             "image": f"{SITE}/og-image.png",
             "author": {"@type": "Organization", "name": "БудКонтроль", "url": SITE + "/"},
             "publisher": {"@type": "Organization", "name": "БудКонтроль"}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "БудКонтроль", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Новини нормування", "item": SITE + "/novyny/"},
                {"@type": "ListItem", "position": 3, "name": a["title"], "item": url}]}]}
        d = OUT / a["slug"]
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(
            page(head_assets, body_start, footer, title=a["seo_title"] + " — БудКонтроль",
                 description=a["description"], url=url, og_type="article", ld=ld,
                 main_html=article_html(a)), encoding="utf-8")

    # Прибрати сторінки, для яких більше немає джерела
    for d in OUT.iterdir():
        if d.is_dir() and d.name not in slugs:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()

    lis = "".join(
        f'<li><time datetime="{a["date"].isoformat()}">{ua_date(a["date"])}</time>'
        f'<h2><a href="/novyny/{a["slug"]}/">{esc(a["title"])}</a></h2><p>{esc(a["description"])}</p></li>'
        for a in items)
    list_url = f"{SITE}/novyny/"
    list_desc = ("Щоденні зміни в будівельному нормуванні України: ДБН, ДСТУ, постанови Кабміну, "
                 "кошторисні норми, ДІАМ і ЄДЕССБ. Що вони означають для виконавчої документації.")
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "name": "Новини будівельного нормування", "url": list_url,
         "inLanguage": "uk", "description": list_desc},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "БудКонтроль", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Новини нормування", "item": list_url}]}]}
    main_html = (
        '<header class="band"><div class="wrap"><p class="crumbs"><a href="/">БудКонтроль</a> / Новини нормування</p>'
        '<h1>Зміни в будівельному нормуванні</h1><p class="lead mt16">Нові ДБН і ДСТУ, постанови Кабміну, '
        'зміни кошторисних норм, рішення ДІАМ і ЄДЕССБ. До кожної новини пояснюємо, що вона означає для '
        'журналів, актів прихованих робіт і перевірок.</p>'
        '<div class="ctabox"><a class="btn sec" href="/statti/">Статті про виконавчу документацію</a></div></div></header>\n'
        f'<section class="band zone"><div class="wrap prose"><ul class="newslist">{lis}</ul></div></section>\n'
        f'<section class="band"><div class="wrap prose"><h2>Послуги</h2>{RELATED}'
        '<div class="ctabox"><a class="btn pri" href="/#contact">Залишити заявку</a></div></div></section>')
    (OUT / "index.html").write_text(
        page(head_assets, body_start, footer, title="Новини будівельного нормування — БудКонтроль",
             description=list_desc, url=list_url, og_type="website", ld=ld, main_html=main_html),
        encoding="utf-8")

    # sitemap.xml: прибрати старі записи /novyny/ і додати актуальні
    sm_path = ROOT / "sitemap.xml"
    sm = sm_path.read_text(encoding="utf-8")
    sm = re.sub(r"\s*<url><loc>https://budkontrol\.com\.ua/novyny/[^<]*</loc>.*?</url>", "", sm)
    newest = items[0]["date"].isoformat() if items else date.today().isoformat()
    add = f'\n  <url><loc>{list_url}</loc><lastmod>{newest}</lastmod></url>' + "".join(
        f'\n  <url><loc>{SITE}/novyny/{a["slug"]}/</loc><lastmod>{a["date"].isoformat()}</lastmod></url>'
        for a in items)
    sm = sm.replace("\n</urlset>", add + "\n</urlset>")
    sm_path.write_text(sm, encoding="utf-8")

    build_statti(head_assets, body_start, footer)

    # Кнопка «Новини» у верхньому меню всіх сторінок: дата останнього оновлення
    if items:
        d = items[0]["date"]
        link = (f'<a class="nws" href="/novyny/" title="Оновлено {ua_date(d)}">Новини'
                f'<small><time datetime="{d.isoformat()}">{d.day:02d}.{d.month:02d}</time></small></a>')
        pat = re.compile(r'<a class="nws" href="/novyny/"[^>]*>.*?</a>', re.S)
        changed = 0
        for f in ROOT.rglob("*.html"):
            if any(part.startswith((".", "_")) for part in f.relative_to(ROOT).parts):
                continue
            s = f.read_text(encoding="utf-8")
            s2 = pat.sub(link, s)
            if s2 != s:
                f.write_text(s2, encoding="utf-8")
                changed += 1
        print(f"Дату в меню оновлено на сторінках: {changed}")
    print(f"Зібрано новин: {len(items)}")


def build_statti(head_assets, body_start, footer):
    """Статті з _statti/*.md → /statti/<slug>/ (той самий формат файлу, що й новини).
    Посилання на статтю в /statti/index.html додається вручну один раз."""
    src = ROOT / "_statti"
    if not src.exists():
        return
    sm_path = ROOT / "sitemap.xml"
    sm = sm_path.read_text(encoding="utf-8")
    for a in (parse(p) for p in sorted(src.glob("*.md"))):
        url = f"{SITE}/statti/{a['slug']}/"
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "Article", "headline": a["title"], "description": a["description"],
             "inLanguage": "uk", "mainEntityOfPage": url,
             "datePublished": a["date"].isoformat(), "dateModified": a.get("updated", a["date"].isoformat()),
             "image": f"{SITE}/og-image.png",
             "author": {"@type": "Organization", "name": "БудКонтроль", "url": SITE + "/"},
             "publisher": {"@type": "Organization", "name": "БудКонтроль"}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "БудКонтроль", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Статті", "item": SITE + "/statti/"},
                {"@type": "ListItem", "position": 3, "name": a["title"], "item": url}]}]}
        main_html = article_html(a).replace(
            '<a href="/novyny/">Новини нормування</a>', '<a href="/statti/">Статті</a>', 1)
        d = ROOT / "statti" / a["slug"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            page(head_assets, body_start, footer, title=a["seo_title"] + " — БудКонтроль",
                 description=a["description"], url=url, og_type="article", ld=ld, main_html=main_html),
            encoding="utf-8")
        lastmod = a.get("updated", a["date"].isoformat())
        entry = f"<url><loc>{url}</loc><lastmod>{lastmod}</lastmod></url>"
        sm, n = re.subn(rf"<url><loc>{re.escape(url)}</loc>.*?</url>", entry, sm)
        if not n:
            sm = sm.replace("\n</urlset>", f"\n  {entry}\n</urlset>")
    sm_path.write_text(sm, encoding="utf-8")


def fix_csp_hashes():
    """Перераховує sha256 вбудованих <script> у CSP. Без цього браузер блокує скрипт після будь-якої правки
    (форма заявки і зразки на головній перестають працювати)."""
    import base64, hashlib
    for f in ROOT.glob("**/*.html"):
        if any(part.startswith("_") or part == ".git" for part in f.relative_to(ROOT).parts):
            continue
        s = f.read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", s, re.S)
        if not scripts or "script-src 'sha256-" not in s:
            continue
        hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(js.encode()).digest()).decode() + "'"
                          for js in scripts)
        new = re.sub(r"script-src (?:'sha256-[^']+'\s*)+", "script-src " + hashes + " ", s, count=1)
        new = new.replace("script-src " + hashes + " ;", "script-src " + hashes + ";")
        if new != s:
            f.write_text(new, encoding="utf-8")
            print(f"CSP-хеш скрипта оновлено: {f.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
    fix_csp_hashes()
