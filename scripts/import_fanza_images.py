import json, os, re, time, urllib.parse, urllib.request
from pathlib import Path

API_ID = os.environ["DMM_API_ID"]
AFFILIATE_ID = os.environ["DMM_AFFILIATE_ID"]
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
CATALOG = Path("catalog.json")

def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

def request(params):
    params.update({"api_id": API_ID, "affiliate_id": AFFILIATE_ID, "site": "FANZA", "hits": 20, "output": "json"})
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)

def find_item(work):
    code = work["productCode"]
    wanted = norm(code)
    # Try both digital video and physical DVD catalogs; never accept a loose title-only match.
    for service, floor in (("digital", "videoa"), ("mono", "dvd")):
        try:
            data = request({"service": service, "floor": floor, "keyword": code, "sort": "match"})
            items = data.get("result", {}).get("items", [])
        except Exception as exc:
            print(f"API error {code} {service}/{floor}: {exc}")
            continue
        for item in items:
            cid = norm(item.get("content_id"))
            product_code = norm(item.get("product_code"))
            if wanted and (cid == wanted or product_code == wanted or wanted in cid):
                image = item.get("imageURL", {}).get("large") or item.get("imageURL", {}).get("list")
                if image:
                    return item, image, service, floor
        time.sleep(0.25)
    return None, None, None, None

catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
matched, missing = [], []
for work in catalog["works"]:
    item, image, service, floor = find_item(work)
    if image:
        work["imageUrl"] = image
        work["imageSource"] = "DMM Webサービス 商品情報API"
        work["imageContentId"] = item.get("content_id", "")
        matched.append((work["productCode"], item.get("content_id"), service, floor))
    else:
        missing.append(work["productCode"])
    print(("MATCH " if image else "NO MATCH ") + work["productCode"])
    time.sleep(0.25)

CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"\nSUMMARY matched={len(matched)} missing={len(missing)}")
print("MATCHES:", json.dumps(matched, ensure_ascii=False))
print("MISSING:", ",".join(missing))
