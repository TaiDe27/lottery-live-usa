"""Post new drawing results to social accounts, after each deploy (build.yml job "social").

  python3 tools/social_post.py --days social-days.json --posted posted.txt [--dry-run]

social-days.json comes from build.py (the last two days' day pages). posted.txt lists the day-page URLs already
posted; the workflow keeps it between runs in the Actions cache. Without it (first run, or the cache expired) every
current page is recorded as posted and nothing is sent, so a lost cache never floods the accounts.

Posts:
  - Powerball and Mega Millions: one post per drawing, on every configured platform (Facebook Page included).
  - A Powerball / Mega Millions jackpot of $500 million or more: announced once per drawing, everywhere.
  - Everything else: one post per state (or multi-state / regional group) per run, listing that state's new
    results and linking to its results page. Bluesky and Threads only.

A platform is used only when its secrets are set:
  Bluesky   BSKY_HANDLE, BSKY_APP_PASSWORD   (an app password from Settings > Privacy and security > App passwords)
  Threads   THREADS_TOKEN                    (long-lived token with threads_basic + threads_content_publish)
  Facebook  FB_PAGE_ID, FB_PAGE_TOKEN        (page access token with pages_manage_posts)
Every post says the results are unofficial and 18+; none mentions buying tickets."""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

MAJORS = {"powerball", "mega-millions"}
NOTE = "Unofficial results, confirm with your lottery. 18+."
LIMITS = {"bluesky": 300, "threads": 500}
MAX_POSTS_PER_RUN = 60  # per platform; anything over waits for the next run


def day_text(day: str) -> str:
    return date.fromisoformat(day).strftime("%a, %b %-d").replace(" 0", " ")


def major_post(e: dict) -> dict:
    lines = [f"{e['game']} numbers for {day_text(e['day'])}: {e['numbers']}"]
    if e.get("next_jackpot"):
        lines.append(f"Next jackpot: {e['next_jackpot']}")
    return {"text": "\n".join(lines), "url": e["url"], "note": NOTE, "key": [e["url"]], "major": True}


def alert_post(e: dict) -> dict:
    """A big jackpot, announced once per drawing (build.py adds these rows from lotto/jackpot.py ALERT_FROM up)."""
    lines = [f"{e['game']} jackpot: {e['jackpot']} for {e['when']}."]
    if e.get("cash"):
        lines.append(f"Cash option {e['cash']}.")
    lines.append("Winning numbers here right after the drawing:")
    return {"text": "\n".join(lines), "url": e["link"], "note": "Unofficial. 18+.", "key": [e["url"]], "major": True}


def digest_posts(entries: list[dict], limit: int) -> list[dict]:
    """One post per state/group and day, as many results as fit; the rest are counted and the link shows them all."""
    groups: dict[tuple, list] = {}
    for e in entries:
        groups.setdefault((e["where"], e["day"]), []).append(e)
    out = []
    for (where, day), es in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        es.sort(key=lambda e: e["drawn"])
        label = es[0]["where_label"]
        head = f"{label[0].upper() + label[1:]} lottery results, {day_text(day)}:"
        url = es[0]["state_url"] or es[0]["url"]
        room = limit - len(head) - len(url) - len(NOTE) - 12
        lines, shown = [], 0
        for e in es:
            line = f"{e['game']}: {e['numbers']}"
            if sum(len(x) + 1 for x in lines) + len(line) + 1 > room - 12:
                break
            lines.append(line)
            shown += 1
        if shown < len(es):
            lines.append(f"+{len(es) - shown} more")
        out.append({"text": head + "\n" + "\n".join(lines), "url": url, "note": NOTE, "key": [e["url"] for e in es],
                    "major": False})
    return out


def render(post: dict) -> str:
    return f"{post['text']}\n{post['url']}\n{post['note']}"


# MARK: - Platforms

def _req(url: str, data: dict | None = None, headers: dict | None = None, form: bool = False) -> dict:
    body = None
    h = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            body = json.dumps(data).encode()
            h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode() or "{}")


class Bluesky:
    name = "bluesky"

    def __init__(self):
        s = _req("https://bsky.social/xrpc/com.atproto.server.createSession",
                 {"identifier": os.environ["BSKY_HANDLE"], "password": os.environ["BSKY_APP_PASSWORD"]})
        self.did, self.auth = s["did"], {"Authorization": f"Bearer {s['accessJwt']}"}

    def post(self, p: dict) -> None:
        text = render(p)
        start = len(text.encode()[:text.encode().find(p["url"].encode())])
        facet = {"index": {"byteStart": start, "byteEnd": start + len(p["url"].encode())},
                 "features": [{"$type": "app.bsky.richtext.facet#link", "uri": p["url"]}]}
        record = {"$type": "app.bsky.feed.post", "text": text, "facets": [facet], "langs": ["en"],
                  "createdAt": datetime.utcnow().isoformat(timespec="milliseconds") + "Z"}
        _req("https://bsky.social/xrpc/com.atproto.repo.createRecord",
             {"repo": self.did, "collection": "app.bsky.feed.post", "record": record}, self.auth)


class Threads:
    name = "threads"

    def __init__(self):
        self.token = os.environ["THREADS_TOKEN"]

    def post(self, p: dict) -> None:
        c = _req("https://graph.threads.net/v1.0/me/threads",
                 {"media_type": "TEXT", "text": render(p), "access_token": self.token}, form=True)
        time.sleep(3)  # Meta asks for a short wait between creating a container and publishing it
        _req("https://graph.threads.net/v1.0/me/threads_publish", {"creation_id": c["id"], "access_token": self.token}, form=True)


class Facebook:
    name = "facebook"

    def __init__(self):
        self.page, self.token = os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"]

    def post(self, p: dict) -> None:
        _req(f"https://graph.facebook.com/v21.0/{self.page}/feed",
             {"message": f"{p['text']}\n{p['note']}", "link": p["url"], "access_token": self.token}, form=True)


def platforms(dry: bool) -> list:
    wanted = [(Bluesky, ("BSKY_HANDLE", "BSKY_APP_PASSWORD")), (Threads, ("THREADS_TOKEN",)),
              (Facebook, ("FB_PAGE_ID", "FB_PAGE_TOKEN"))]
    out = []
    for cls, keys in wanted:
        if not all(os.environ.get(k) for k in keys):
            continue
        if dry:
            out.append(cls.name)
            continue
        try:
            out.append(cls())
        except Exception as e:  # noqa: BLE001  (a bad token must not stop the other platforms)
            print(f"::warning::{cls.name}: login failed: {e}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", required=True)
    ap.add_argument("--posted", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    entries = json.loads(Path(a.days).read_text())
    posted_file = Path(a.posted)
    current = {e["url"] for e in entries}
    if not posted_file.exists():
        posted_file.write_text("\n".join(sorted(current)) + "\n")
        print(f"no posting history: recorded {len(current)} current pages as posted, sent nothing")
        return 0
    posted = set(posted_file.read_text().split())
    new = [e for e in entries if e["url"] not in posted]
    posts = [alert_post(e) for e in new if e.get("kind") == "alert"]
    new_draws = [e for e in new if e.get("kind") != "alert"]
    posts += [major_post(e) for e in new_draws if e["id"] in MAJORS]
    rest = [e for e in new_draws if e["id"] not in MAJORS]
    targets = platforms(a.dry_run)
    print(f"{len(new)} new results -> {len(posts)} major posts + digests; platforms: {[getattr(t, 'name', t) for t in targets] or 'none'}")
    done: set[str] = set()
    for t in targets or ["preview"]:
        name = getattr(t, "name", t)
        todo = posts + ([] if name == "facebook" else digest_posts(rest, LIMITS.get(name, 300)))
        for p in todo[:MAX_POSTS_PER_RUN]:
            if a.dry_run or isinstance(t, str):
                print(f"--- {name}\n{render(p)}")
            else:
                try:
                    t.post(p)
                    time.sleep(2)
                except Exception as e:  # noqa: BLE001
                    print(f"::warning::{name}: post failed: {e}")
            done.update(p["key"])
            if not a.dry_run and not isinstance(t, str):
                # Saved after every post: a run cancelled halfway must not send the same posts again.
                posted_file.write_text("\n".join(sorted((posted | done) & current)) + "\n")
        if len(todo) > MAX_POSTS_PER_RUN:
            print(f"{name}: {len(todo) - MAX_POSTS_PER_RUN} posts left for the next run")
    if not a.dry_run:
        # Pages older than the manifest's two days are forgotten. With no platform set up yet, everything counts as
        # posted, so connecting an account later does not send a backlog.
        keep = (posted | (done if targets else {e["url"] for e in new})) & current
        posted_file.write_text("\n".join(sorted(keep)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
