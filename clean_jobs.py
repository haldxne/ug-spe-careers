"""
clean_jobs.py: the quality-control step that runs every 12 hours.

Input : raw_jobs.json   (whatever the search step found)
        verified.json   (listings the chapter committee checked by hand)
Output: jobs.json       (what the website reads)
Run   : python clean_jobs.py            (checks links over the internet)
        python clean_jobs.py --skip-links   (offline test)
"""
import json, sys, re, urllib.request, urllib.error
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

MAX_AGE_DAYS = 45
# CHANGED: more job boards, so the employer's own link is preferred when a job is found twice
BOARDS  = ["linkedin.com", "indeed.com", "glassdoor.com", "facebook.com", "rigzone.com", "topjobs.gy", "ziprecruiter.com", "jooble.org", "talent.com", "simplyhired.com", "careerjet.com", "adzuna.com", "jobs.google.com"]
BLOCKED = []   # add domains you never want to show
CLOSED_PHRASES = ["no longer available", "no longer accepting", "position has been filled",
                  "job has expired", "this job is closed", "posting has expired", "job not found"]
REQUIRED = ["title", "company", "type", "field", "posted", "desc", "url"]

def host(u):
    return urlparse(u).netloc.lower().removeprefix("www.")

def is_board(u):
    return any(host(u).endswith(b) for b in BOARDS)

def valid(j):
    if any(not j.get(k) for k in REQUIRED): return False
    if urlparse(j["url"]).scheme not in ("http", "https"): return False
    if any(host(j["url"]).endswith(b) for b in BLOCKED): return False
    try: datetime.strptime(j["posted"], "%Y-%m-%d")
    except ValueError: return False
    return True

def fresh(j, today):
    if (today - date.fromisoformat(j["posted"])).days > MAX_AGE_DAYS: return False
    if j.get("closes") and date.fromisoformat(j["closes"]) < today: return False
    return True

def link_ok(url):
    """Drop only when we are sure the page is dead or closed. Sites that block
    bots (403, 429, timeouts) are kept, because a block does not mean the job is gone."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (UG-SPE job checker)"})
        with urllib.request.urlopen(req, timeout=10) as r:
            text = r.read(200_000).decode("utf-8", "ignore").lower()
        return not any(p in text for p in CLOSED_PHRASES)
    except urllib.error.HTTPError as e:
        return e.code not in (404, 410)
    except Exception:
        return True

def dedupe(jobs):
    """Same job found twice: keep the employer's own link over a job board's."""
    best = {}
    for j in jobs:
        key = re.sub(r"\W+", "", (j["title"] + j["company"]).lower())
        if key not in best or (is_board(best[key]["url"]) and not is_board(j["url"])):
            best[key] = j
    return list(best.values())

def main(skip_links=False):
    today = date.today()
    try:
        raw = json.load(open("raw_jobs.json"))
    except FileNotFoundError:
        raw = []
    kept = [j for j in raw if valid(j) and fresh(j, today)]
    kept = dedupe(kept)
    if not skip_links:
        kept = [j for j in kept if link_ok(j["url"])]
    try:   # hand-checked listings: always shown, always on top, still expire at their deadline
        picks = [dict(j, verified=True) for j in json.load(open("verified.json")) if valid(j)]
        picks = [j for j in picks if not j.get("closes") or date.fromisoformat(j["closes"]) >= today]
    except FileNotFoundError:
        picks = []
    urls = {j["url"] for j in picks}
    final = picks + [j for j in kept if j["url"] not in urls]
    final.sort(key=lambda j: j["posted"], reverse=True)
    final.sort(key=lambda j: not j.get("verified", False))
    json.dump(final, open("jobs.json", "w"), indent=1, ensure_ascii=False)
    print(f"{len(raw)} found, {len(final)} kept ({len(picks)} verified)")

if __name__ == "__main__":
    main(skip_links="--skip-links" in sys.argv)
