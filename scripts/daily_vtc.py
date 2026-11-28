import os
from datetime import datetime
import pytz
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
EVENT_NAME = os.environ.get("EVENT_NAME", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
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


def get_finnish_top_10() -> list[tuple[str, int]]:
    url = "https://trucksbook.eu/companies"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[tuple[str, int]] = []

    for row in soup.select("table tr"):
        cols = [c.get_text(" ", strip=True) for c in row.select("td")]
        if len(cols) < 3:
            continue

        row_text = " ".join(cols).lower()
        if "finland" not in row_text and "suomi" not in row_text and "fi" not in cols:
            continue

        vtc_name = cols[1]
        km_raw = "".join(ch for ch in cols[-1] if ch.isdigit())
        if vtc_name and km_raw:
            results.append((vtc_name, int(km_raw)))

    results.sort(key=lambda x: x[1], reverse=True)
    return results[:10]


def main():
    tz = pytz.timezone("Europe/Helsinki")
    fi_now = datetime.now(tz)

    # Ajastetussa ajossa ajetaan vain, kun Suomen aika on tasan klo 01:xx
    # (workflow_dispatch = manuaalinen testi ajaa aina)
    if EVENT_NAME != "workflow_dispatch" and fi_now.hour != 1:
        print(f"Ohitetaan: Suomen aika on {fi_now.strftime('%Y-%m-%d %H:%M')}, odotetaan klo 01:00.")
        return

    top_10 = get_finnish_top_10()

    if not top_10:
        description = (
            "_Suomalaisia VTC-yrityksiä ei löytynyt automaattisella haulla._\n"
            "Sivun taulukon rakenne tai osoite voi vaatia pientä hienosäätöä."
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
