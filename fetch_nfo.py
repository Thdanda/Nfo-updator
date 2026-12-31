"""Fetch NFOs from AMFI and merge them into nfo.json (old entries are kept)."""
import json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

# Addresses come from GitHub Secrets, so they are not written in the repo.
BASE = os.environ.get("API_BASE", "").rstrip("/")
LIST_PATH = os.environ.get("API_LIST", "")
DETAIL_PATH = os.environ.get("API_DETAIL", "")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36",
           "Accept": "application/json", "Referer": BASE + "/"}
IST = timezone(timedelta(hours=5, minutes=30))

def get(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(10)

def pick(d, *patterns):
    for p in patterns:
        for k, v in d.items():
            if v and re.search(p, k, re.I):
                return str(v).strip()
    return ""

def iso(text):
    text = text.split("T")[0].strip()
    for f in ("%Y-%m-%d", "%d %b %Y", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, f).date().isoformat()
        except ValueError:
            pass
    return ""

def main():
    if not (BASE and LIST_PATH and DETAIL_PATH):
        raise SystemExit("Add the API_BASE, API_LIST and API_DETAIL secrets")
    try:
        with open("nfo.json", encoding="utf-8") as f:
            saved = json.load(f)["schemes"]
    except (FileNotFoundError, KeyError, ValueError):
        saved = []
    store = {str(s["id"]): s for s in saved}

    listing = get(LIST_PATH)
    if "NewFundOffer" not in listing:
        raise SystemExit("AMFI response format changed: " + str(listing)[:300])
    items = [i for g in listing["NewFundOffer"] for i in g.get("items", [])]
    sample = None
    for item in items:
        sid = str(item["Scheme_Id"])
        detail = {}
        try:
            data = get(DETAIL_PATH, MF_ID=item["MF_Id"], scheme_id=sid)
            rows = data.get("data", data) if isinstance(data, dict) else data
            detail = (rows[0] if isinstance(rows, list) and rows else rows) or {}
        except Exception as e:
            print("No details for", sid, e)
        sample = sample or {"listing": item, "detail": detail}
        d = {**item, **detail}
        new = {"id": sid, "name": pick(d, r"^scheme_?name"), "amc": pick(d, r"^mutualfund$", r"mf_?name"),
               "category": pick(d, r"cat"), "type": pick(d, r"schemetype"),
               "opens": iso(pick(d, r"launch", r"open.*date")), "closes": iso(pick(d, r"clos.*date", r"end.*date")),
               "minimum": pick(d, r"min.*am"), "website": pick(d, r"website"), "objective": pick(d, r"objective")}
        old = store.get(sid, {})
        store[sid] = {**old, **{k: v for k, v in new.items() if v}}
        store[sid].setdefault("first_seen", datetime.now(IST).date().isoformat())
        time.sleep(1)

    for s in store.values():
        s["live"] = s["id"] in {str(i["Scheme_Id"]) for i in items}

    with open("nfo.json", "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(IST).isoformat(timespec="minutes"),
                   "schemes": list(store.values())}, f, indent=1, ensure_ascii=False)
    if sample:
        with open("raw_sample.json", "w", encoding="utf-8") as f:
            json.dump(sample, f, indent=1)
    print(len(items), "live,", len(store), "stored")

if __name__ == "__main__":
    main()
