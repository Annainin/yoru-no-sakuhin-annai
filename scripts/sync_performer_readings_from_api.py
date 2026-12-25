#!/usr/bin/env python3
"""Fill missing performer readings from the official DMM ActressSearch API.

Only exact performer-name matches with a non-empty API ruby are accepted.
Existing manually verified readings and their sources are never overwritten.
"""
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

API_ID = os.environ.get("DMM_API_ID", "").strip()
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "").strip()
API_URL = "https://api.dmm.com/affiliate/v3/ActressSearch"
API_DOCS = "https://affiliate.dmm.com/api/"
CATALOG = Path("catalog.json")
DELAY_SECONDS = 0.25
TIMEOUT_SECONDS = 30


def normalize_name(value):
    """Normalize only width/spacing; do not fuzzy-match different names."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or "")).strip()).casefold()


def to_hiragana(value):
    chars = []
    for char in str(value or "").strip():
        code = ord(char)
        if 0x30A1 <= code <= 0x30F6:
            char = chr(code - 0x60)
        chars.append(char)
    return "".join(chars)


def is_kana_reading(value):
    value = str(value or "").strip()
    return bool(value) and bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", value))


def extract_actresses(result):
    rows = result.get("actress") or result.get("actresses") or []
    if isinstance(rows, dict):
        rows = [rows]
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def lookup_reading(name):
    params = {
        "api_id": API_ID,
        "affiliate_id": AFFILIATE_ID,
        "keyword": name,
        "hits": 100,
        "offset": 1,
        "output": "json",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        payload = json.load(response)

    result = payload.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("Unexpected ActressSearch response shape")
    status = str(result.get("status", "200"))
    if status not in ("200", "OK"):
        raise RuntimeError("ActressSearch returned a non-success status")

    exact = [
        row for row in extract_actresses(result)
        if normalize_name(row.get("name")) == normalize_name(name)
    ]
    readings = {
        to_hiragana(row.get("ruby"))
        for row in exact
        if is_kana_reading(row.get("ruby"))
    }
    # Ambiguous conflicting exact matches are intentionally left for manual review.
    if len(readings) != 1:
        return ""
    return readings.pop()


def main():
    if not API_ID or not AFFILIATE_ID:
        print("Actress ruby sync skipped: DMM API credentials are not configured.")
        return 0

    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    performers = catalog.get("performers", [])
    targets = [
        performer for performer in performers
        if isinstance(performer, dict)
        and str(performer.get("name") or "").strip()
        and not str(performer.get("reading") or "").strip()
    ]
    updated = 0
    misses = 0
    errors = 0
    total = len(targets)

    print(f"DMM ActressSearch ruby sync: checking {total} performers without a saved reading.")
    for index, performer in enumerate(targets, 1):
        name = str(performer["name"]).strip()
        try:
            reading = lookup_reading(name)
            if reading:
                performer["reading"] = reading
                performer["readingSourceUrl"] = API_DOCS
                performer["readingSourceLabel"] = "DMM Webサービス ActressSearch API（ruby）"
                updated += 1
                print(f"Reading obtained: {name}")
            else:
                misses += 1
        except Exception as exc:
            errors += 1
            print(f"Lookup skipped for {name}: {type(exc).__name__}")
        if index % 25 == 0 or index == total:
            print(
                f"Progress: {index}/{total}; updated={updated}; "
                f"no exact API reading={misses}; errors={errors}",
                flush=True,
            )
        if index < total:
            time.sleep(DELAY_SECONDS)

    if updated:
        catalog["updatedAt"] = time.strftime("%Y-%m-%d", time.gmtime())
        CATALOG.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(
        f"Actress ruby sync complete: updated={updated}, "
        f"no exact API reading={misses}, errors={errors}, "
        f"total performers={len(performers)}."
    )
    print("Existing readings, source URLs, and all work records were left unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
