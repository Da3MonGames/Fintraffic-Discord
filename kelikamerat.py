#!/usr/bin/env python3
"""Fintrafficin kelikamerat -> Discord.

Hakee kamerakuvat Digitrafficista ja päivittää yhden Discord-viestin (webhook).
Viestin tunniste tallennetaan tiedostoon kelikamerat_state.json, jotta samaa
viestiä voidaan muokata seuraavalla kerralla uuden viestin lähettämisen sijaan.
"""
import argparse
import email.utils
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

HERE = Path(__file__).parent
CAMERAS_FILE = HERE / "kelikamerat.json"
STATE_FILE = HERE / "kelikamerat_state.json"
IMG_URL = "https://weathercam.digitraffic.fi/{}.jpg"
HEADERS = {
    "Digitraffic-User": "Fintraffic-Discord/1.0",
    "User-Agent": "Fintraffic-Discord/1.0",
}


def fetch_image(preset):
    """Palauttaa (kuvan tavut, kuvan aikaleima) tai (None, None)."""
    for attempt in range(1, 4):
        try:
            r = requests.get(IMG_URL.format(preset), headers=HEADERS, timeout=30)
            if r.status_code == 200 and r.content[:2] == b"\xff\xd8":
                ts = None
                last_mod = r.headers.get("Last-Modified")
                if last_mod:
                    try:
                        ts = email.utils.parsedate_to_datetime(last_mod)
                    except (TypeError, ValueError):
                        ts = None
                return r.content, ts
            print(f"  {preset}: HTTP {r.status_code}, yritys {attempt}/3", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  {preset}: virhe {e}, yritys {attempt}/3", file=sys.stderr)
        time.sleep(3 * attempt)
    return None, None


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def discord_request(method, url, payload, files):
    for _ in range(5):
        r = requests.request(
            method, url, data={"payload_json": json.dumps(payload)}, files=files, timeout=60
        )
        if r.status_code == 429:
            try:
                wait = float(r.json().get("retry_after", 2))
            except ValueError:
                wait = 2
            time.sleep(wait + 0.5)
            continue
        return r
    raise RuntimeError("Discord rajoitti pyyntöjä toistuvasti")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="hae kuvat, älä lähetä Discordiin")
    args = ap.parse_args()

    cameras = json.loads(CAMERAS_FILE.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)

    files, atts, embeds, skipped = [], [], [], []
    for cam in cameras:
        data, ts = fetch_image(cam["preset"])
        if data is None:
            skipped.append(cam["name"])
            continue
        idx = len(files)
        fname = f"{cam['preset']}.jpg"
        files.append((f"files[{idx}]", (fname, data, "image/jpeg")))
        atts.append({"id": idx, "filename": fname})
        embeds.append({
            "title": cam["name"],
            "url": cam["link"],
            "description": f"[🔗 Avaa ajantasainen kuva]({cam['link']})",
            "image": {"url": f"attachment://{fname}"},
            "timestamp": (ts or now).isoformat(),
            "footer": {"text": "Lähde: Fintraffic / Digitraffic"},
            "color": 0x1F6FEB,
        })
        print(f"OK {cam['name']} ({len(data) // 1024} kB)")

    if not embeds:
        sys.exit("Yhtään kameran kuvaa ei saatu haettua.")

    content = "📷 **Kelikamerat** – kuvat päivittyvät noin 3 tunnin välein"
    if skipped:
        content += f"\n⚠️ Ei kuvaa tällä kertaa: {', '.join(skipped)}"
    payload = {
        "content": content,
        "embeds": embeds,
        "attachments": atts,
        "allowed_mentions": {"parse": []},
    }

    if args.dry_run:
        print(f"Kuivaajo: {len(embeds)} kuvaa haettu, mitään ei lähetetty.")
        return

    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not webhook:
        sys.exit("DISCORD_WEBHOOK_URL puuttuu.")

    state = load_state()
    mid = state.get("message_id")
    if mid:
        r = discord_request("PATCH", f"{webhook}/messages/{mid}", payload, files)
        if r.status_code == 404:
            print("Vanhaa viestiä ei löytynyt, lähetetään uusi.")
            mid = None
        else:
            r.raise_for_status()
            print("Viestiä päivitetty.")
    if not mid:
        r = discord_request("POST", f"{webhook}?wait=true", payload, files)
        r.raise_for_status()
        state["message_id"] = r.json()["id"]
        save_state(state)
        print("Uusi viesti lähetetty.")


if __name__ == "__main__":
    main()
