import os
import re
from datetime import datetime, timedelta
import pytz
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
EVENT_NAME = os.environ.get("EVENT_NAME", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fi-FI,fi;q=0.9,en;q=0.8",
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


def parse_km_from_block(text: str) -> int:
    # Etsii kuvion kuten "894 957 km" tai "894,957 km"
    m = re.search(r"([\d\s.,]+?)\s*km\b", text, re.IGNORECASE)
    if not m:
        return 0
    digits = re.sub(r"[^\d]", "", m.group(1))
    return int(digits) if digits else 0


def get_finnish_top_10(year: int, month: int) -> tuple[list[tuple[str, int]], str]:
    url = f"https://trucksbook.eu/company_stats/{year}/{month}/truck-real/1/1?country=fi"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    print(f"Haettu URL: {resp.url} (status {resp.status_code})")

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[tuple[str, int]] = []
    seen_names: set[str] = set()

    for link in soup.select("a[href*='/company/']"):
        name = " ".join(link.get_text(" ", strip=True).split())
        if not name or len(name) < 2:
            continue

        # Etsitään lähin esivanhempi, jossa näkyy 'km' (kortti/rivi)
        km = 0
        ancestor = link.parent
        for _ in range(5):
            if ancestor is None:
                break
            block_text = ancestor.get_text(" ", strip=True)
            km = parse_km_from_block(block_text)
            if km > 0:
                break
            ancestor = ancestor.parent

        if km > 0 and name not in seen_names:
            seen_names.add(name)
            results.append((name, km))

        if len(results) >= 10:
            break

    return results, url


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    if EVENT_NAME != "workflow_dispatch" and fi_now.hour != 1:
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}.")
        return

    report_date = fi_now - timedelta(hours=2)
    top_10, stats_url = get_finnish_top_10(report_date.year, report_date.month)

    if not top_10:
        description = "_Yrityksiä tai kilometrejä ei löytynyt tältä sivulta._"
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
    print(f"Lähetetty {len(top_10)} riviä Discordiin.")


if __name__ == "__main__":
    main()
