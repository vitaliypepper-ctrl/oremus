#!/usr/bin/env python3
"""
Щоденний збір і формування Утрені (РКЦ, українською мовою) для GitHub Pages.
Джерела:
1. credo.pro           — Утреня + Євангеліє дня
2. brewiarz.pl         — Година читань (річний цикл)
3. liturgiadelleore.it — Година читань (дворічний цикл / Ciclo biennale)
4. vangelodelgiorno.org — Коментар до Євангелія дня
Переклад і форматування: Gemini API (Google AI Studio).
"""

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

KYIV_TZ = ZoneInfo("Europe/Kyiv")

# Автоматично визначає корінь репозиторію: працює і в корені, і в папці scripts/
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent if SCRIPT_DIR.name == "scripts" else SCRIPT_DIR

UA_DAYS = [
    "Понеділок", "Вівторок", "Середа", "Четвер",
    "П’ятниця", "Субота", "Неділя",
]
UA_MONTHS_GEN = [
    "", "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
]
ROMAN_MONTHS = [
    "", "i", "ii", "iii", "iv", "v", "vi",
    "vii", "viii", "ix", "x", "xi", "xii",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uk-UA,uk;q=0.9,pl;q=0.8,it;q=0.7",
}


def fetch_html(url: str, encoding: str | None = None, timeout: int = 25) -> tuple[str, str]:
    """Повертає (final_url, html_text) або (url, '') у разі помилки."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        if encoding:
            resp.encoding = encoding
        elif not resp.encoding or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.url, resp.text
    except Exception as exc:
        print(f"[WARN] Не вдалося завантажити {url}: {exc}", file=sys.stderr)
        return url, ""


def extract_clean_text(html: str, max_chars: int = 60000) -> str:
    """Очищує HTML від службових тегів і повертає повний текст (до 60 000 символів)."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "noscript", "iframe", "form"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:max_chars]


def fetch_credo_links() -> dict[str, str]:
    """Знаходить на головній сторінці credo.pro посилання на сьогоднішню Утреню та Євангеліє."""
    _, home_html = fetch_html("https://credo.pro/")
    links = {"utrenya": "", "gospel": ""}
    if not home_html:
        return links

    soup = BeautifulSoup(home_html, "lxml")
    for a in soup.find_all("a", href=True):
        txt = a.get_text(" ", strip=True).lower()
        href = a["href"]
        if not href.startswith("http"):
            href = "https://credo.pro" + ("" if href.startswith("/") else "/") + href

        if not links["utrenya"] and ("утреня" in txt or "літургія годин" in txt):
            links["utrenya"] = href
        if not links["gospel"] and (
            "літургійні читання" in txt or "читання на" in txt or "євангеліє" in txt
        ):
            links["gospel"] = href

    # Якщо посилання веде на загальну сторінку Літургії годин — шукаємо всередині "Утреня"
    if links["utrenya"] and "utren" not in links["utrenya"].lower():
        _, lg_html = fetch_html(links["utrenya"])
        if lg_html:
            lg_soup = BeautifulSoup(lg_html, "lxml")
            for a in lg_soup.find_all("a", href=True):
                if "утреня" in a.get_text(" ", strip=True).lower():
                    href = a["href"]
                    if not href.startswith("http"):
                        href = "https://credo.pro" + ("" if href.startswith("/") else "/") + href
                    links["utrenya"] = href
                    break
    return links


def fetch_brewiarz(day: datetime.date) -> tuple[str, str]:
    """Завантажує Godzina czytań з brewiarz.pl для заданої дати."""
    rm = ROMAN_MONTHS[day.month]
    yy = str(day.year)[2:]
    ddmm = day.strftime("%d%m")

    candidates = [
        f"https://brewiarz.pl/{rm}_{yy}/{ddmm}p/godzczyt.php3",
        f"https://brewiarz.pl/{rm}_{yy}/{ddmm}/godzczyt.php3",
        f"https://brewiarz.pl/{rm}_{yy}/{ddmm}w/godzczyt.php3",
    ]
    for url in candidates:
        final_url, html = fetch_html(url, encoding="iso-8859-2")
        if html and len(html) > 1500 and "Godzina czyta" in html:
            return final_url, extract_clean_text(html)
    return candidates[0], ""


def fetch_liturgia_biennale(day: datetime.date) -> tuple[str, str]:
    """Завантажує дворічний цикл (Ciclo biennale) з liturgiadelleore.it."""
    d_str = day.strftime("%d/%m/%Y")
    url = (
        f"https://www.liturgiadelleore.it/biennale/Ciclo.php"
        f"?data={d_str}&memoriafacoltativa=false&addizionemultipla=&abbreviazione=false"
    )
    final_url, html = fetch_html(url)
    return final_url, extract_clean_text(html)


def fetch_vangelo(day: datetime.date) -> tuple[str, str]:
    """Завантажує Євангеліє та коментар з vangelodelgiorno.org."""
    url = f"https://vangelodelgiorno.org/IT/gospel/{day.isoformat()}"
    final_url, html = fetch_html(url)
    if not html or len(html) < 1000:
        final_url, html = fetch_html("https://vangelodelgiorno.org/IT/gospel")
    return final_url, extract_clean_text(html)


def build_with_gemini(day: datetime.date, raw: dict) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Не задано змінну середовища GEMINI_API_KEY. "
            "Додайте її в Settings -> Secrets and variables -> Actions."
        )

    client = genai.Client(api_key=api_key)
    date_display = f"{UA_DAYS[day.weekday()]}, {day.day} {UA_MONTHS_GEN[day.month]} {day.year}"
    biennial_year = "I" if (day.year % 2 == 1) else "II"
    # Літургійний рік починається з Адвенту (приблизно кінець листопада / грудень)
    if day.month == 12 or (day.month == 11 and day.day >= 27):
        biennial_year = "I" if ((day.year + 1) % 2 == 1) else "II"

    prompt = f"""
Ти — редактор католицької Літургії годин українською мовою (РКЦ в Україні).
Сформуй повний JSON-об'єкт для веб-сторінки Утрені на дату: {date_display} ({day.isoformat()}).

КРИТИЧНІ ПРАВИЛА ПРОТИ СКОРОЧЕНЬ:
- ЗАБОРОНЕНО скорочувати, переказувати, стискати, узагальнювати або ставити «...» чи «і т.д.» у псалмах, кантиках, читаннях, респонсоріях, Євангелії та коментарі.
- Утреня має містити ВСІ псалми дня (не лише один псалом — усі 3 псалми/кантики), з кожною строфою, «Слава Отцю...» та повними антифонами до й після кожного псалма.
- Година читань (і річний, і дворічний цикл): І читання та ІІ читання подавай повністю, без викидання абзаців, із повними респонсоріями.
- Євангеліє дня та коментар подавай у повному обсязі, що є у вхідних даних.
- Якщо вхідний текст із джерела порожній, відтвори відповідний літургійний текст максимально повно й збережи всі вірші/абзаци.

УВАЖНО ДОТРИМУЙСЯ СТРУКТУРИ:
1. УТРЕНЯ (credo.pro):
  - Розділи текст Утрені з credo.pro на дві частини:
    - `utrenya_part1_html`: Вступ ("Боже, прийди мені на допомогу..."), ГІМН, ПСАЛМОДІЯ (усі 3 псалми повністю з антифонами та "Слава Отцю"), КОРОТКЕ ЧИТАННЯ (з id="korotke"), КОРОТКИЙ РЕСПОНСОРІЙ.
    - `utrenya_part2_html`: починаючи з `<h2 class="part" id="zakhariia">АНТ. ДО ПІСНІ ЗАХАРІЇ</h2>`, Пісня Захарії (повністю, Лк 1, 68-79), Прохання, Отче наш, Молитва, Благословення (і власні молитви спомину, якщо є).
  - Зберігай літургійні рубрики у вигляді `<span class="r">В.</span>`, `<span class="r">У.</span>`, `<span class="r">*</span>`, `<span class="r">†</span>`, а заголовки частин як `<h2 class="part">...</h2>`.
2. ГОДИНА ЧИТАНЬ — РІЧНИЙ ЦИКЛ (з brewiarz.pl):
  - `readings.annual.first`: Перше читання зі Святого Письма. Подай точний український біблійний текст у перекладі о. Івана Хоменка з номерами віршів `<sup>12</sup>...`. Додай заголовок, посилання (ref), перекладений українською респонсорій (`responsory_html` і `responsory_ref`).
  - `readings.annual.second`: Друге читання (патристичне) — повний якісний богословський переклад з польської (brewiarz.pl) українською мовою + повний респонсорій.
3. ГОДИНА ЧИТАНЬ — ДВОРІЧНИЙ ЦИКЛ (з liturgiadelleore.it):
  - `readings.biennial.first`: Перше читання зі Святого Письма з дворічного циклу — точний повний український текст у перекладі о. Івана Хоменка з `<sup>...</sup>` + респонсорій.
  - `readings.biennial.second`: Друге читання (патристичне) — повний якісний переклад з італійської (liturgiadelleore.it) українською мовою + повний респонсорій.
4. ЄВАНГЕЛІЄ ДНЯ (`gospel`):
  - Візьми повний український текст Євангелія дня з credo.pro (якщо відсутній — подай повний український літургійний переклад за vangelodelgiorno.org).
5. КОМЕНТАР ДО ЄВАНГЕЛІЯ (`commentary`):
  - Повний, якісний переклад українською мовою коментаря з vangelodelgiorno.org (заголовок, автор, короткий опис автора, увесь текст коментаря у тегах `<p>...</p>`, назва твору).

Поверни ВИКЛЮЧНО валідний JSON за такою структурою (без markdown-обгортки):
{{
  "date": "{day.isoformat()}",
  "date_display": "{date_display}",
  "title": "Назва літургійного дня / спомину українською",
  "biennial_label": "Дворічний · рік {biennial_year}",
  "utrenya_part1_html": "...",
  "readings": {{
    "annual": {{
      "first": {{"source": "...", "ref": "...", "title": "...", "body_html": "...", "responsory_ref": "...", "responsory_html": "...", "note": "Біблійний текст — переклад о. Івана Хоменка."}},
      "second": {{"source": "...", "ref": "...", "title": "...", "body_html": "...", "responsory_ref": "...", "responsory_html": "...", "note": "Переклад з польської редакції Літургії годин (brewiarz.pl)."}}
    }},
    "biennial": {{
      "first": {{"source": "...", "ref": "...", "title": "...", "body_html": "...", "responsory_ref": "...", "responsory_html": "...", "note": "Біблійний текст — переклад о. Івана Хоменка."}},
      "second": {{"source": "...", "ref": "...", "title": "...", "body_html": "...", "responsory_ref": "...", "responsory_html": "...", "note": "Переклад з італійської редакції дворічного циклу (liturgiadelleore.it)."}}
    }}
  }},
  "gospel": {{"ref": "...", "body_html": "..."}},
  "commentary": {{"title": "...", "author": "...", "author_bio": "...", "body_html": "...", "work": "...", "url": "{raw['vangelo_url']}"}},
  "utrenya_part2_html": "..."
}}

--- СИРІ ДАНІ З ДЖЕРЕЛ ---
[1. CREDO.PRO — УТРЕНЯ]
{raw['credo_utrenya'] or '(не завантажено — відтвори повну стандартну Утреню для цієї дати без скорочень)'}

[2. CREDO.PRO — ЄВАНГЕЛІЄ ДНЯ]
{raw['credo_gospel'] or '(не завантажено — використай vangelodelgiorno.org)'}

[3. BREWIARZ.PL — GODZINA CZYTAN (РІЧНИЙ ЦИКЛ)]
{raw['brewiarz'] or '(не завантажено)'}

[4. LITURGIADELLEORE.IT — CICLO BIENNALE (ДВОРІЧНИЙ ЦИКЛ)]
{raw['biennale'] or '(не завантажено)'}

[5. VANGELODELGIORNO.ORG — ЄВАНГЕЛІЄ ТА КОМЕНТАР]
{raw['vangelo'] or '(не завантажено)'}
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
            max_output_tokens=32768,
        ),
    )

    data = json.loads(response.text)
    data["sources_html"] = (
        f'Утреня — <a href="{raw["credo_utrenya_url"] or "https://credo.pro/"}" target="_blank" rel="noopener">CREDO.pro</a>; '
        f'І та ІІ читання — <a href="{raw["brewiarz_url"]}" target="_blank" rel="noopener">brewiarz.pl</a>; '
        f'дворічний цикл — <a href="{raw["biennale_url"]}" target="_blank" rel="noopener">liturgiadelleore.it</a>; '
        f'Євангеліє — <a href="{raw["credo_gospel_url"] or "https://credo.pro/"}" target="_blank" rel="noopener">CREDO.pro</a>; '
        f'Коментар — <a href="{raw["vangelo_url"]}" target="_blank" rel="noopener">vangelodelgiorno.org</a>.'
    )
    return data


def update_archive(data: dict) -> None:
    archive_path = ROOT / "archive.json"
    items = []
    if archive_path.exists():
        try:
            items = json.loads(archive_path.read_text(encoding="utf-8"))
        except Exception:
            items = []

    items = [it for it in items if it.get("date") != data["date"]]
    items.insert(0, {
        "date": data["date"],
        "date_display": data.get("date_display", data["date"]),
        "title": data.get("title", ""),
    })
    items = sorted(items, key=lambda x: x["date"], reverse=True)[:90]
    archive_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Оновлення щоденної Утрені")
    parser.add_argument("--date", help="Дата у форматі YYYY-MM-DD (за замовчуванням — сьогодні за Києвом)")
    args = parser.parse_args()

    if args.date:
        target_day = datetime.date.fromisoformat(args.date)
    else:
        target_day = datetime.datetime.now(KYIV_TZ).date()

    print(f"[INFO] Оновлення Утрені на {target_day.isoformat()}...")
    print(f"[INFO] Коренева папка репозиторію: {ROOT}")

    credo_links = fetch_credo_links()
    _, credo_utrenya_html = fetch_html(credo_links["utrenya"]) if credo_links["utrenya"] else ("", "")
    _, credo_gospel_html = fetch_html(credo_links["gospel"]) if credo_links["gospel"] else ("", "")
    brewiarz_url, brewiarz_txt = fetch_brewiarz(target_day)
    biennale_url, biennale_txt = fetch_liturgia_biennale(target_day)
    vangelo_url, vangelo_txt = fetch_vangelo(target_day)

    raw = {
        "credo_utrenya_url": credo_links["utrenya"],
        "credo_gospel_url": credo_links["gospel"],
        "credo_utrenya": extract_clean_text(credo_utrenya_html),
        "credo_gospel": extract_clean_text(credo_gospel_html),
        "brewiarz_url": brewiarz_url,
        "brewiarz": brewiarz_txt,
        "biennale_url": biennale_url,
        "biennale": biennale_txt,
        "vangelo_url": vangelo_url,
        "vangelo": vangelo_txt,
    }

    print(
        "[INFO] Обсяг завантажених текстів (символів): "
        f"credo_utrenya={len(raw['credo_utrenya'])}, "
        f"credo_gospel={len(raw['credo_gospel'])}, "
        f"brewiarz={len(raw['brewiarz'])}, "
        f"biennale={len(raw['biennale'])}, "
        f"vangelo={len(raw['vangelo'])}"
    )

    data = build_with_gemini(target_day, raw)

    # Збереження у today.json та архів d/YYYY-MM-DD.json
    day_dir = ROOT / "d"
    day_dir.mkdir(parents=True, exist_ok=True)
    day_path = day_dir / f"{target_day.isoformat()}.json"
    day_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    today_kyiv = datetime.datetime.now(KYIV_TZ).date()
    if target_day >= today_kyiv or not (ROOT / "today.json").exists():
        (ROOT / "today.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    update_archive(data)
    print(f"[OK] Успішно збережено {day_path} та оновлено today.json")


if __name__ == "__main__":
    main()
