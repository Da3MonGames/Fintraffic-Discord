import os
import re
from datetime import datetime, timedelta
import pytz
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
EVENT_NAME = os.environ.get("EVENT_NAME", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def send_discord(title: str, description: str, url: str = ""):
    if not WEBHOOK_URL:
        raise ValueError("Secret TRUCKSBOOK (WEBHOOK_URL) puuttuu tai on tyhjä.")

    embed = {
        "title": title[:256],
        "description": description[:4000],
        "color": 0x00529B,
        "timestamp": datetime.now(pytz.UTC).isoformat(),
    }
    if url:
        embed["url"] = url

    payload = {"embeds": [embed]}
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=20)
    resp.raise_for_status()


def parse_km(text: str) -> int:
    # Poimii numeron, vaikka mukana olisi "km" ja tuhaterottimia (esim. "125 430 km" tai "125,430 km")
    m = re.search(r"([\d\s.,]+)\s*km", text, re.IGNORECASE)
    raw = m.group(1) if m else text
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else 0


def get_finnish_top_10(year: int, month: int) -> tuple[list[tuple[str, int]], str]:
    url = f"https://trucksbook.eu/company_stats/{year}/{month}/truck-real/1/1?country=fi"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    print(f"Haettu URL: {resp.url} (status {resp.status_code})")

    soup = BeautifulSoup(resp.text, "html.parser")
    rows = soup.select("table tr")
    print(f"Taulukon rivejä yhteensä: {len(rows)}")

    # Tulostetaan muutama ensimmäinen rivi lokiin varmuuden vuoksi
    for idx, row in enumerate(rows[:6]):
        tds = [td.get_text(" ", strip=True) for td in row.select("td")]
        if tds:
            print(f"RIVI [{idx}]: {tds}")

    results: list[tuple[str, int]] = []

    for row in rows:
        tds = [td.get_text(" ", strip=True) for td in row.select("td")]
        if len(tds) < 2:
            continue

        # Yrityksen nimi on yleensä linkkinä (/company/...)
        company_link = row.select_one("a[href*='/company/']")
        if company_link:
            name = company_link.get_text(" ", strip=True)
        else:
            # Varalla: toinen sarake (jos 1. on sijoitus) tai ensimmäinen ei-numeerinen sarake
            name = tds[1] if (tds[0].rstrip(".").isdigit() and len(tds) >= 3) else tds[0]

        # Etsitään sarake, jossa lukee "km", tai otetaan suurin kilometriluku sarakkeista
        km = 0
        for col in tds:
            if "km" in col.lower():
                km = parse_km(col)
                if km > 0:
                    break

        if km == 0:
            # Jos "km"-tekstiä ei ole solussa, otetaan suurin lukuarvo sarakkeista (ohittaen 1. sarakkeen sijoitusnumeron)
            numeric_candidates = [parse_km(c) for c in tds[1:]]
            km = max(numeric_candidates) if numeric_candidates else 0

        if name and km > 0:
            results.append((name, km))

    # Poistetaan mahdolliset duplikaatit säilyttäen järjestyksen
    seen = set()
    unique_results = []
    for name, km in results:
        if name not in seen:
            seen.add(name)
            unique_results.append((name, km))

    return unique_results[:10], url


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    if EVENT_NAME != "workflow_dispatch" and fi_now.hour != 1:
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}.")
        return

    # Kun ajo tapahtuu klo 01:00 yöllä, raportoidaan juuri päättyneen vuorokauden kuukausi
    report_date = fi_now - timedelta(hours=2)
    top_10, stats_url = get_finnish_top_10(report_date.year, report_date.month)

    if not top_10:
        description = (
            "_Taulukosta ei löytynyt rivejä._\n"
            "Katso GitHub Actions -loki (`RIVI [...]`), jos sivun taulukko vaatii kirjautumisen tai sarakemuutoksen."
        )
    else:
        lines = [
            f"**{i}.** {name} — `{km:,} km`".replace(",", " ")
            for i, (name, km) in enumerate(top_10, start=1)
        ]
        description = "\n".join(lines)

    send_discord(
        title=f"🇫🇮 Suomen Top 10 VTC — {report_date.strftime('%d.%m.%Y')} ({report_date.month}/{report_date.year})",
        description=description,
        url=stats_url,
    )
    print("Viesti lähetetty Discordiin.")


if __name__ == "__main__":
    main()
