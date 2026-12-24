#!/usr/bin/env python3
"""Fetch the newest review-only FANZA video candidates. Never edits the live catalog."""
import json, os, time, urllib.parse, urllib.request
from pathlib import Path

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
OUT = Path("data/fanza_candidates.json")
HITS_PER_REQUEST = 100
SCAN_LIMIT = 1000

def fetch(offset):
    params = {
        "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
        "site": "FANZA", "service": "digital", "floor": "videoa",
        "hits": HITS_PER_REQUEST, "offset": offset, "sort": "date", "output": "json"
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as res:
        return json.load(res)

def code_keys(value):
    """Return compact and zero-padding-insensitive product-code aliases."""
    compact = "".join(ch for ch in str(value or "").lower() if ch.isalnum())
    if not compact:
        return set()
    keys = {compact}
    import re
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def collect_catalog_codes(catalog):
    """Collect every known product/content/image code from catalog works."""
    found = set()
    for work in catalog.get("works", []):
        for field in ("productCode", "contentId", "imageContentId",
                      "manufacturerProductCode", "apiProductCode", "officialProductCode"):
            found.update(code_keys(work.get(field)))
    return found


def first_name(items):
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        return ""
    return str(items[0].get("name", "")) if isinstance(items[0], dict) else ""

def main():
    catalog = json.loads(Path("catalog.json").read_text(encoding="utf-8"))
    existing = collect_catalog_codes(catalog)
    all_items, api_total = [], None
    for offset in range(1, SCAN_LIMIT + 1, HITS_PER_REQUEST):
        payload = fetch(offset)
        result = payload.get("result", {})
        api_total = result.get("total_count", api_total)
        all_items.extend(result.get("items", []))
        time.sleep(0.25)

    candidates, skipped, seen = [], 0, set()
    for item in all_items:
        info = item.get("iteminfo") or {}
        code = str(item.get("product_code") or "").strip()
        cid = str(item.get("content_id") or "").strip()
        item_keys = code_keys(code) | code_keys(cid)
        title = str(item.get("title") or "").strip()
        image = (item.get("imageURL") or {}).get("large") or (item.get("imageURL") or {}).get("list")
        affiliate = item.get("affiliateURL") or ""
        if not item_keys or item_keys.intersection(existing) or item_keys.intersection(seen) or not title or not image or not affiliate:
            skipped += 1
            continue
        # Track both aliases so a later API row cannot reintroduce the same work
        # under a different product_code/content_id representation.
        seen.update(item_keys)
        actresses = info.get("actress") or []
        if isinstance(actresses, dict):
            actresses = [actresses]
        makers = info.get("maker") or []
        labels = info.get("label") or []
        genres = info.get("genre") or []
        candidates.append({
            "productCode": code or cid,
            "contentId": cid,
            "title": title,
            "imageUrl": image,
            "affiliateUrl": affiliate,
            "productUrl": item.get("URL", ""),
            "releaseDate": item.get("date", ""),
            "duration": item.get("volume", ""),
            "maker": first_name(makers),
            "label": first_name(labels),
            "actresses": [{"name": x.get("name", ""), "id": x.get("id", "")} for x in actresses if isinstance(x, dict)],
            "genres": [{"name": x.get("name", ""), "id": x.get("id", "")} for x in genres if isinstance(x, dict)],
            "source": "DMM Webサービス 商品情報API",
            "reviewStatus": "needs_verification"
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    release_dates = sorted(
        str(x.get("releaseDate", ""))[:10]
        for x in candidates if str(x.get("releaseDate", ""))[:10]
    )
    vr_count = sum(1 for x in candidates if any("VR" in str(g.get("name", "")).upper() for g in x["genres"]))
    OUT.write_text(json.dumps({
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "FANZA digital/videoa",
        "sortOrder": "date",
        "scanLimit": SCAN_LIMIT,
        "requestedPerPage": HITS_PER_REQUEST,
        "apiTotalCount": api_total,
        "fetched": len(all_items),
        "newCandidates": len(candidates),
        "vrCandidates": vr_count,
        "latestCandidateReleaseDate": release_dates[-1] if release_dates else None,
        "oldestCandidateReleaseDate": release_dates[0] if release_dates else None,
        "skippedExistingOrIncomplete": skipped,
        "candidates": candidates
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Scanned {len(all_items)} API items; {len(candidates)} new candidates; {vr_count} VR candidates; {skipped} skipped.")
    print(f"Candidate release-date range: {release_dates[0] if release_dates else 'n/a'} to {release_dates[-1] if release_dates else 'n/a'}.")
    print("Saved review-only candidates to data/fanza_candidates.json. Live catalog was NOT changed.")

if __name__ == "__main__":
    main()
