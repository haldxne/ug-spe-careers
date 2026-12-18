"""
fetch_jobs.py: step 1 of the 12-hourly update.
Searches Google through Serper.dev and writes raw_jobs.json.
clean_jobs.py then checks and tidies that file into jobs.json.

Needs one secret: SERPER_API_KEY (set it in GitHub, see README.md).
"""
import os, sys, json, re, urllib.request
from datetime import date, timedelta
from urllib.parse import urlparse

# Each query costs 1 Serper credit per run. 10 queries every 3 days is about 100 credits a month.
QUERIES = [
    "Internships Guyana", "Jobs Guyana", "STEM jobs Guyana", "engineering jobs Guyana",
    "oil and gas jobs Guyana", "part-time jobs Guyana students", "finance jobs Guyana oil and gas",
    "procurement supply chain jobs Guyana", "IT software data jobs Guyana", "laboratory science jobs Guyana",
]
# Keep these in step with the FIELDS list inside index.html
FIELDS = {
    "Engineering": ["engineer", "engineering", "drilling", "reservoir", "petroleum", "mechanical", "electrical", "civil", "chemical", "subsea", "pipeline", "process"],
    "Finance & Accounting": ["accountant", "accounting", "finance", "financial", "audit", "payroll", "budget", "tax"],
    "Procurement & Supply Chain": ["procurement", "supply chain", "logistics", "inventory", "warehouse", "purchasing", "buyer", "supplier"],
    "HSE": ["hse", "safety", "environmental health", "nebosh", "compliance"],
    "Operations & Logistics": ["operations", "coordinator", "marine", "dispatch", "maintenance", "technician", "offshore"],
    "IT & Data": ["software", "developer", "data", "it support", "network", "cybersecurity", "analyst", "programmer"],
    "Science & Lab": ["laboratory", "lab ", "chemist", "geologist", "geoscience", "biologist", "environmental", "scientist"],
    "Education & Tutoring": ["tutor", "teaching assistant", "lecturer", "instructor"],
}

def has(text, k):
    return re.search(r"\b" + re.escape(k.strip()) + r"\b", text) is not None

def classify_field(text):
    scores = {f: sum(has(text, k) for k in ks) for f, ks in FIELDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None

def classify_type(text):
    if re.search(r"\b(intern|internship|attachment|apprentice)\b", text): return "Internship"
    if re.search(r"part[- ]time|weekend|tutor|student job", text): return "Part-time"
    return "Full-time"

def clean_title(title):
    return re.split(r"\s[-|–]\s", title)[0].strip()[:90]

def guess_company(title, url):
    h = urlparse(url).netloc.lower().removeprefix("www.")
    m = re.search(r"\sat\s(.+?)(?:\sin\s|\s[-|–]\s|$)", title)
    if m: return m.group(1).strip()
    parts = re.split(r"\s[-|–]\s", title)
    if len(parts) > 1 and not re.fullmatch(r"(guyana|.*\b(jobs|careers|indeed|linkedin)\b.*)", parts[-1].strip(), re.I):
        return parts[-1].strip()
    return h.split(".")[0].title()

def parse_date(text, today):
    m = re.match(r"\s*(\d+)\s+(hour|day|week)s?\s+ago", text or "")
    if not m: return None
    n, unit = int(m.group(1)), m.group(2)
    return today - timedelta(days={"hour": 0, "day": n, "week": 7 * n}[unit])

def parse_results(results, seen, today):
    """Turn search results into listings. 'seen' remembers the day we first saw each link."""
    out = []
    for r in results:
        url, title, snippet = r.get("link", ""), r.get("title", ""), r.get("snippet", "")
        text = (title + " " + snippet + " " + url).lower()
        if "guyana" not in text: continue          # must be about Guyana
        field = classify_field(text)
        if not field: continue                       # must match one of our STEM areas
        seen.setdefault(url, today.isoformat())
        posted = parse_date(r.get("date"), today) or date.fromisoformat(seen[url])
        out.append({
            "title": clean_title(title), "company": guess_company(title, url),
            "type": classify_type(text), "field": field,
            "location": "Georgetown" if "georgetown" in text else "Guyana",
            "posted": posted.isoformat(), "desc": snippet.strip()[:240], "url": url,
        })
    return out

def search(query, key):
    body = json.dumps({"q": query, "gl": "gy", "hl": "en", "num": 10, "tbs": "qdr:w"}).encode()
    req = urllib.request.Request("https://google.serper.dev/search", body,
                                 {"X-API-KEY": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("organic", [])

def main():
    key = os.environ.get("SERPER_API_KEY")
    if not key: sys.exit("SERPER_API_KEY is missing. See README.md, step 4.")
    today = date.today()
    try: seen = json.load(open("seen.json"))
    except (FileNotFoundError, ValueError): seen = {}
    found, ok = {}, 0
    for q in QUERIES:
        try:
            for j in parse_results(search(q, key), seen, today):
                found.setdefault(j["url"], j)
            ok += 1
        except Exception as e:
            print(f"Query failed ({q}): {e}")
    if ok == 0: sys.exit("Every search failed, so the old jobs.json is left untouched.")
    json.dump(list(found.values()), open("raw_jobs.json", "w"), indent=1, ensure_ascii=False)
    json.dump(seen, open("seen.json", "w"), indent=1)
    print(f"{ok}/{len(QUERIES)} searches worked, {len(found)} possible listings")

if __name__ == "__main__":
    main()
