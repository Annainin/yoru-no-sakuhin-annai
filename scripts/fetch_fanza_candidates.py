#!/usr/bin/env python3
"""Fetch a review-only batch of FANZA video candidates. Never edits the live catalog."""
import json, os, time, urllib.parse, urllib.request
from pathlib import Path

API_ID = os.environ["DMM_API_ID"]
AFFILIATE_ID = os.environ["DMM_AFFILIATE_ID"]
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
OUT = Path("data/fanza_candidates.json")
HITS = 100

def fetch(offset):
    params = {
        "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
        "site": "FANZA", "service": "digital", "floor": "videoa",
        "hits": HITS, "offset": offset, "sort": "rank", "output": "json"
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as res:
        return json.load(res)

def main():
    catalog = json.loads(Path("catalog.json").read_text(encoding="utf-8"))
    existing = {str(w.get("productCode", "")).replace("-", "").lower() for w in catalog.get("works", [])}
    payload = fetch(1)
    result = payload.get("result", {})
    items = result.get("items", [])
    candidates, skipped, seen = [], 0, set()
    for item in items:
        info = item.get("iteminfo") or {}
        code = str(item.get("product_code") or "").strip()
        cid = str(item.get("content_id") or "").strip()
        key = (code or cid).replace("-", "").lower()
        title = str(item.get("title") or "").strip()
        image = (item.get("imageURL") or {}).get("large") or (item.get("imageURL") or {}).get("list")
        affiliate = item.get("affiliateURL") or ""
        if not key or key in existing or key in seen or not title or not image or not affiliate:
            skipped += 1
            continue
        seen.add(key)
        actresses = info.get("actress") or []
        if isinstance(actresses, dict):
            actresses = [actresses]
        candidates.append({
            "productCode": code or cid,
            "contentId": cid,
            "title": title,
            "imageUrl": image,
            "affiliateUrl": affiliate,
            "productUrl": item.get("URL", ""),
            "releaseDate": item.get("date", ""),
            "duration": item.get("volume", ""),
            "maker": (info.get("maker") or [{}])[0].get("name", "") if isinstance(info.get("maker") or [], list) and info.get("maker") else "",
            "label": (info.get("label") or [{}])[0].get("name", "") if isinstance(info.get("label") or [], list) and info.get("label") else "",
            "actresses": [{"name": x.get("name", ""), "id": x.get("id", "")} for x in actresses if isinstance(x, dict)],
            "genres": [{"name": x.get("name", ""), "id": x.get("id", "")} for x in (info.get("genre") or []) if isinstance(x, dict)],
            "source": "DMM Webサービス 商品情報API",
            "reviewStatus": "needs_verification"
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "FANZA digital/videoa",
        "requested": HITS,
        "apiTotalCount": result.get("total_count"),
        "fetched": len(items),
        "newCandidates": len(candidates),
        "skippedExistingOrIncomplete": skipped,
        "candidates": candidates
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Fetched {len(items)} API items; {len(candidates)} new candidates; {skipped} skipped.")
    print("Saved review-only candidates to data/fanza_candidates.json. Live catalog was NOT changed.")

if __name__ == "__main__":
    main()
