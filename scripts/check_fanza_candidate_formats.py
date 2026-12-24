#!/usr/bin/env python3
"""Check whether prioritized FANZA video candidates also have an exact DVD-floor API item."""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
INPUT = Path("data/fanza_priority_review.json")
OUTPUT = Path("data/fanza_candidate_formats.json")


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def code_keys(value):
    """Return strict and zero-padding-normalized product-code keys."""
    compact = normalize(value)
    if not compact:
        return set()
    keys = {compact}
    match = re.fullmatch(r"([a-z]+)0*(\\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def fetch_dvd(keyword):
    params = {
        "api_id": API_ID,
        "affiliate_id": AFFILIATE_ID,
        "site": "FANZA",
        "service": "mono",
        "floor": "dvd",
        "hits": 100,
        "offset": 1,
        "sort": "match",
        "keyword": keyword,
        "output": "json",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        return json.load(response)


def clean_match(item):
    info = item.get("iteminfo") or {}
    def names(key):
        raw = info.get(key) or []
        if isinstance(raw, dict):
            raw = [raw]
        return [str(x.get("name", "")) for x in raw if isinstance(x, dict)]
    return {
        "productCode": item.get("product_code", ""),
        "contentId": item.get("content_id", ""),
        "title": item.get("title", ""),
        "productUrl": item.get("URL", ""),
        "affiliateUrl": item.get("affiliateURL", ""),
        "releaseDate": item.get("date", ""),
        "duration": item.get("volume", ""),
        "maker": names("maker"),
        "label": names("label"),
        "actresses": names("actress"),
        "format": "mono/dvd",
    }


def main():
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    results = []
    for candidate in data.get("candidates", []):
        targets = set()
        for value in (candidate.get("productCode"), candidate.get("officialProductCode")):
            targets.update(code_keys(value))
        terms = []
        for raw in (candidate.get("productCode"), candidate.get("officialProductCode")):
            term = str(raw or "").strip()
            if term and term not in terms:
                terms.append(term)

        matches = {}
        errors = []
        for term in terms:
            try:
                payload = fetch_dvd(term)
                items = payload.get("result", {}).get("items", [])
                for item in items:
                    item_codes = set()
                    for value in (item.get("product_code"), item.get("content_id")):
                        item_codes.update(code_keys(value))
                    if targets.intersection(item_codes):
                        row = clean_match(item)
                        key = normalize(row.get("productCode")) or normalize(row.get("contentId"))
                        matches[key] = row
            except Exception as exc:
                errors.append(f"{term}: {type(exc).__name__}: {exc}")
            time.sleep(0.2)

        digital = {
            "format": "digital/videoa",
            "productCode": candidate.get("productCode", ""),
            "contentId": candidate.get("contentId", ""),
            "productUrl": candidate.get("productUrl", ""),
            "affiliateUrl": candidate.get("affiliateUrl", ""),
            "source": "DMM API candidate batch",
        }
        dvd_matches = list(matches.values())
        results.append({
            "productCode": candidate.get("productCode", ""),
            "officialProductCode": candidate.get("officialProductCode"),
            "performerCandidate": candidate.get("performerCandidate", ""),
            "workType": candidate.get("workType", ""),
            "verificationStatus": candidate.get("verificationStatus", ""),
            "formats": {
                "digitalVideoa": digital,
                "monoDvd": dvd_matches,
            },
            "dvdApiStatus": "exact_match" if dvd_matches else ("api_error" if errors else "no_exact_match"),
            "lookupKeywords": terms,
            "errors": errors,
        })

    output = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "source": "DMM Webサービス 商品情報API",
        "checkedServiceFloor": "FANZA / mono / dvd",
        "candidateCount": len(results),
        "exactDvdMatches": sum(1 for row in results if row["dvdApiStatus"] == "exact_match"),
        "noExactDvdMatch": sum(1 for row in results if row["dvdApiStatus"] == "no_exact_match"),
        "apiErrors": sum(1 for row in results if row["dvdApiStatus"] == "api_error"),
        "importantLimitations": [
            "配信(videoa)は候補ファイルに取得済みのAPI商品情報を記録。",
            "DVDは品番または公式品番の完全一致だけを採用。部分一致は採用しない。",
            "APIに完全一致がない場合でも、他の販売形式が存在しないと断定しない。",
            "この確認は公開カタログを変更しない。"
        ],
        "results": results,
    }
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Checked {len(results)} candidates; {output['exactDvdMatches']} exact DVD matches; {output['apiErrors']} API errors.")
    print("Review-only. Live catalog was NOT changed.")


if __name__ == "__main__":
    main()
