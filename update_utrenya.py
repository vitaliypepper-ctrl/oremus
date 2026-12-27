#!/usr/bin/env python3
"""
Щоденний збір і формування Утрені (РКЦ, українською мовою) для GitHub Pages.
Генерація розбита на 3 запити до Gemini API, щоб уникнути скорочень і обрізань.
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

MODEL_CANDIDATES = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
]


def fetch_html(url: str, encoding: str | None = None, timeout: int = 25) -> tuple[str, str]:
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


def extract_clean_text(html: str, max_chars: int = 50000) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "noscript", "iframe", "form"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:max_chars]


def fetch_credo_links() -> dict[str, str]:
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
    d_str = day.strftime("%d/%m/%Y")
    url = (
        f"https://www.liturgiadelleore.it/biennale/Ciclo.php"
        f"?data={d_str}&memoriafacoltativa=false&addizionemultipla=&abbreviazione=false"
    )
    final_url, html = fetch_html(url)
    return final_url, extract_clean_text(html)


def fetch_vangelo(day: datetime.date) -> tuple[str, str]:
    url = f"https://vangelodelgiorno.org/IT/gospel/{day.isoformat()}"
    final_url, html = fetch_html(url)
    if not html or len(html) < 1000:
        final_url, html = fetch_html("https://vangelodelgiorno.org/IT/gospel")
    return final_url, extract_clean_text(html)


def ask_gemini_json(client: genai.Client, prompt: str, max_tokens: int = 16384) -> dict:
    last_err = None
    for model_name in MODEL_CANDIDATES:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                    max_output_tokens=max_tokens,
                ),
            )
            return json.loads(resp.text)
        except Exception as exc:
            last_err = exc
            print(f"[WARN] Модель {model_name} не спрацювала: {exc}", file=sys.stderr)
    raise RuntimeError(f"Усі кандидати моделей Gemini повернули помилку: {last_err}")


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
    if day.month == 12 or (day.month == 11 and day.day >= 27):
        biennial_year = "I" if ((day.year + 1) % 2 == 1) else "II"

    # 1. Утреня (частина 1 + частина 2)
    p1 = f"""
Ти — редактор католицької Літургії годин (РКЦ в Україні).
Дата: {date_display} ({day.isoformat()}).
ЗАБОРОНЕНО скорочувати, переказувати або ставити «...».
Подай ПОВНУ Утреню українською: вступ, гімн, УСІ 3 псалми/кантики з антифонами до й після кожного псалма та «Слава Отцю...», коротке читання (id="korotke"), короткий респонсорій, а в part2 — антифон і повну Пісню Захарії (Лк 1, 68-79), прохання, Отче наш, молитву й благословення.
Використовуй теги <span class="r">В.</span>, <span class="r">У.</span>, <span class="r">*</span>, <span class="r">†</span>, <h2 class="part">.
Поверни ТІЛЬКИ JSON:
{{"title":"...","utrenya_part1_html":"...","utrenya_part2_html":"..."}}

Джерело credo.pro:
{raw['credo_utrenya'] or '(не завантажено — відтвори повну стандартну Утреню для цієї дати)'}
"""
    part_office = ask_gemini_json(client, p1, max_tokens=16384)

    # 2. Година читань (річний + дворічний цикл)
    p2 = f"""
Ти — редактор католицької Літургії годин (РКЦ). Дата: {date_display} ({day.isoformat()}).
ЗАБОРОНЕНО скорочувати або переказувати читання й респонсорії.
Сформуй повні І та ІІ читання для річного циклу (переклад Біблії о. І. Хоменка з <sup>...</sup> для першого; повний переклад з brewiarz.pl для другого) і дворічного циклу (о. Хоменко для першого; повний переклад з liturgiadelleore.it для другого).
Поверни ТІЛЬКИ JSON:
{{
  "annual": {{
    "first": {{"source":"...","ref":"...","title":"...","body_html":"...","responsory_ref":"...","responsory_html":"...","note":"Біблійний текст — переклад о. Івана Хоменка."}},
    "second": {{"source":"...","ref":"...","title":"...","body_html":"...","responsory_ref":"...","responsory_html":"...","note":"Переклад з польської редакції Літургії годин (brewiarz.pl)."}}
  }},
  "biennial": {{
    "first": {{"source":"...","ref":"...","title":"...","body_html":"...","responsory_ref":"...","responsory_html":"...","note":"Біблійний текст — переклад о. Івана Хоменка."}},
    "second": {{"source":"...","ref":"...","title":"...","body_html":"...","responsory_ref":"...","responsory_html":"...","note":"Переклад з італійської редакції дворічного циклу (liturgiadelleore.it)."}}
  }}
}}

brewiarz.pl:
{raw['brewiarz'] or '(не завантажено)'}

liturgiadelleore.it:
{raw['biennale'] or '(не завантажено)'}
"""
    part_readings = ask_gemini_json(client, p2, max_tokens=16384)

    # 3. Євангеліє та коментар
    p3 = f"""
Дата: {date_display} ({day.isoformat()}).
Подай ПОВНИЙ український текст Євангелія дня та ПОВНИЙ переклад коментаря з vangelodelgiorno.org (без скорочень, у тегах <p>...</p>).
Поверни ТІЛЬКИ JSON:
{{
  "gospel": {{"ref":"...","body_html":"..."}},
  "commentary": {{"title":"...","author":"...","author_bio":"...","body_html":"...","work":"..."}}
}}

credo.pro Євангеліє:
{raw['credo_gospel'] or '(не завантажено)'}

vangelodelgiorno.org:
{raw['vangelo'] or '(не завантажено)'}
"""
    part_gospel = ask_gemini_json(client, p3, max_tokens=8192)

    comm = part_gospel.get("commentary") or {}
    comm["url"] = raw["vangelo_url"] or "https://vangelodelgiorno.org/IT/gospel"

    data = {
        "date": day.isoformat(),
        "date_display": date_display,
        "title": part_office.get("title") or f"Утреня · {date_display}",
        "biennial_label": f"Дворічний · рік {biennial_year}",
        "utrenya_part1_html": part_office.get("utrenya_part1_html") or "",
        "readings": {
            "annual": part_readings.get("annual") or {},
            "biennial": part_readings.get("biennial") or {},
        },
        "gospel": part_gospel.get("gospel") or {},
        "commentary": comm,
        "utrenya_part2_html": part_office.get("utrenya_part2_html") or "",
        "sources_html": (
            f'Утреня — <a href="{raw["credo_utrenya_url"] or "https://credo.pro/"}" target="_blank" rel="noopener">CREDO.pro</a>; '
            f'І та ІІ читання — <a href="{raw["brewiarz_url"]}" target="_blank" rel="noopener">brewiarz.pl</a>; '
            f'дворічний цикл — <a href="{raw["biennale_url"]}" target="_blank" rel="noopener">liturgiadelleore.it</a>; '
            f'Євангеліє — <a href="{raw["credo_gospel_url"] or "https://credo.pro/"}" target="_blank" rel="noopener">CREDO.pro</a>; '
            f'Коментар — <a href="{raw["vangelo_url"]}" target="_blank" rel="noopener">vangelodelgiorno.org</a>.'
        ),
    }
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

    target_day = datetime.date.fromisoformat(args.date) if args.date else datetime.datetime.now(KYIV_TZ).date()
    print(f"[INFO] Оновлення Утрені на {target_day.isoformat()} (ROOT={ROOT})...")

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
        "[INFO] Обсяг завантажених текстів: "
        f"credo_utrenya={len(raw['credo_utrenya'])}, "
        f"credo_gospel={len(raw['credo_gospel'])}, "
        f"brewiarz={len(raw['brewiarz'])}, "
        f"biennale={len(raw['biennale'])}, "
        f"vangelo={len(raw['vangelo'])}"
    )

    data = build_with_gemini(target_day, raw)

    day_dir = ROOT / "d"
    day_dir.mkdir(parents=True, exist_ok=True)
    day_path = day_dir / f"{target_day.isoformat()}.json"
    day_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    today_kyiv = datetime.datetime.now(KYIV_TZ).date()
    if target_day >= today_kyiv or not (ROOT / "today.json").exists():
        (ROOT / "today.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    update_archive(data)
    print(f"[OK] Збережено {day_path}, today.json та archive.json")


if __name__ == "__main__":
    main()
