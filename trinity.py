#!/usr/bin/env python3
"""
Trinity - posts new prodbymorpheus.com blog posts to a Discord channel.

Reads the Squarespace RSS feed of the "New Beats" blog, compares it with
seen.json and sends every new post to a Discord webhook as an embed.

Env vars:
  DISCORD_WEBHOOK_URL  (required)  webhook of the target channel
  FEED_URL             (optional)  default: https://www.prodbymorpheus.com/new-beats?format=rss
  TRINITY_AVATAR_URL   (optional)  image URL for Trinity's avatar

Sync: seen.json remembers the Discord message of every post. Each run checks
whether that message still exists - if it was deleted (or never posted), the
post is sent again. Max MAX_PER_RUN posts per run, oldest first.
"""

import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

FEED_URL = os.environ.get("FEED_URL") or "https://www.prodbymorpheus.com/new-beats?format=rss"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
AVATAR = os.environ.get("TRINITY_AVATAR_URL", "").strip()
MAX_PER_RUN = 10
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen.json")

MATRIX_GREEN = 0x00FF41
UA = "Mozilla/5.0 (Trinity RSS bot; +https://www.prodbymorpheus.com)"
MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


SITE = "https://www.prodbymorpheus.com"
LINK_RE = re.compile(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)


def _md_link(m: re.Match) -> str:
    """<a href="/beat-store">go here</a> -> [go here](https://www.prodbymorpheus.com/beat-store)"""
    url = html.unescape(m.group(1)).strip()
    label = re.sub(r"<[^>]+>", "", m.group(2))
    label = html.unescape(re.sub(r"\s+", " ", label)).strip().replace("[", "(").replace("]", ")")
    if url.startswith("/"):
        url = SITE + url
    if not url.startswith(("http://", "https://")) or not label:
        return label                                   # mailto:, #anchor etc. -> plain text
    return f"[{label}]({url.replace(')', '%29')})"


def strip_html(raw: str, limit: int = 280) -> str:
    """HTML -> short Discord text; links stay clickable. `limit` counts only the visible text."""
    text = LINK_RE.sub(_md_link, raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    # cut by visible length, never in the middle of a link
    out, visible = [], 0
    for part in re.split(r"(\[[^\]]*\]\([^)]*\))", text):
        if not part:
            continue
        is_link = part.startswith("[") and "](" in part
        size = part.index("](") - 1 if is_link else len(part)
        if visible + size > limit:
            if not is_link:
                out.append(part[: max(0, limit - visible - 1)].rstrip())
            out.append("…")
            break
        out.append(part)
        visible += size
    return "".join(out).strip()


def first_image(item: ET.Element, description: str) -> str | None:
    media = item.find(f"{MEDIA_NS}content")
    if media is not None and media.get("url"):
        return media.get("url")
    m = re.search(r'<img[^>]+src="([^"]+)"', description or "")
    return html.unescape(m.group(1)) if m else None


def parse_feed(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    posts = []
    for item in root.iter("item"):
        desc = item.findtext("description") or ""
        link = (item.findtext("link") or "").strip()
        posts.append({
            "id": (item.findtext("guid") or link).strip(),
            "title": html.unescape((item.findtext("title") or "New post").strip()),
            "link": link,
            "summary": strip_html(desc),
            "image": first_image(item, desc),
            "date": item.findtext("pubDate"),
        })
    # oldest first, so Discord shows them in the right order
    def ts(p):
        try:
            return parsedate_to_datetime(p["date"]).timestamp()
        except Exception:
            return 0
    return sorted(posts, key=ts)


def load_state() -> dict[str, str | None]:
    """{post_id: discord_message_id}. Old format (plain list) -> ids without message = not in channel."""
    if not os.path.exists(STATE_FILE):
        return {}
    with open(STATE_FILE, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {pid: None for pid in data}
    return data


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(state.items())), f, indent=2)
        f.write("\n")


def _webhook(path: str = "", query: str = "") -> str:
    base, _, q = WEBHOOK.partition("?")
    q = "&".join(x for x in (q, query) if x)
    return base.rstrip("/") + path + ("?" + q if q else "")


def _request(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    for _ in range(4):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            if e.code == 429:                            # rate limited -> wait and retry
                time.sleep(float(json.loads(body or b"{}").get("retry_after", 2)) + 0.5)
                continue
            return e.code, body
    return 429, b""


def message_exists(message_id: str) -> bool | None:
    """True = still in the channel, False = deleted, None = couldn't tell (then do nothing)."""
    code, _ = _request(_webhook(f"/messages/{message_id}"))
    if code == 200:
        return True
    if code == 404:
        return False
    return None


def send(post: dict) -> str:
    embed = {
        "title": post["title"][:256],
        "url": post["link"],
        "description": post["summary"] or "New drop on the site.",
        "color": MATRIX_GREEN,
        "footer": {"text": "prod. by morpheus · prodbymorpheus.com"},
    }
    if post["image"]:
        embed["image"] = {"url": post["image"]}
    try:
        embed["timestamp"] = parsedate_to_datetime(post["date"]).isoformat()
    except Exception:
        pass
    payload = {
        "username": "Trinity",
        "content": f"Wake up… a new drop just hit the grid.\n{post['link']}",
        "embeds": [embed],
        "allowed_mentions": {"parse": []},
    }
    if AVATAR:
        payload["avatar_url"] = AVATAR
    code, body = _request(_webhook(query="wait=true"), "POST", payload)   # wait=true -> Discord returns the message
    if code not in (200, 204):
        raise RuntimeError(f"Discord answered {code}: {body[:200]!r}")
    try:
        return json.loads(body)["id"]
    except Exception:
        return None


def main() -> int:
    if not WEBHOOK:
        print("DISCORD_WEBHOOK_URL is not set", file=sys.stderr)
        return 1

    posts = parse_feed(fetch(FEED_URL))                 # oldest first
    state = load_state()
    sent = 0
    for p in posts:
        mid = state.get(p["id"])
        if mid:
            exists = message_exists(mid)
            if exists is not False:                      # still there (or unknown) -> leave it
                continue
            print(f"Deleted in Discord, reposting: {p['title']}")
        if sent >= MAX_PER_RUN:
            print("Limit for this run reached – the rest follows next run.")
            break
        state[p["id"]] = send(p)
        save_state(state)                                # save after each post so a crash never double-posts
        print(f"Sent: {p['title']}")
        sent += 1
        time.sleep(1)

    if not sent:
        print("Channel is up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
