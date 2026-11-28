#!/usr/bin/env python3
"""Trucksbook -> Discord: VTC-kuljettajien ajetut kilometrit.

Toimintaperiaate:
  1. Haetaan Trucksbookin pelaajatilasto (Suomi, ETS2, Real) - vuosi tai kuukaudet 1-6.
  2. Jokaisen kuljettajan (km > 0) profiilisivulta luetaan nykyinen yritys.
  3. Pidetään vain vtcs.json:ssa olevat yritykset.
  4. Lähetetään tulos Discord-webhookiin.
"""
import argparse
import html as htmllib
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://trucksbook.eu"
GAME = 1             # 1 = ETS2, 2 = ATS
MODE = "truck-real"  # truck-real / truck-race / truck-wotr / bus-real / bus-race
COUNTRY = "fi"
DELAY = 1.5          # sekuntia pyyntöjen välillä (ole kiltti Trucksbookille)
MAX_PAGES = 40
MSG_LIMIT = 1900     # Discordin raja on 2000 merkkiä / viesti

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; vtc-km-report/1.0)",
    "Accept-Language": "en",
})


# ---------------------------------------------------------------- HTTP
def get(url):
    for attempt in range(1, 6):
        time.sleep(DELAY)
        try:
            r = session.get(url, timeout=30)
        except requests.RequestException as e:
            print(f"  verkkovirhe ({e}), yritys {attempt}/5", file=sys.stderr)
            time.sleep(5 * attempt)
            continue
        if r.status_code == 200:
            return r.text
        if r.status_code in (429, 500, 502, 503, 504):
            try:
                wait = int(r.headers.get("Retry-After", ""))
            except ValueError:
                wait = 20 * attempt
            print(f"  HTTP {r.status_code} ({url}), odotetaan {wait} s", file=sys.stderr)
            time.sleep(wait)
            continue
        raise RuntimeError(f"HTTP {r.status_code}: {url}")
    raise RuntimeError(f"Haku epäonnistui toistuvasti: {url}")


# ------------------------------------------------------------- jäsennys
ANCHOR = re.compile(
    r'<a\b[^>]*?href="(?:https?://trucksbook\.eu)?/profile/(\d+)[^"]*"[^>]*>(.*?)</a>',
    re.S | re.I,
)
KM = re.compile(r"(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+|\d+)\s*km\b", re.I)


def parse_stats_page(page_html):
    """Palauttaa {profiili_id: (nimi, km)} yhdeltä tilastosivulta."""
    page_html = htmllib.unescape(page_html)
    anchors = []
    for m in ANCHOR.finditer(page_html):
        name = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        anchors.append((int(m.group(1)), name, m.start(), m.end()))

    result = {}
    names = {}
    for i, (pid, name, _start, end) in enumerate(anchors):
        if name and pid not in names:
            names[pid] = name
        if pid in result:
            continue
        nxt = len(page_html)
        for pid2, _n2, start2, _e2 in anchors[i + 1:]:
            if pid2 != pid:
                nxt = start2
                break
        km_match = KM.search(page_html[end:nxt])
        if km_match:
            km = int(re.sub(r"\D", "", km_match.group(1)))
            result[pid] = km
    return {pid: (names.get(pid, f"#{pid}"), km) for pid, km in result.items()}


def stats_url(year, month, page):
    return f"{BASE}/player_stats/{year}/{month}/{GAME}/{MODE}?page={page}&country={COUNTRY}"


def collect(year, months):
    totals = defaultdict(int)
    names = {}
    for month in months:
        seen = set()
        for page in range(1, MAX_PAGES + 1):
            print(f"Haetaan tilasto {year}/{month} sivu {page}")
            rows = parse_stats_page(get(stats_url(year, month, page)))
            new = {pid: v for pid, v in rows.items() if pid not in seen}
            if not new:
                break
            for pid, (name, km) in new.items():
                seen.add(pid)
                totals[pid] += km
                names.setdefault(pid, name)
        print(f"  kuukausi {month}: {len(seen)} kuljettajaa")
    return totals, names


def company_of(pid, cache):
    if pid in cache:
        return cache[pid]
    page = get(f"{BASE}/profile/{pid}")
    m = re.search(r"<h\d[^>]*>\s*Timeline\s*</h\d>", page, re.I)
    if not m:
        print(f"  VAROITUS: profiilista {pid} ei löytynyt Timeline-otsikkoa", file=sys.stderr)
    head = page[: m.start()] if m else page
    c = re.search(r"/company/(\d+)", head)
    cache[pid] = int(c.group(1)) if c else None
    return cache[pid]


# ------------------------------------------------------------- viesti
def fmt_km(n):
    return f"{n:,}".replace(",", "\u00a0")


def esc(text):
    return re.sub(r"([\\*_~`|>#\[\]()])", r"\\\1", text)


def build_messages(period, year, rows):
    if period == "year":
        title = f"🚚 **Vuoden {year} ajetut kilometrit**"
    else:
        title = f"🚚 **Kevään {year} ajetut kilometrit (1.1.–30.6.)**"

    per_company = defaultdict(lambda: [0, 0])
    for _name, company, km in rows:
        per_company[company][0] += km
        per_company[company][1] += 1

    lines = [title, "", "**Yritysten kilometrit**"]
    medals = ["🥇", "🥈", "🥉"]
    ranking = sorted(per_company.items(), key=lambda x: -x[1][0])
    for i, (company, (km, n)) in enumerate(ranking):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {esc(company)} – {fmt_km(km)} km ({n} kuljettajaa)")

    lines += ["", "**Kuljettajat** (kuljettaja – yritys – kilometrit)"]
    for i, (name, company, km) in enumerate(rows, 1):
        lines.append(f"{i}. {esc(name)} – {esc(company)} – {fmt_km(km)} km")

    messages, cur = [], ""
    for line in lines:
        if cur and len(cur) + len(line) + 1 > MSG_LIMIT:
            messages.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        messages.append(cur)
    return messages


def post(webhook, text):
    for _ in range(5):
        r = requests.post(
            webhook,
            json={"content": text, "allowed_mentions": {"parse": []}},
            timeout=30,
        )
        if r.status_code == 429:
            try:
                wait = float(r.json().get("retry_after", 2))
            except ValueError:
                wait = 2
            time.sleep(wait + 0.5)
            continue
        r.raise_for_status()
        return
    raise RuntimeError("Discord-lähetys epäonnistui toistuvasti")


# --------------------------------------------------------------- pääohjelma
def pick_period(args):
    now = datetime.now(ZoneInfo("Europe/Helsinki"))
    period = args.period
    if period == "auto":
        if now.month == 1:
            period = "year"
        elif now.month == 7:
            period = "half"
        else:
            sys.exit("Automaattitila toimii vain tammikuussa ja heinäkuussa. Käytä --period year|half.")
    if args.year:
        year = args.year
    else:
        year = now.year - 1 if period == "year" else now.year
    return period, year


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=["auto", "year", "half"], default="auto")
    ap.add_argument("--year", type=int)
    ap.add_argument("--dry-run", action="store_true", help="tulosta, älä lähetä Discordiin")
    ap.add_argument("--vtcs", default=str(Path(__file__).with_name("vtcs.json")))
    args = ap.parse_args()

    vtcs = {int(k): v for k, v in json.loads(Path(args.vtcs).read_text(encoding="utf-8")).items()}
    period, year = pick_period(args)
    print(f"Jakso: {period}, vuosi {year}")

    months = [0] if period == "year" else range(1, 7)  # 0 = koko vuosi
    totals, names = collect(year, months)

    drivers = sorted(((pid, km) for pid, km in totals.items() if km > 0), key=lambda d: -d[1])
    print(f"Kuljettajia kilometreillä: {len(drivers)}")
    if len(drivers) < 5:
        sys.exit("Liian vähän kuljettajia - sivun rakenne on todennäköisesti muuttunut. Keskeytetään.")

    cache, rows = {}, []
    for n, (pid, km) in enumerate(drivers, 1):
        cid = company_of(pid, cache)
        if cid in vtcs:
            rows.append((names[pid], vtcs[cid], km))
        if n % 25 == 0:
            print(f"  profiileja käyty {n}/{len(drivers)}")

    if not rows:
        sys.exit("Yhtään VTC-kuljettajaa ei löytynyt - ei lähetetä tyhjää viestiä.")

    messages = build_messages(period, year, rows)
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if args.dry_run or not webhook:
        if not args.dry_run:
            print("DISCORD_WEBHOOK_URL puuttuu - ajetaan kuivana.", file=sys.stderr)
        for m in messages:
            print("-" * 40)
            print(m)
        return
    for m in messages:
        post(webhook, m)
        time.sleep(1.2)
    print(f"Lähetetty {len(messages)} viestiä, {len(rows)} kuljettajaa.")


if __name__ == "__main__":
    main()
