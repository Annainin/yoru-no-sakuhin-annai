#!/usr/bin/env python3
"""Probe the complementary DMM Web Service APIs for the FANZA video floor.

Only aggregate counts and field names are printed. Raw API responses are kept in
memory for the duration of this job and are never written to the repository.
"""
import json
import os
import time
import urllib.parse
import urllib.request

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
BASE = "https://api.dmm.com/affiliate/v3"
DELAY = 0.25
HITS = 100


def call(endpoint, params=None):
    query = {
        "api_id": API_ID,
        "affiliate_id": AFFILIATE_ID,
        "output": "json",
    }
    query.update(params or {})
    url = BASE + "/" + endpoint + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    with urllib.request.urlopen(req, timeout=40) as response:
        payload = json.load(response)
    result = payload.get("result", {})
    if not isinstance(result, dict):
        raise RuntimeError(endpoint + ": unexpected API response")
    if str(result.get("status", "200")) not in ("200", "OK"):
        raise RuntimeError(endpoint + ": API status " + str(result.get("status")))
    return result


def find_video_floor(value):
    if isinstance(value, dict):
        code = str(value.get("floor_code", value.get("floorCode", ""))).lower()
        floor_id = value.get("floor_id", value.get("floorId"))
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


def report(name, result, collection_names):
    rows = find_collection(result, collection_names)
    print(
        f"{name}: total_count={result.get('total_count', 'n/a')}, "
        f"first_page={len(rows)}, fields={','.join(sorted(result.keys()))}"
    )
    return rows


def main():
    if not API_ID or not AFFILIATE_ID:
        raise SystemExit("DMM API credentials are not configured")

    floor_result = call("FloorList")
    floor_id = find_video_floor(floor_result)
    if not floor_id:
        raise SystemExit("FloorList did not return the FANZA videoa floor_id")
    print(f"FloorList: FANZA digital/videoa floor_id={floor_id}")

    time.sleep(DELAY)
    genre = call("GenreSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1})
    genres = report("GenreSearch", genre, ("genre",))
    time.sleep(DELAY)
    maker = call("MakerSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1})
    makers = report("MakerSearch", maker, ("maker",))
    time.sleep(DELAY)
    series = call("SeriesSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1})
    series_rows = report("SeriesSearch", series, ("series",))
    time.sleep(DELAY)
    author = call("AuthorSearch", {"floor_id": floor_id, "hits": HITS, "offset": 1})
    authors = report("AuthorSearch", author, ("author",))
    time.sleep(DELAY)
    actress = call("ActressSearch", {"hits": HITS, "offset": 1})
    actresses = report("ActressSearch", actress, ("actress",))

    # This is an API availability/shape check, not a public data export.
    print(
        "Complementary API check passed: "
        f"genre={len(genres)}, maker={len(makers)}, series={len(series_rows)}, "
        f"author={len(authors)}, actress={len(actresses)} records on first pages."
    )
    print("Raw metadata responses were not written to disk or committed.")


if __name__ == "__main__":
    main()
