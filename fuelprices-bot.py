import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

API = os.getenv("API_URL", "").rstrip("/")
NTFY_URL = os.getenv("NTFY_URL", "").rstrip("/")
NTFY_TOPIC = os.getenv("NTFY_TOPIC")
NTFY_TOKEN = os.getenv("NTFY_TOKEN")

# Keys must match the API's JSON field names; /latest<Key> is derived from them.
GAS_STATIONS = {
    "jet": "Jet St. Pölten",
    "avanti": "Avanti St. Pölten",
    "jetLangenrohr": "Jet Langenrohr",
    "bp": "BP Böheimkirchen",
}

KINDS = {
    "low": {
        "endpoint": "lowestSinceDays",
        "is_new": lambda price, ref: price <= ref,
        "title": {True: "Neues Monatstief", False: "Neues Wochentief"},
        "tag": "green_square",
    },
    "high": {
        "endpoint": "highestSinceDays",
        "is_new": lambda price, ref: price >= ref,
        "title": {True: "Neues Monatshoch", False: "Neues Wochenhoch"},
        "tag": "red_square",
    },
}


def get(path):
    response = requests.get(API + path, timeout=30)
    response.raise_for_status()
    return response.json()


def format_line(label, entry, station):
    timestamp = datetime.fromisoformat(entry["timestamp"]).astimezone().strftime("%d.%m.%y, %H:%M")
    price = str(entry[station]).replace(".", ",")
    return f"{label} ({timestamp}): {price} €"


def notify(title, body, monthly, tag):
    headers = {
        "Title": title.encode("utf-8"),
        "Tags": tag,
        "Priority": "high" if monthly else "default",
    }
    if NTFY_TOKEN:
        headers["Authorization"] = f"Bearer {NTFY_TOKEN}"
    try:
        response = requests.post(f"{NTFY_URL}/{NTFY_TOPIC}", data=body.encode("utf-8"), headers=headers, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Could not send notification: {e}")


def check(kind):
    config = KINDS[kind]
    print(f"Checking for new {kind}s...")

    reference_week = get(f"/{config['endpoint']}?days=7")
    reference_month = get(f"/{config['endpoint']}?days=30")

    lines = []
    monthly = False
    for station, label in GAS_STATIONS.items():
        endpoint = f"/latest{station[0].upper() + station[1:]}"
        latest = get(endpoint)
        before_latest = get(endpoint + "?i=1")
        price = latest[station]
        if price is None or price == before_latest[station]:
            continue
        if config["is_new"](price, reference_month[station]):
            monthly = True
            lines.append(f"{config['title'][True]}: {format_line(label, latest, station)}")
        elif config["is_new"](price, reference_week[station]):
            lines.append(f"{config['title'][False]}: {format_line(label, latest, station)}")

    if not lines:
        print(f"No new {kind}s!")
        return

    body = "\n".join(lines)
    print(body)
    notify(config["title"][monthly], body, monthly, config["tag"])


def run_checks():
    for kind in KINDS:
        try:
            check(kind)
        except Exception as e:
            print(f"Check for new {kind}s failed: {e}")


def seconds_until_next_hour():
    now = datetime.now(timezone.utc)
    next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return (next_hour - now).total_seconds()


if __name__ == "__main__":
    if not API:
        sys.exit("API_URL is not set")
    if not NTFY_URL:
        sys.exit("NTFY_URL is not set")
    if not NTFY_TOPIC:
        sys.exit("NTFY_TOPIC is not set")

    if "--once" in sys.argv or os.getenv("RUN_ONCE") == "1":
        run_checks()
        sys.exit(0)

    print(f"Starting notifier, publishing to {NTFY_URL}/{NTFY_TOPIC}...")
    while True:
        time.sleep(seconds_until_next_hour())
        run_checks()
