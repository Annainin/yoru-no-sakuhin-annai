#!/usr/bin/env python3
"""Non-blocking capability audit for DMM Web Service metadata endpoints.

The audit reports only response shape/counts. It does not persist API payloads,
credentials, or personal data. A metadata endpoint failure must never block the
main product-catalog workflow.
"""
import json
import os
import time
import urllib.parse
import urllib.request

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
BASE = "https://api.dmm.com/affiliate/v3"
DELAY = 0.5
HITS = 100


def call(endpoint, params=None):
    query = {"api_id": API_ID, "affiliate_id": AFFILIATE_ID, "output": "json"}
    query.update(params or {})
    url = BASE + "/" + endpoint + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        payload = json.load(response)
    result = payload.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("unexpected response shape")
    status = str(result.get("status", "200"))
    if status not in ("200", "OK"):
        raise RuntimeError("API status " + status)
    return result


def find_video_floor(value):
    if isinstance(value, dict):
        code = str(value.get("floor_code", value.get("floorCode", value.get("code", "")))).lower()
        floor_id = value.get("floor_id", value.get("floorId", value.get("id")) )
        if code == "videoa" and floor_id not in (None, ""):
            return str(floor_id)
        for child in value.values():
            found = find_video_floor(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_video_floor(child)
            if found:
                return found
    return None


def find_collection(result, names):
    for name in names:
        value = result.get(name)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
    return []


def audit_endpoint(endpoint, params, collection_names):
    try:
        time.sleep(DELAY)
        result = call(endpoint, params)
        rows = find_collection(result, collection_names)
        total = result.get("total_count", result.get("result_count", "n/a"))
        print(
            f"{endpoint}: OK; total={total}; first_page={len(rows)}; "
            f"response_fields={','.join(sorted(result.keys()))}"
        )
        return True
    except Exception as exc:
        # Do not print request URLs or credential-bearing query strings.
        print(f"{endpoint}: unavailable ({type(exc).__name__}: {str(exc)[:180]})")
        return False


def main():
    if not API_ID or not AFFILIATE_ID:
        print("Metadata API audit skipped: credentials are not configured.")
        return 0

    try:
        floor_result = call("FloorList")
        floor_id = find_video_floor(floor_result)
        if not floor_id:
            print("FloorList: OK, but videoa floor_id was not identified.")
            return 0
        print(f"FloorList: OK; FANZA videoa floor_id={floor_id}")
    except Exception as exc:
        print(f"FloorList: unavailable ({type(exc).__name__}: {str(exc)[:180]})")
        return 0

    checks = [
        ("GenreSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1}, ("genre",)),
        ("MakerSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1}, ("maker",)),
        ("SeriesSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1}, ("series",)),
        ("AuthorSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1}, ("author",)),
        ("ActressSearch", {"hits": HITS, "offset": 1}, ("actress",)),
    ]
    passed = sum(audit_endpoint(*check) for check in checks)
    print(f"Metadata API audit finished: {passed}/{len(checks)} endpoints responded successfully.")
    print("No raw API payloads or credentials were written to disk.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
