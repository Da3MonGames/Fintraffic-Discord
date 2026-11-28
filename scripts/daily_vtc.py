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


def inspect_company_stats(year: int, month: int) -> str:
    url = f"https://trucksbook.eu/company_stats/{year}/{month}/truck-real/1/1?country=fi"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    print(f"URL: {url}")
    print(f"Lopullinen URL: {resp.url} | Status: {resp.status_code} | Pituus: {len(resp.text)}")

    soup = BeautifulSoup(resp.text, "html.parser")
    title_tag = soup.title.get_text(" ", strip=True) if soup.title else "(ei titlea)"
    print(f"Sivun otsikko: {title_tag}")

    company_links = soup.select("a[href*='/company/']")
    print(f"Löytyi a[href*='/company/'] linkkejä: {len(company_links)}")
    for a in company_links[:15]:
        parent_text = a.parent.get_text(" | ", strip=True) if a.parent else ""
        grand_text = (
            a.parent.parent.get_text(" | ", strip=True)
            if (a.parent and a.parent.parent)
            else ""
        )
        print(
            f"  LINKKI: text='{a.get_text(' ', strip=True)}' | href='{a.get('href', '')}' "
            f"| parent='{parent_text[:120]}' | grand='{grand_text[:160]}'"
        )

    # Tarkistetaan myös, näkyykö sivulla 'km' sisältäviä elementtejä
    km_nodes = []
    for el in soup.find_all(string=re.compile(r"\bkm\b", re.IGNORECASE)):
        txt = " ".join(el.parent.get_text(" ", strip=True).split()) if el.parent else ""
        if 0 < len(txt) < 120 and txt not in km_nodes:
            km_nodes.append(txt)
    print(f"Esimerkkejä 'km'-teksteistä ({len(km_nodes)} kpl): {km_nodes[:12]}")

    # Jos sivu pyytää kirjautumista tms., tulostetaan alku tekstistä
    body_text = " ".join(soup.get_text(" ", strip=True).split())
    print(f"Tekstin alku: {body_text[:400]}")

    return url


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    if EVENT_NAME != "workflow_dispatch" and fi_now.hour != 1:
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}.")
        return

    report_date = fi_now - timedelta(hours=2)
    stats_url = inspect_company_stats(report_date.year, report_date.month)

    send_discord(
        title=f"🇫🇮 Suomen Top 10 VTC — {report_date.strftime('%d.%m.%Y')} ({report_date.month}/{report_date.year})",
        description="_Diagnostiikka ajettu — katso GitHub Actions -lokista sivun rakenne._",
        url=stats_url,
    )
    print("Diagnostiikkaviesti lähetetty Discordiin.")


if __name__ == "__main__":
    main()
