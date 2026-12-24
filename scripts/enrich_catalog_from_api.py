#!/usr/bin/env python3
"""Enrich existing catalog records with supplemental fields from FANZA ItemList.

Official/manual verification fields are never overwritten. Only exact product
code or content_id matches are accepted; API misses are skipped without guesses.
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
CATALOG = Path("catalog.json")
DELAY = 0.35


def api_item(work):
    params = {
        "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
        "site": "FANZA", "service": "digital", "floor": "videoa",
        "hits": 10, "sort": "match", "output": "json"
    }
    if work.get("contentId"):
        params["cid"] = work["contentId"]
    else:
        params["keyword"] = work.get("productCode", "")
    if not params.get("cid") and not params.get("keyword"):
        return None
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        payload = json.load(response)
    result = payload.get("result") or {}
    rows = result.get("items") or []
    def aliases(value):
        compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
        found = {compact} if compact else set()
        match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
        if match:
            found.add(match.group(1) + str(int(match.group(2))))
        return found
    wanted = aliases(work.get("productCode"))
    wanted_cid = str(work.get("contentId") or "").lower()
    for row in rows:
        code = row.get("product_code") or ""
        cid = str(row.get("content_id") or "").lower()
        if (wanted and wanted.intersection(aliases(code))) or (wanted_cid and cid == wanted_cid):
            return row
    return None


def entities(value):
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    out, seen = [], set()
    for row in value:
        if not isinstance(row, dict):
            continue
        name, entity_id = str(row.get("name") or "").strip(), str(row.get("id") or "").strip()
        if name and (name, entity_id) not in seen:
            out.append({"name": name, "id": entity_id})
            seen.add((name, entity_id))
    return out


def sample_images(value):
    out = []
    def walk(node, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, str(k).lower())
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str) and key in ("image", "url") and node.startswith("https://") and node not in out:
            out.append(node)
    walk(value)
    return out[:12]


def sample_movie(value):
    if not isinstance(value, dict):
        return ""
    for key in ("size_560_360", "size_476_306", "size_720_480", "size_644_414"):
        url = value.get(key)
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return next((v for v in value.values() if isinstance(v, str) and v.startswith("https://")), "")


def main():
    if not API_ID or not AFFILIATE_ID:
        print("Catalog enrichment skipped: API credentials are not configured.")
        return 0
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    enriched = 0
    misses = 0
    errors = 0
    skipped_api_records = 0
    skipped_official_records = 0
    works = catalog.get("works", [])
    total = len(works)
    for index, work in enumerate(works, 1):
        # API-origin records are already populated by the publisher; querying
        # them again on every daily run only adds latency and duplicate misses.
        if work.get("verificationStatus") == "fanza_api_item":
            skipped_api_records += 1
            continue
        # Manually verified maker records are intentionally curated from
        # official sources. Re-querying them by keyword adds latency without
        # improving the verified catalog, so skip them in supplemental lookup.
        if str(work.get("verificationStatus") or "").startswith("official_"):
            skipped_official_records += 1
            continue
        if index == 1 or index % 10 == 0 or index == total:
            print(f"Supplemental lookup progress: {index}/{total} catalog records checked; API-origin skipped={skipped_api_records}; official records skipped={skipped_official_records}.", flush=True)
        try:
            time.sleep(DELAY)
            item = api_item(work)
            if not item:
                misses += 1
                continue
            info = item.get("iteminfo") or {}
            fields = {
                "sampleImages": sample_images(item.get("sampleImageURL") or {}),
                "sampleMovieUrl": sample_movie(item.get("sampleMovieURL") or {}),
                "prices": item.get("prices") or {},
                "campaigns": item.get("campaign") or [],
                "review": item.get("review") or {},
                "series": entities(info.get("series") or []),
                "authors": entities(info.get("author") or []),
                "directors": entities(info.get("director") or []),
                "makerId": (entities(info.get("maker") or []) or [{}])[0].get("id", ""),
                "labelId": (entities(info.get("label") or []) or [{}])[0].get("id", ""),
            }
            changed = False
            for key, value in fields.items():
                if value and work.get(key) != value:
                    work[key] = value
                    changed = True
            if changed:
                enriched += 1
        except Exception as exc:
            errors += 1
            print(f"Supplemental lookup skipped for {work.get('productCode','unknown')}: {type(exc).__name__}")
    if enriched:
        catalog["updatedAt"] = time.strftime("%Y-%m-%d", time.gmtime())
        CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Supplemental API enrichment: changed={enriched}, exact-match misses={misses}, errors={errors}, API-origin records skipped={skipped_api_records}, official records skipped={skipped_official_records}.")
    print("Original titles, official verification status, source links, and affiliate links were not overwritten.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
