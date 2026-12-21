#!/usr/bin/env python3
"""Sync new YouTube uploads into data/videos.json.

Source: YouTube's official channel Atom feed (no API key, no quota):
  https://www.youtube.com/feeds/videos.xml?channel_id=<ID>
The feed only lists the newest 15 uploads, so this file is the permanent
library: videos are only ever added or refreshed, never removed.

Optional: set the YT_API_KEY env var (a server-side YouTube Data API key) to
also record duration, stream/live status and the best official thumbnail.

Exit codes: 0 = ok or a temporary failure that was skipped (state untouched),
            1 = the stored data is broken and needs a human.
"""
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UCKWfQYrCW14ByakqMyXJupg")
API_KEY = os.environ.get("YT_API_KEY", "").strip()
DATA_FILE = os.environ.get("VIDEOS_FILE", os.path.join(os.path.dirname(__file__), "..", "data", "videos.json"))
FEED_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
UA = "masteranglod.com video sync (+https://masteranglod.com)"
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
THUMB_ORDER = ["maxresdefault", "sddefault", "hqdefault", "mqdefault"]
RECHECK_THUMBS_FOR = timedelta(days=3)  # new uploads often get maxres a bit later


VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
THUMB_URL = re.compile(r"https://(i\d?\.ytimg\.com|img\.youtube\.com)/[\w./-]+")
MAX_RESPONSE = 5 * 1024 * 1024  # feeds and API replies are a few KB


def safe(msg):
    """Hide the API key, and keep video titles from starting a fake Actions command."""
    msg = str(msg)
    if API_KEY:
        msg = msg.replace(API_KEY, "***")
    return " ".join(msg.splitlines())


def log(msg):
    print(safe(msg), flush=True)


def warn(msg):
    # Shows as a yellow annotation in the Actions run summary.
    print(f"::warning::{safe(msg)}", flush=True)


class TemporaryError(Exception):
    pass


def request(url, method="GET", attempts=4, timeout=20):
    """HTTP with retries, exponential backoff + jitter, and Retry-After support."""
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read(MAX_RESPONSE + 1) if method == "GET" else b""
                if len(body) > MAX_RESPONSE:
                    raise TemporaryError("response was unexpectedly large")
                return r.status, body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b""
            if e.code in (403,) and "googleapis" in url:
                # Quota exceeded or bad key: not worth retrying this run.
                raise TemporaryError(f"YouTube API refused the request ({e.code})")
            last = f"HTTP {e.code}"
            retryable = e.code == 429 or e.code >= 500
            if not retryable:
                raise TemporaryError(f"{last} for {url.split('?')[0]}")
            wait = e.headers.get("Retry-After")
            delay = float(wait) if wait and wait.isdigit() else 2 ** i * 3
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = str(e)
            delay = 2 ** i * 3
        if i < attempts - 1:
            delay = min(delay, 60) + random.uniform(0, 1.5)
            log(f"  retry {i + 1}/{attempts - 1} in {delay:.0f}s ({last})")
            time.sleep(delay)
    raise TemporaryError(f"giving up after {attempts} attempts: {last}")


def fetch_feed():
    status, body = request(FEED_URL)
    if status != 200 or not body:
        raise TemporaryError(f"feed returned {status}")
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise TemporaryError("feed contained unexpected XML declarations")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise TemporaryError(f"feed was not valid XML ({e})")
    items = []
    for entry in root.findall("a:entry", NS):
        vid = entry.findtext("yt:videoId", default="", namespaces=NS).strip()
        if not VIDEO_ID.fullmatch(vid):
            continue
        link = entry.find("a:link", NS)
        href = link.get("href", "") if link is not None else ""
        thumb = entry.find("media:group/media:thumbnail", NS)
        feed_thumb = thumb.get("url", "") if thumb is not None else ""
        items.append({
            "id": vid,
            "title": (entry.findtext("a:title", default="", namespaces=NS) or "").strip(),
            "published": entry.findtext("a:published", default="", namespaces=NS),
            "type": "short" if "/shorts/" in href else "video",
            "feed_thumb": feed_thumb if THUMB_URL.fullmatch(feed_thumb) else None,
        })
    return items


def best_thumbnail(vid):
    """Pick the highest-quality thumbnail YouTube actually serves for this video."""
    for name in THUMB_ORDER:
        url = f"https://i.ytimg.com/vi/{vid}/{name}.jpg"
        try:
            status, _ = request(url, method="HEAD", attempts=2, timeout=10)
        except TemporaryError:
            continue
        if status == 200:
            return url
    return None


def enrich_with_api(videos):
    """Optional: official durations, live/stream status and thumbnails."""
    if not API_KEY or not videos:
        return
    for start in range(0, len(videos), 50):
        chunk = videos[start:start + 50]
        url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
            "part": "contentDetails,snippet,liveStreamingDetails",
            "id": ",".join(v["id"] for v in chunk),
            "key": API_KEY,
        })
        try:
            _, body = request(url)
            data = json.loads(body)
        except (TemporaryError, ValueError) as e:
            warn(f"YouTube API enrichment skipped: {e}")
            return
        by_id = {it["id"]: it for it in data.get("items", [])}
        for v in chunk:
            it = by_id.get(v["id"])
            if not it:
                continue
            v["duration"] = iso_duration_to_seconds(it.get("contentDetails", {}).get("duration", ""))
            live = it.get("snippet", {}).get("liveBroadcastContent")
            if live in ("upcoming", "live"):
                v["status"] = live
            else:
                v.pop("status", None)
            if "liveStreamingDetails" in it and v.get("type") != "short":
                v["type"] = "stream"
            thumbs = it.get("snippet", {}).get("thumbnails", {})
            for key in ("maxres", "standard", "high", "medium"):
                if key in thumbs and THUMB_URL.fullmatch(thumbs[key].get("url", "")):
                    v["thumbnail"] = thumbs[key]["url"]
                    break


def iso_duration_to_seconds(s):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def load_state():
    if not os.path.exists(DATA_FILE):
        return {"channel_id": CHANNEL_ID, "videos": []}
    with open(DATA_FILE, encoding="utf-8") as f:
        state = json.load(f)  # a broken file raises -> exit 1, never overwritten
    if not isinstance(state.get("videos"), list):
        raise ValueError("videos.json has no 'videos' list")
    return state


def save_state(state):
    tmp = DATA_FILE + ".tmp"
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, DATA_FILE)  # atomic: never leaves a half-written file


def parse_time(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return datetime(1970, 1, 1, tzinfo=timezone.utc)


def main():
    try:
        state = load_state()
    except (ValueError, OSError) as e:
        print(f"::error::Cannot read {DATA_FILE}: {e}")
        return 1

    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    try:
        feed = fetch_feed()
    except TemporaryError as e:
        warn(f"Could not reach the YouTube feed, will retry next run: {e}")
        return 0  # leave videos.json untouched; nothing is lost

    before = json.dumps(state["videos"], sort_keys=True)
    library = {v["id"]: v for v in state["videos"]}
    added, changed = [], []
    for item in feed:
        existing = library.get(item["id"])
        if existing is None:
            v = {
                "id": item["id"],
                "title": item["title"],
                "published": item["published"],
                "type": item["type"],
                "thumbnail": best_thumbnail(item["id"]) or item["feed_thumb"],
                "added": stamp,
            }
            library[v["id"]] = v
            added.append(v)
        else:
            # Keep everything we know; only refresh what YouTube may change.
            if item["title"] and existing.get("title") != item["title"]:
                existing["title"] = item["title"]
                changed.append(existing)
            if item["type"] == "short" and existing.get("type") != "short":
                existing["type"] = "short"
                changed.append(existing)

    # Uploads get their HD thumbnail a little after publishing: re-check recent ones.
    for v in library.values():
        recent = now - parse_time(v.get("published", "")) < RECHECK_THUMBS_FOR
        if recent and "maxresdefault" not in (v.get("thumbnail") or "") and v not in added:
            best = best_thumbnail(v["id"])
            if best and best != v.get("thumbnail"):
                v["thumbnail"] = best
                changed.append(v)

    enrich_with_api(added + [v for v in library.values()
                             if now - parse_time(v.get("published", "")) < RECHECK_THUMBS_FOR])

    state["channel_id"] = CHANNEL_ID
    state["videos"] = sorted(library.values(), key=lambda v: parse_time(v.get("published", "")), reverse=True)
    # Only write when something changed, so the repo isn't committed every 15 minutes.
    if json.dumps(state["videos"], sort_keys=True) != before or not os.path.exists(DATA_FILE):
        state["last_updated"] = stamp
        save_state(state)

    for v in added:
        log(f"+ new {v['type']}: {v['title']} ({v['id']})")
    log(f"Checked {len(feed)} feed entries: {len(added)} new, {len(set(map(id, changed)))} updated, "
        f"{len(state['videos'])} in library.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
