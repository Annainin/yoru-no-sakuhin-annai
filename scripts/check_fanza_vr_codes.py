#!/usr/bin/env python3
"""Check whether previously removed VR product codes resolve through the FANZA API."""
import json, os, urllib.parse, urllib.request, time
from pathlib import Path

API_ID = os.environ["DMM_API_ID"]
AFFILIATE_ID = os.environ["DMM_AFFILIATE_ID"]
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
CODES = ["MDVR451", "MDVR439", "MDVR398"]

def fetch(code):
    params = {
        "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
        "site": "FANZA", "service": "digital", "floor": "videoa",
        "hits": 20, "offset": 1, "sort": "match",
        "keyword": code, "output": "json"
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as res:
        return json.load(res)

def main():
    checks = []
    for code in CODES:
        payload = fetch(code)
        result = payload.get("result", {})
        items = result.get("items", [])
        normalized = code.replace("-", "").lower()
        matches = []
        for item in items:
            values = [str(item.get("product_code") or ""), str(item.get("content_id") or "")]
            if any(v.replace("-", "").lower() == normalized for v in values):
                info = item.get("iteminfo") or {}
                actresses = info.get("actress") or []
                if isinstance(actresses, dict): actresses = [actresses]
                genres = info.get("genre") or []
                matches.append({
                    "productCode": item.get("product_code") or item.get("content_id"),
                    "contentId": item.get("content_id", ""),
                    "title": item.get("title", ""),
                    "imageUrl": (item.get("imageURL") or {}).get("large") or (item.get("imageURL") or {}).get("list", ""),
                    "affiliateUrl": item.get("affiliateURL", ""),
                    "productUrl": item.get("URL", ""),
                    "actresses": [x.get("name", "") for x in actresses if isinstance(x, dict)],
                    "genres": [x.get("name", "") for x in genres if isinstance(x, dict)]
                })
        checks.append({"requestedCode": code, "apiReturned": len(items), "exactMatchCount": len(matches), "matches": matches})
        time.sleep(0.3)
    out = {"checkedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": "DMM Webサービス 商品情報API ItemList keyword exact-code verification", "checks": checks}
    Path("data").mkdir(exist_ok=True)
    Path("data/fanza_vr_code_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for c in checks:
        print(f'{c["requestedCode"]}: exact matches={c["exactMatchCount"]}, API items={c["apiReturned"]}')
    print("Saved data/fanza_vr_code_check.json; live catalog was not changed.")

if __name__ == "__main__":
    main()
