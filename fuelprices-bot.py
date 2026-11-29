import os
import sys
import time
from datetime import datetime, timedelta

import requests

API = os.getenv("API_URL", "").rstrip("/")
NTFY_URL = os.getenv("NTFY_URL", "").rstrip("/")
NTFY_TOPIC = os.getenv("NTFY_TOPIC")
NTFY_TOKEN = os.getenv("NTFY_TOKEN")
WEB_URL = os.getenv("WEB_URL")

# Keys must match the API's JSON field names; /latest<Key> is derived from them.
GAS_STATIONS = {
    "jet": "Jet St. Pölten",
    "avanti": "Avanti St. Pölten",
    "jetLangenrohr": "Jet Langenrohr",
    "bp": "BP Böheimkirchen",
}

# Reference periods in days, longest first: a price is reported for the longest period it beats.
PERIODS = (30, 7)

KINDS = {
    "low": {
        "endpoint": "lowestSinceDays",
        "beats": lambda price, ref: price < ref,
        "title": {30: "Neues Monatstief", 7: "Neues Wochentief"},
        "tag": "green_square",
    },
    "high": {
        "endpoint": "highestSinceDays",
        "beats": lambda price, ref: price > ref,
        "title": {30: "Neues Monatshoch", 7: "Neues Wochenhoch"},
        "tag": "red_square",
    },
}


def get(path):
    response = requests.get(API + path, timeout=30)
    response.raise_for_status()
    return response.json()


def latest_endpoint(station):
    return f"/latest{station[0].upper() + station[1:]}"


def fetch_latest(i=0):
    """The i-th latest row with a price for each station."""
    return {station: get(f"{latest_endpoint(station)}?i={i}") for station in GAS_STATIONS}


def fetch_references():
    """{kind: {days: {station: min/max price}}}; the windows include the latest rows."""
    return {kind: {days: get(f"/{config['endpoint']}?days={days}") for days in PERIODS} for kind, config in KINDS.items()}


def format_price(price):
    return f"{price:.3f}".replace(".", ",") + " €"


def format_line(title, label, entry, station, previous, old_record):
    timestamp = datetime.fromisoformat(entry["timestamp"]).strftime("%d.%m., %H:%M")
    price = entry[station]
    delta = f"{(price - previous) * 100:+.1f}".replace(".", ",").replace("-", "−")
    line = f"{title} bei {label}: {format_price(price)} ({delta} ct, {timestamp})"
    if old_record is not None:
        line += f", bisher {format_price(old_record)}"
    return line


def notify(title, body, priority, tag):
    headers = {
        "Title": title.encode("utf-8"),
        "Tags": tag,
        "Priority": priority,
    }
    if WEB_URL:
        headers["Click"] = WEB_URL
    if NTFY_TOKEN:
        headers["Authorization"] = f"Bearer {NTFY_TOKEN}"
    try:
        response = requests.post(f"{NTFY_URL}/{NTFY_TOPIC}", data=body.encode("utf-8"), headers=headers, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Could not send notification: {e}")


class Notifier:
    """Remembers the last seen price per station and the references from before it, so every
    change is checked exactly once and only prices that beat the previous record are reported."""

    def __init__(self, last_price, references):
        self.last_price = last_price
        # None: unknown (--once), then the check falls back to the current references
        self.references = references

    def check(self, kind, latest, changed, references):
        config = KINDS[kind]
        lines = []
        top_period = None
        for station in changed:
            price = latest[station][station]
            for days in PERIODS:
                ref = references[kind][days][station]
                old = self.references[kind][days][station] if self.references else None
                # The current window includes the new price, so it must be the extreme of it;
                # it is only a record if it also beats the extreme from before it.
                if price != ref or (old is not None and not config["beats"](price, old)):
                    continue
                title = config["title"][days]
                lines.append(format_line(title, GAS_STATIONS[station], latest[station], station, self.last_price[station], old))
                top_period = max(top_period or 0, days)
                break

        if not lines:
            print(f"No new {kind}s!")
            return

        body = "\n".join(lines)
        print(body)
        notify(config["title"][top_period], body, "high" if top_period == PERIODS[0] else "default", config["tag"])

    def run(self):
        latest = fetch_latest()
        references = fetch_references()
        changed = [
            station
            for station in GAS_STATIONS
            if latest[station][station] is not None and latest[station][station] != self.last_price[station]
        ]
        if not changed:
            print("No price changes.")
        else:
            print(f"Price changes: {', '.join(changed)}")
            for kind in KINDS:
                try:
                    self.check(kind, latest, changed, references)
                except Exception as e:
                    print(f"Check for new {kind}s failed: {e}")
        self.last_price = {station: latest[station][station] for station in GAS_STATIONS}
        self.references = references


def seconds_until_next_run(now=None):
    """Seconds until the next :01:00 or :31:00 (just after the collector writes at :00:10/:30:10)."""
    now = now or datetime.now()
    slot = now.replace(minute=1 if now.minute < 31 else 31, second=0, microsecond=0)
    if slot <= now:
        slot += timedelta(minutes=30)
    return (slot - now).total_seconds()


if __name__ == "__main__":
    if not API:
        sys.exit("API_URL is not set")
    if not NTFY_URL:
        sys.exit("NTFY_URL is not set")
    if not NTFY_TOPIC:
        sys.exit("NTFY_TOPIC is not set")

    if "--once" in sys.argv or os.getenv("RUN_ONCE") == "1":
        # Check the latest row of each station against the one before it
        previous = fetch_latest(1)
        Notifier({station: previous[station][station] for station in GAS_STATIONS}, None).run()
        sys.exit(0)

    print(f"Starting notifier, publishing to {NTFY_URL}/{NTFY_TOPIC}...")
    while True:
        try:
            latest = fetch_latest()
            notifier = Notifier({station: latest[station][station] for station in GAS_STATIONS}, fetch_references())
            break
        except Exception as e:
            print(f"Could not read the current prices, retrying in a minute: {e}")
            time.sleep(60)

    while True:
        time.sleep(seconds_until_next_run())
        try:
            notifier.run()
        except Exception as e:
            print(f"Checks failed: {e}")
