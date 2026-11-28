import os
import re
from datetime import datetime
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
        "color": 0xF1C40F,
        "timestamp": datetime.now(pytz.UTC).isoformat(),
    }
    if url:
        embed["url"] = url

    payload = {"embeds": [embed]}
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=20)
    resp.raise_for_status()


def parse_km_from_block(text: str) -> int:
    m = re.search(r"([\d\s.,]+?)\s*km\b", text, re.IGNORECASE)
    if not m:
        return 0
    digits = re.sub(r"[^\d]", "", m.group(1))
    return int(digits) if digits else 0


def get_yearly_top_20(year: int) -> tuple[list[tuple[str, int]], str]:
    # Kuukausi = 0 hakee koko vuoden (Annual) tilaston
    url = f"https://trucksbook.eu/company_stats/{year}/0/truck-real/1/1?country=fi"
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

        km = 0
        ancestor = link.parent
        for _ in range(5):
            if ancestor is None:
                break
            km = parse_km_from_block(ancestor.get_text(" ", strip=True))
            if km > 0:
                break
            ancestor = ancestor.parent

        if km > 0 and name not in seen_names:
            seen_names.add(name)
            results.append((name, km))

        if len(results) >= 20:
            break

    return results, url


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    # Ajastetussa ajossa ajetaan vain 1. tammikuuta klo 02:00 Suomen aikaa
    if EVENT_NAME != "workflow_dispatch" and not (
        fi_now.month == 1 and fi_now.day == 1 and fi_now.hour == 2
    ):
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}.")
        return

    prev_year = fi_now.year - 1
    top_20, stats_url = get_yearly_top_20(prev_year)

    if not top_20:
        description = f"_Vuoden {prev_year} suomalaisia VTC-yrityksiä ei löytynyt sivulta._"
    else:
        lines = [
            f"**{i}.** {name} — `{km:,} km`".replace(",", " ")
            for i, (name, km) in enumerate(top_20, start=1)
        ]
        description = "\n".join(lines)

    send_discord(
        title=f"🏆 Suomen Top 20 VTC — Vuosi {prev_year}",
        description=description,
        url=stats_url,
    )
    print(f"Lähetetty {len(top_20)} riviä vuodelta {prev_year} Discordiin.")


if __name__ == "__main__":
    main()
