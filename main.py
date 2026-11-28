import json
import os
import requests

# Asetukset
API_URL = "https://tie.digitraffic.fi/api/traffic-message/v1/messages?situationType=TRAFFIC_ANNOUNCEMENT"
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
SEEN_FILE = "seen_ids.json"

HEADERS = {
    "Digitraffic-User": "OmaLiikenneBotti/1.0",  # Vaihda tähän oma tunnisteesi
    "Accept-Encoding": "gzip",
}


def load_seen_ids():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_seen_ids(seen_ids):
    # Pidetään listassa vain 500 uusinta tunnistetta, ettei tiedosto kasva loputtomiin
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen_ids[-500:], f, indent=2)


def main():
    if not WEBHOOK_URL:
        print("Virhe: DISCORD_WEBHOOK_URL puuttuu!")
        return

    response = requests.get(API_URL, headers=HEADERS)
    response.raise_for_status()
    data = response.json()

    seen_ids = load_seen_ids()
    new_messages_sent = False

    # Käydään läpi rajapinnan palauttamat tiedotteet
    for feature in data.get("features", []):
        props = feature.get("properties", {})
        sit_id = props.get("situationId")

        # Jos tiedote on jo lähetetty, ohitetaan se
        if not sit_id or sit_id in seen_ids:
            continue

        announcements = props.get("announcements", [])
        if not announcements:
            continue

        # Otetaan suomenkielinen tiedote (yleensä listan ensimmäinen)
        ann = announcements[0]
        title = ann.get("title", "Liikennetiedote")
        location = ann.get("location", {}).get("description", "Sijainti ei tiedossa")
        
        # Haetaan tarkempi kuvaus, jos sellainen on
        details = ""
        if ann.get("features"):
            details = ann["features"][0].get("additionalInformation", "")

        # Rakennetaan siisti Discord-viesti (Embed)
        embed = {
            "title": f"🚨 {title}",
            "description": f"**Sijainti:** {location}\n\n{details}".strip(),
            "color": 15158332,  # Punainen reunaviiva
            "footer": {"text": f"Fintraffic | ID: {sit_id}"},
        }

        # Lähetetään viesti Discordiin
        res = requests.post(WEBHOOK_URL, json={"embeds": [embed]})
        if res.status_code in (200, 204):
            print(f"Lähetetty: {title} ({location})")
            seen_ids.append(sit_id)
            new_messages_sent = True
        else:
            print(f"Virhe lähetyksessä: {res.status_code} - {res.text}")

    if new_messages_sent:
        save_seen_ids(seen_ids)
    else:
        print("Ei uusia tiedotteita.")


if __name__ == "__main__":
    main()
