"""
fetch_jobs.py: step 1 of the update.

Sources (set one key or both):
  SERPAPI_API_KEY   Google Jobs results: the same cards you see in Google's Jobs tab (best source)
  SERPER_API_KEY    ordinary Google web results (noisier, so it is filtered harder)

Writes raw_jobs.json (kept listings) and dropped.json (what was thrown away and why).
"""
import os, sys, json, re, urllib.request
from datetime import date, timedelta
from urllib.parse import urlparse, urlencode
from functools import partial   # CHANGED


JOBS_QUERIES = [
    "internship", "engineer", "oil and gas", "finance accountant", "procurement supply chain logistics",
    "part-time student", "IT software data", "laboratory science",
]
# CHANGED: companies to look for by name. Format:  "name used in the search": "text that must appear in the company name"
COMPANIES = {
    "ExxonMobil": "exxon", "Hess": "hess", "SLB": "slb", "Halliburton": "halliburton",
    "Baker Hughes": "baker hughes", "MODEC": "modec", "Stena Drilling": "stena", "TechnipFMC": "technip",
    "Saipem": "saipem", "SBM Offshore": "sbm", "Noble": "noble", "Weatherford": "weatherford",
    "Helix": "helix", "Oceaneering": "oceaneering", "CNOOC": "cnooc",
}
COMPANIES_PER_RUN = 5   # CHANGED: each run searches this many companies, rotating through the list, to save credits

def todays_companies():   # CHANGED
    names = list(COMPANIES.items())
    start = (date.today().toordinal() // 3 * COMPANIES_PER_RUN) % len(names)
    return [names[(start + i) % len(names)] for i in range(min(COMPANIES_PER_RUN, len(names)))]

# Queries for the web-results source (fewer than before, to save credits)
WEB_QUERIES = [
    "Internships Guyana", "Jobs Guyana", "STEM jobs Guyana", "engineering jobs Guyana",
    "part-time jobs Guyana students", "procurement supply chain jobs Guyana",
]
FIELDS = {   # keep in step with FIELDS in index.html
    "Engineering": ["engineer", "engineering", "drilling", "reservoir", "petroleum", "mechanical", "electrical", "civil", "chemical", "subsea", "pipeline", "process", "geologist", "geoscience"],
    "Finance & Accounting": ["accountant", "accounting", "finance", "financial", "audit", "payroll", "budget", "tax"],
    "Procurement & Supply Chain": ["procurement", "supply chain", "logistics", "inventory", "warehouse", "store", "purchasing", "buyer", "supplier"],
    "HSE": ["hse", "safety", "nebosh", "compliance"],
    "Operations & Logistics": ["operations", "operator", "coordinator", "marine", "dispatch", "maintenance", "technician", "offshore"],
    "IT & Data": ["software", "developer", "data", "it support", "network", "cybersecurity", "analyst", "programmer"],
    "Science & Lab": ["laboratory", "lab", "chemist", "biologist", "environmental", "scientist"],
    "Education & Tutoring": ["tutor", "teaching assistant", "lecturer", "instructor"],
}

JOB_WORDS = re.compile(r"\b(intern|internship|engineer|officer|assistant|manager|technician|analyst|coordinator|accountant|trainee|operator|clerk|developer|specialist|supervisor|inspector|vacancy|vacancies|hiring|looking for|apply)\b", re.I)
LIST_PAGE = re.compile(r"\bjobs? in\b|\bcareers? in\b|^\d[\d,]*\s|\bjobs? (and|&) careers\b", re.I)
SKIP_HOSTS = ["google.com", "youtube.com", "wikipedia.org", "newsroom.gy", "stabroeknews.com", "kaieteurnewsonline.com", "guyanachronicle.com", "demerarawaves.com", "oilnow.gy", "guyanatimesgy.com"]
BOARDS = ["linkedin.com", "indeed.com", "glassdoor.com", "facebook.com", "rigzone.com", "topjobs.gy", "ziprecruiter.com", "jooble.org", "talent.com", "simplyhired.com", "careerjet.com", "adzuna.com", "jobs.google.com"]
# CHANGED: a Google Jobs result is kept only if its location looks like Guyana
GUYANA_PLACES = re.compile(r"guyana|georgetown|demerara|east bank|east coast|west bank|berbice|essequibo|linden|canaan|diamond|providence|new amsterdam|mahaica|bartica|lethem|anna regina|mabaruma|corriverton|vreed|albion|houston|kitty|campbellville|ogle|lusignan|annandale|mahdia|offshore", re.I)
BAD_LOCATION = re.compile(r"united states|usa|canada|united kingdom|malaysia|penang|ontario|texas|kentucky|,\s*[A-Z]{2}$", re.I)

def host(u): return urlparse(u).netloc.lower().removeprefix("www.")
def is_board(u): return any(host(u).endswith(b) for b in BOARDS)
def has(text, k): return re.search(r"\b" + re.escape(k.strip()) + r"\b", text) is not None

def classify_field(text):
    scores = {f: sum(has(text, k) for k in ks) for f, ks in FIELDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None

def classify_type(text):
    if re.search(r"\b(intern|internship|attachment|apprentice)\b", text): return "Internship"
    if re.search(r"part[- ]time|weekend|tutor|student job", text): return "Part-time"
    return "Full-time"

def clean_title(title): return re.split(r"\s[-|–]\s", title)[0].strip()[:90]

def guess_company(title, url):
    m = re.search(r"\sat\s(.+?)(?:\sin\s|\s[-|–]\s|$)", title)
    if m: return m.group(1).strip()
    parts = re.split(r"\s[-|–]\s", title)
    if len(parts) > 1 and not re.fullmatch(r"(guyana|.*\b(jobs|careers|indeed|linkedin)\b.*)", parts[-1].strip(), re.I):
        return parts[-1].strip()
    return host(url).split(".")[0].title()

def parse_date(text, today):
    m = re.match(r"\s*(\d+)\+?\s+(hour|day|week|month)s?\s+ago", text or "")
    if not m: return None
    n, unit = int(m.group(1)), m.group(2)
    return today - timedelta(days={"hour": 0, "day": n, "week": 7 * n, "month": 30 * n}[unit])

def drop(dropped, r, why):
    dropped.append({"title": r.get("title", ""), "url": r.get("link") or r.get("share_link", ""), "why": why})

def parse_jobs(results, seen, today, dropped, must=None):   # CHANGED: 'must' limits results to one company
    out = []
    for r in results:
        title, company = r.get("title", "").strip(), r.get("company_name", "").strip()
        loc = r.get("location", "Guyana")
        ext = r.get("detected_extensions", {})
        opts = [o.get("link", "") for o in (r.get("apply_options") or []) if o.get("link")]
        url = next((l for l in opts if not is_board(l)), opts[0] if opts else r.get("share_link", ""))
        if not (title and company and url): drop(dropped, r, "missing title, company or link"); continue
        if BAD_LOCATION.search(loc): drop(dropped, r, "location is not Guyana: " + loc); continue
        if not GUYANA_PLACES.search(loc): drop(dropped, r, "location not recognised as Guyana: " + loc); continue   # CHANGED
        if must and must not in company.lower(): drop(dropped, r, "a different company: " + company); continue   # CHANGED
        text = (title + " " + r.get("description", "") + " " + ext.get("schedule_type", "")).lower()
        field = classify_field(text)
        if not field: drop(dropped, r, "no STEM or business area matched"); continue
        seen.setdefault(url, today.isoformat())
        posted = parse_date(ext.get("posted_at"), today) or date.fromisoformat(seen[url])
        out.append({"title": title[:90], "company": company, "type": classify_type(text), "field": field,
                    "location": loc.split(",")[0], "posted": posted.isoformat(),
                    "desc": re.sub(r"\s+", " ", r.get("description", "")).strip()[:240], "url": url})
    return out

def parse_results(results, seen, today, dropped):   # web results, now with stricter filters
    out = []
    for r in results:
        url, title, snippet = r.get("link", ""), r.get("title", ""), r.get("snippet", "")
        text = (title + " " + snippet + " " + url).lower()
        if "guyana" not in text: drop(dropped, r, "not about Guyana"); continue
        if any(host(url).endswith(h) for h in SKIP_HOSTS): drop(dropped, r, "news or non-job site"); continue
        if LIST_PAGE.search(title) or not JOB_WORDS.search(title): drop(dropped, r, "looks like an article or list page"); continue
        field = classify_field(text)
        if not field: drop(dropped, r, "no STEM or business area matched"); continue
        seen.setdefault(url, today.isoformat())
        posted = parse_date(r.get("date"), today) or date.fromisoformat(seen[url])
        out.append({"title": clean_title(title), "company": guess_company(title, url),
                    "type": classify_type(text), "field": field,
                    "location": "Georgetown" if "georgetown" in text else "Guyana",
                    "posted": posted.isoformat(), "desc": snippet.strip()[:240], "url": url})
    return out

def call(req):
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)

def search_jobs(q, key):
    qs = urlencode({"engine": "google_jobs", "q": q, "location": "Guyana", "gl": "gy", "hl": "en", "api_key": key})
    return call("https://serpapi.com/search.json?" + qs).get("jobs_results", [])

def search_web(q, key):
    body = json.dumps({"q": q, "gl": "gy", "hl": "en", "num": 10, "tbs": "qdr:w"}).encode()
    return call(urllib.request.Request("https://google.serper.dev/search", body, {"X-API-KEY": key, "Content-Type": "application/json"})).get("organic", [])

def main():
    jobs_key, web_key = os.environ.get("SERPAPI_API_KEY") or None, os.environ.get("SERPER_API_KEY") or None
    if not (jobs_key or web_key): sys.exit("No search key found. Add SERPAPI_API_KEY and/or SERPER_API_KEY (see README.md).")
    today = date.today()
    try: seen = json.load(open("seen.json"))
    except (FileNotFoundError, ValueError): seen = {}
    found, dropped, ok, total = {}, [], 0, 0
    plans = []
    if jobs_key: plans += [(q, jobs_key, search_jobs, parse_jobs) for q in JOBS_QUERIES]
    if jobs_key: plans += [(name + " Guyana", jobs_key, search_jobs, partial(parse_jobs, must=tok)) for name, tok in todays_companies()]   # CHANGED: search named companies
    if web_key: plans += [(q, web_key, search_web, parse_results) for q in WEB_QUERIES]
    for q, key, search, parse in plans:
        total += 1
        try:
            for j in parse(search(q, key), seen, today, dropped): found.setdefault(j["url"], j)
            ok += 1
        except Exception as e:
            print(f"Search failed ({q}): {e}")
    if ok == 0: sys.exit("Every search failed, so the old jobs.json is left untouched.")
    json.dump(list(found.values()), open("raw_jobs.json", "w"), indent=1, ensure_ascii=False)
    json.dump(dropped[:300], open("dropped.json", "w"), indent=1, ensure_ascii=False)
    json.dump(seen, open("seen.json", "w"), indent=1)
    print(f"{ok}/{total} searches worked, {len(found)} kept, {len(dropped)} dropped (see dropped.json)")

if __name__ == "__main__":
    main()
