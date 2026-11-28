import os
from datetime import datetime
import pytz
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
EVENT_NAME = os.environ.get("EVENT_NAME", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def send_discord(title: str, description: str):
    if not WEBHOOK_URL:
        raise ValueError("Secret TRUCKSBOOK (WEBHOOK_URL) puuttuu tai on tyhjä.")

    payload = {
        "embeds": [
            {
                "title": title[:256],
                "description": description[:4000],
                "color": 0x00529B,
                "timestamp": datetime.now(pytz.UTC).isoformat(),
            }
        ]
    }
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=20)
    resp.raise_for_status()


def inspect_and_fetch() -> list[tuple[str, int]]:
    # Kokeillaan yleisimmät TrucksBookin yrityslistausosoitteet
    candidate_urls = [
        "https://trucksbook.eu/companies?country=Finland",
        "https://trucksbook.eu/companies?country=FI",
        "https://trucksbook.eu/companies",
    ]

    results: list[tuple[str, int]] = []

    for url in candidate_urls:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        print(f"URL: {url} -> status {resp.status_code}, lopullinen URL: {resp.url}")
        soup = BeautifulSoup(resp.text, "html.parser")

        rows = soup.select("table tr")
        print(f"Löytyi {len(rows)} taulukon riviä.")

        # Tulostetaan ensimmäiset 5 datariviä lokiin rakenteen näkemiseksi
        sample_count = 0
        for row in rows:
            cols = [c.get_text(" ", strip=True) for c in row.select("td")]
            imgs = [
                (img.get("alt", ""), img.get("title", ""), img.get("src", ""))
                for img in row.select("img")
            ]
            if cols and sample_count < 5:
                print(f"  Esimerkkirivi: cols={cols} | imgs={imgs}")
                sample_count += 1

            if len(cols) < 2:
                continue

            # Tarkistetaan maa sekä tekstistä että lippukuvakkeiden alt/title/src-tiedoista
            full_meta = (
                " ".join(cols)
                + " "
                + " ".join(f"{a} {t} {s}" for a, t, s in imgs)
            ).lower()

            is_finland = any(
                key in full_meta
                for key in ["finland", "suomi", "/fi.", "flag-fi", "fi.png", "fi.svg"]
            )

            # Jos URL oli jo suoraan Finland-suodatettu ja sivu ei ohjannut pois, hyväksytään rivit
            if "country=finland" in resp.url.lower() or "country=fi" in resp.url.lower():
                is_finland = True

            if not is_finland:
                continue

            # Etsitään nimi ja kilometriluku sarakkeista
            name = ""
            km = 0
            for c in cols:
                digits = "".join(ch for ch in c if ch.isdigit())
                if "km" in c.lower() and digits:
                    km = int(digits)
                elif not name and not c.isdigit() and len(c) > 1:
                    name = c

            # Varalla viimeinen sarake kilometreiksi
            if km == 0:
                last_digits = "".join(ch for ch in cols[-1] if ch.isdigit())
                if last_digits:
                    km = int(last_digits)

            if name and km > 0:
                results.append((name, km))

        if results:
            break

    # Poistetaan mahdolliset duplikaatit ja järjestetään suurimmasta pienimpään
    unique = {}
    for name, km in results:
        if name not in unique or km > unique[name]:
            unique[name] = km

    sorted_results = sorted(unique.items(), key=lambda x: x[1], reverse=True)
    return sorted_results[:10]


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    if EVENT_NAME != "workflow_dispatch" and fi_now.hour != 1:
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}.")
        return

    top_10 = inspect_and_fetch()

    if not top_10:
        description = (
            "_Suomalaisia VTC-yrityksiä ei vielä löytynyt._\n"
            "Katso GitHub Actions -loki (`Run daily report script`), sieltä näkyy sivun rakenne."
        )
    else:
        lines = [
            f"**{i}.** {name} — `{km:,} km`".replace(",", " ")
            for i, (name, km) in enumerate(top_10, start=1)
        ]
        description = "\n".join(lines)

    send_discord(
        title=f"🇫🇮 Suomen Top 10 VTC — {fi_now.strftime('%d.%m.%Y')}",
        description=description,
    )
    print("Viesti lähetetty Discordiin.")


if __name__ == "__main__":
    main()
