#!/usr/bin/env python3
"""Fetch FANZA video candidates; the publisher validates before catalog updates."""
import json, os, time, urllib.parse, urllib.request
from pathlib import Path
try:
    from .fanza_review_state import collect_blocked_codes
except ImportError:
    from fanza_review_state import collect_blocked_codes

API_ID = os.environ.get("DMM_API_ID", "")
AFFILIATE_ID = os.environ.get("DMM_AFFILIATE_ID", "")
API_URL = "https://api.dmm.com/affiliate/v3/ItemList"
OUT = Path("data/fanza_candidates.json")
HITS_PER_REQUEST = 100
# DMM/FANZA reduced the ItemList API offset ceiling to 5,000 on 2026-12-21.
# Fetch the full available range within the current service limit.
API_MAX_OFFSET = 5000
REQUEST_DELAY_SECONDS = 0.25

ACTRESS_SEARCH_PAGE_SIZE = 100
# Expand beyond the initial 500 profiles while keeping API request volume bounded.
ACTRESS_DISCOVERY_PROFILE_LIMIT = 750
# Keep performer enrichment from consuming the full 30-minute workflow window.
ACTRESS_DISCOVERY_TIME_BUDGET_SECONDS = 16 * 60


def actress_search_offsets(total_count, page_size=ACTRESS_SEARCH_PAGE_SIZE, max_profiles=ACTRESS_DISCOVERY_PROFILE_LIMIT):
    """Return bounded ActressSearch page offsets, respecting the API page size."""
    try:
        total = max(0, int(total_count))
    except (TypeError, ValueError):
        total = 0
    if page_size < 1 or max_profiles < 0:
        raise ValueError("page_size must be positive and max_profiles non-negative")
    limit = min(total, max_profiles)
    return list(range(1, limit + 1, page_size))

def actress_discovery_time_remaining(deadline, now=None):
    """Return whether the optional performer-enrichment budget is still available."""
    current = time.monotonic() if now is None else now
    return current < deadline


def fetch(offset, extra_params=None):
    params = {
        "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
        "site": "FANZA", "service": "digital", "floor": "videoa",
        "hits": HITS_PER_REQUEST, "offset": offset, "sort": "date", "output": "json"
    }
    params.update(extra_params or {})
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
    # Transient API/network failures should not immediately abort the daily run.
    # Retry rate limits and server errors with a short exponential backoff.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as res:
                payload = json.load(res)
            if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
                raise ValueError(f"FANZA API returned an unexpected response at offset {offset}")
            return payload
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise
            if attempt == 3:
                raise
            wait = 2 ** (attempt + 1)
            print(f"FANZA API HTTP {exc.code} at offset {offset}; retrying in {wait}s ({attempt + 1}/3).")
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == 3:
                raise
            wait = 2 ** (attempt + 1)
            print(f"FANZA API/network error at offset {offset}: {exc}; retrying in {wait}s ({attempt + 1}/3).")
            time.sleep(wait)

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


def collect_known_codes(*sources):
    """Collect product-code aliases recursively from catalog and review records."""
    found = set()
    code_fields = ("productCode", "contentId", "imageContentId",
                   "manufacturerProductCode", "apiProductCode", "officialProductCode")
    def walk(value):
        if isinstance(value, dict):
            for field in code_fields:
                found.update(code_keys(value.get(field)))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    for source in sources:
        walk(source)
    return found


def collect_catalog_codes(catalog):
    """Backward-compatible helper for catalog-only duplicate checks."""
    return collect_known_codes(catalog)


def candidate_exclusion_codes(catalog, review_queue=None, verification=None):
    """Exclude cataloged and already-published works, not legacy editorial holds."""
    published = collect_blocked_codes(review_queue or {}, verification or {})["published"]
    return collect_known_codes(catalog) | published


def normalize_entities(items):
    """Keep only public-facing names and stable API IDs from ItemInfo arrays."""
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []
    normalized = []
    seen = set()
    for row in items:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        entity_id = str(row.get("id") or "").strip()
        key = (name, entity_id)
        if name and key not in seen:
            normalized.append({"name": name, "id": entity_id})
            seen.add(key)
    return normalized


def first_name(items):
    rows = normalize_entities(items)
    return rows[0]["name"] if rows else ""


def merge_actress_entities(primary, supplemental):
    """Merge iteminfo performers with performers proven by actress-filtered API results."""
    merged = []
    seen = set()
    for row in normalize_entities(primary) + normalize_entities(supplemental):
        key = (row["name"], row["id"])
        if key not in seen:
            seen.add(key)
            merged.append(row)
    return merged


def merge_duplicate_item_performers(existing_item, incoming_item):
    """Merge richer metadata when the same product appears in multiple API routes."""
    for field in ("product_code", "content_id", "title", "affiliateURL", "URL",
                  "date", "volume", "sampleImageURL", "sampleMovieURL",
                  "prices", "campaign", "review"):
        if not existing_item.get(field) and incoming_item.get(field):
            existing_item[field] = incoming_item[field]
    existing_image = existing_item.get("imageURL")
    incoming_image = incoming_item.get("imageURL")
    if isinstance(incoming_image, dict):
        merged_image = dict(existing_image) if isinstance(existing_image, dict) else {}
        for key, value in incoming_image.items():
            if not merged_image.get(key) and value:
                merged_image[key] = value
        existing_item["imageURL"] = merged_image
    existing_info = existing_item.get("iteminfo")
    if not isinstance(existing_info, dict):
        existing_info = {}
        existing_item["iteminfo"] = existing_info
    incoming_info = incoming_item.get("iteminfo") or {}
    if not isinstance(incoming_info, dict):
        incoming_info = {}
    for field in ("maker", "label", "genre", "series", "author", "director"):
        current = existing_info.get(field) or []
        added = incoming_info.get(field) or []
        existing_info[field] = merge_actress_entities(current, added)
    existing_info["actress"] = merge_actress_entities(
        existing_info.get("actress") or [],
        incoming_info.get("actress") or [],
    )
    existing_item["_discovered_actresses"] = merge_actress_entities(
        existing_item.get("_discovered_actresses") or [],
        incoming_item.get("_discovered_actresses") or [],
    )
    return existing_item


def sample_image_urls(value):
    """Extract only image URLs from the documented sampleImageURL structure."""
    found = []
    def walk(node, key=""):
        if isinstance(node, dict):
            for child_key, child in node.items():
                walk(child, str(child_key).lower())
        elif isinstance(node, list):
            for child in node:
                walk(child, key)
        elif isinstance(node, str) and key in ("image", "url"):
            if node.startswith("https://") and node not in found:
                found.append(node)
    walk(value)
    return found


def sample_movie_url(value):
    """Select one HTTPS sample player URL without guessing unsupported formats."""
    if not isinstance(value, dict):
        return ""
    preferred = ("size_560_360", "size_476_306", "size_720_480", "size_644_414")
    for key in preferred:
        url = value.get(key)
        if isinstance(url, str) and url.startswith("https://"):
            return url
    for url in value.values():
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return ""

def main():
    catalog = json.loads(Path("catalog.json").read_text(encoding="utf-8"))
    review_queue_path = Path("data/fanza_review_queue.json")
    verification_path = Path("data/fanza_official_verification.json")
    review_queue = json.loads(review_queue_path.read_text(encoding="utf-8")) if review_queue_path.exists() else {}
    verification = json.loads(verification_path.read_text(encoding="utf-8")) if verification_path.exists() else {}
    # Only cataloged/published works are excluded. Legacy editorial holds must not
    # suppress FANZA API products under the current API-first publication policy.
    existing = candidate_exclusion_codes(catalog, review_queue, verification)
    all_items, api_total = [], None
    # Fetch the first page to learn the API's available result count.
    first_payload = fetch(1)
    first_result = first_payload.get("result", {})
    api_total = first_result.get("total_count")
    try:
        available_count = max(0, int(api_total))
    except (TypeError, ValueError):
        available_count = API_MAX_OFFSET
    scan_target = min(available_count, API_MAX_OFFSET)
    first_items = first_result.get("items", [])
    all_items.extend(first_items)

    # Continue through every page exposed by the API (up to its current documented
    # 5,000-offset ceiling). Stop early if the API returns an empty page.
    offset = 1 + len(first_items)
    while offset <= scan_target and first_items:
        time.sleep(REQUEST_DELAY_SECONDS)
        payload = fetch(offset)
        result = payload.get("result", {})
        page_items = result.get("items", [])
        if not page_items:
            break
        all_items.extend(page_items)
        first_items = page_items
        offset += len(page_items)

    base_scan_fetched = len(all_items)

    # Add a bounded actress-specific discovery route beyond the global ItemList window.
    actress_discovery_fetched = 0
    actress_discovery_profiles = 0
    actress_discovery_profiles_available = 0
    actress_discovery_profiles_without_id = 0
    actress_discovery_profiles_attempted = 0
    actress_discovery_time_limited = False
    actress_discovery_deadline = time.monotonic() + ACTRESS_DISCOVERY_TIME_BUDGET_SECONDS
    try:
        time.sleep(1.0)
        actress_rows = []
        actress_params = {
            "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
            "hits": ACTRESS_SEARCH_PAGE_SIZE, "offset": 1, "output": "json"
        }
        actress_url = "https://api.dmm.com/affiliate/v3/ActressSearch?" + urllib.parse.urlencode(actress_params)
        actress_req = urllib.request.Request(actress_url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
        with urllib.request.urlopen(actress_req, timeout=40) as response:
            actress_payload = json.load(response)
        actress_result = actress_payload.get("result", {})
        actress_total = actress_result.get("total_count", 0)
        page_rows = actress_result.get("actress", [])
        if isinstance(page_rows, dict):
            page_rows = [page_rows]
        actress_rows.extend(page_rows)
        for page_offset in actress_search_offsets(actress_total):
            if page_offset == 1:
                continue
            if not actress_discovery_time_remaining(actress_discovery_deadline):
                actress_discovery_time_limited = True
                break
            time.sleep(0.5)
            actress_params = {
                "api_id": API_ID, "affiliate_id": AFFILIATE_ID,
                "hits": ACTRESS_SEARCH_PAGE_SIZE, "offset": page_offset, "output": "json"
            }
            actress_url = "https://api.dmm.com/affiliate/v3/ActressSearch?" + urllib.parse.urlencode(actress_params)
            actress_req = urllib.request.Request(actress_url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
            with urllib.request.urlopen(actress_req, timeout=40) as response:
                actress_payload = json.load(response)
            page_rows = actress_payload.get("result", {}).get("actress", [])
            if isinstance(page_rows, dict):
                page_rows = [page_rows]
            actress_rows.extend(page_rows)
        actress_discovery_profiles_available = len(actress_rows)
        unique_actresses = []
        seen_actress_ids = set()
        for actress in actress_rows:
            actress_id = str(actress.get("id") or actress.get("actress_id") or "").strip()
            if actress_id and actress_id not in seen_actress_ids:
                seen_actress_ids.add(actress_id)
                unique_actresses.append(actress)
        for actress in unique_actresses[:ACTRESS_DISCOVERY_PROFILE_LIMIT]:
            if not actress_discovery_time_remaining(actress_discovery_deadline):
                actress_discovery_time_limited = True
                break
            actress_id = str(actress.get("id") or actress.get("actress_id") or "").strip()
            actress_name = str(actress.get("name") or actress.get("actress_name") or "").strip()
            if not actress_id or not actress_name:
                actress_discovery_profiles_without_id += 1
                continue
            time.sleep(0.75)
            if not actress_discovery_time_remaining(actress_discovery_deadline):
                actress_discovery_time_limited = True
                break
            actress_discovery_profiles_attempted += 1
            # Indexed array parameters match the API's multi-article filter format.
            payload = fetch(1, {"article[0]": "actress", "article_id[0]": actress_id})
            rows = payload.get("result", {}).get("items", [])
            if rows:
                # The API filter itself is authoritative evidence that this performer
                # is associated with each returned work, even if iteminfo.actress is sparse.
                for row in rows:
                    row.setdefault("_discovered_actresses", []).append(
                        {"name": actress_name, "id": actress_id}
                    )
                all_items.extend(rows)
                actress_discovery_fetched += len(rows)
                actress_discovery_profiles += 1
        print(
            f"Actress discovery: {actress_discovery_profiles} profiles queried with results / "
            f"{actress_discovery_profiles_available} returned; "
            f"{actress_discovery_profiles_attempted} queried; "
            f"{actress_discovery_profiles_without_id} lacked usable IDs/names; "
            f"{actress_discovery_fetched} additional product rows fetched; "
            f"time_budget_reached={actress_discovery_time_limited}."
        )
    except Exception as exc:
        print(f"Actress discovery unavailable ({type(exc).__name__}); continuing with primary scan.")

    # Expand discovery through bounded maker, series, and genre routes.
    # These metadata endpoints are independently audited; failures here never block the primary scan.
    dimension_counts = {"maker": {"profiles": 0, "rows": 0, "attempted": 0, "errors": 0}, "series": {"profiles": 0, "rows": 0, "attempted": 0, "errors": 0}, "genre": {"profiles": 0, "rows": 0, "attempted": 0, "errors": 0}}
    dimension_specs = [
        ("maker", "MakerSearch", "maker", {"floor_id": 43}),
        ("series", "SeriesSearch", "series", {"floor_id": 43}),
        ("genre", "GenreSearch", "genre", {"floor_id": 43}),
    ]
    for dimension, endpoint, collection, base_params in dimension_specs:
        try:
            time.sleep(0.75)
            query = {"api_id": API_ID, "affiliate_id": AFFILIATE_ID, "hits": 100, "offset": 1, "output": "json"}
            query.update(base_params)
            url = f"https://api.dmm.com/affiliate/v3/{endpoint}?" + urllib.parse.urlencode(query)
            req = urllib.request.Request(url, headers={"User-Agent": "YoruNoSakuhinAnnai/1.0"})
            with urllib.request.urlopen(req, timeout=40) as response:
                payload = json.load(response)
            rows = payload.get("result", {}).get(collection, [])
            if isinstance(rows, dict):
                rows = [rows]
            if rows:
                print(f"{dimension.title()} search sample fields: {','.join(sorted(rows[0].keys()))}")
            # Use indexed array syntax for article/article_id filters.
            for entity in rows[:20]:
                entity_id = str(entity.get("id") or entity.get(dimension + "_id") or "").strip()
                if not entity_id:
                    continue
                dimension_counts[dimension]["attempted"] += 1
                time.sleep(0.75)
                try:
                    item_payload = fetch(1, {"article[0]": dimension, "article_id[0]": entity_id})
                    products = item_payload.get("result", {}).get("items", [])
                    if products:
                        all_items.extend(products)
                        dimension_counts[dimension]["rows"] += len(products)
                        dimension_counts[dimension]["profiles"] += 1
                except Exception as route_exc:
                    dimension_counts[dimension]["errors"] += 1
                    print(f"{dimension.title()} item route failed for one profile ({type(route_exc).__name__}).")
            print(f"{dimension.title()} discovery: {dimension_counts[dimension]['profiles']} profiles with results / {dimension_counts[dimension]['attempted']} attempted; {dimension_counts[dimension]['rows']} rows; {dimension_counts[dimension]['errors']} errors.")
        except Exception as exc:
            dimension_counts[dimension]["errors"] += 1
            print(f"{dimension.title()} discovery unavailable ({type(exc).__name__}); continuing with other routes.")

    candidates, skipped, seen = [], 0, {}
    processed_items = set()
    candidate_index_by_item = {}
    for item in all_items:
        code = str(item.get("product_code") or "").strip()
        cid = str(item.get("content_id") or "").strip()
        item_keys = code_keys(code) | code_keys(cid)
        if not item_keys or item_keys.intersection(existing):
            skipped += 1
            continue

        duplicate = next((seen[key] for key in item_keys if key in seen), None)
        if duplicate is not None:
            merge_duplicate_item_performers(duplicate, item)
            item = duplicate
            # New aliases from later routes must resolve to this merged record.
            for key in item_keys:
                seen[key] = item
        else:
            # Register identity even when this first API response is sparse;
            # a later route may supply the required title, image, or link.
            for key in item_keys:
                seen[key] = item

        item_identity = id(item)
        title = str(item.get("title") or "").strip()
        image_data = item.get("imageURL") or {}
        image = image_data.get("large") or image_data.get("list") if isinstance(image_data, dict) else ""
        affiliate = item.get("affiliateURL") or ""
        if not title or not image or not affiliate:
            skipped += 1
            continue
        processed_items.add(item_identity)

        info = item.get("iteminfo") or {}
        actresses = info.get("actress") or []
        if isinstance(actresses, dict):
            actresses = [actresses]
        discovered_actresses = item.get("_discovered_actresses") or []
        if isinstance(discovered_actresses, dict):
            discovered_actresses = [discovered_actresses]
        actresses = merge_actress_entities(actresses, discovered_actresses)
        makers = normalize_entities(info.get("maker") or [])
        labels = normalize_entities(info.get("label") or [])
        genres = normalize_entities(info.get("genre") or [])
        series = normalize_entities(info.get("series") or [])
        authors = normalize_entities(info.get("author") or [])
        directors = normalize_entities(info.get("director") or [])
        normalized_actresses = normalize_entities(actresses)
        candidate = {
            "productCode": code or cid,
            "contentId": cid,
            "title": title,
            "imageUrl": image,
            "affiliateUrl": affiliate,
            "productUrl": item.get("URL", ""),
            "releaseDate": item.get("date", ""),
            "duration": item.get("volume", ""),
            "maker": makers[0]["name"] if makers else "",
            "makerId": makers[0]["id"] if makers else "",
            "label": labels[0]["name"] if labels else "",
            "labelId": labels[0]["id"] if labels else "",
            "actresses": normalized_actresses,
            "genres": genres,
            "series": series,
            "authors": authors,
            "directors": directors,
            "sampleImages": sample_image_urls(item.get("sampleImageURL") or {}),
            "sampleMovieUrl": sample_movie_url(item.get("sampleMovieURL") or {}),
            "prices": item.get("prices") or {},
            "campaigns": item.get("campaign") or [],
            "review": item.get("review") or {},
            "source": "DMM Webサービス 商品情報API",
            "reviewStatus": "needs_verification"
        }
        if item_identity in candidate_index_by_item:
            candidates[candidate_index_by_item[item_identity]] = candidate
            skipped += 1
        else:
            candidate_index_by_item[item_identity] = len(candidates)
            candidates.append(candidate)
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
        "scanLimit": scan_target,
        "apiMaxOffset": API_MAX_OFFSET,
        "requestedPerPage": HITS_PER_REQUEST,
        "apiTotalCount": api_total,
        "fetched": base_scan_fetched,
        "actressDiscoveryFetched": actress_discovery_fetched,
        "actressDiscoveryProfiles": actress_discovery_profiles,
        "actressDiscoveryProfilesAttempted": actress_discovery_profiles_attempted,
        "actressDiscoveryTimeBudgetSeconds": ACTRESS_DISCOVERY_TIME_BUDGET_SECONDS,
        "actressDiscoveryTimeBudgetReached": actress_discovery_time_limited,
        "makerDiscoveryFetched": dimension_counts["maker"]["rows"],
        "makerDiscoveryProfiles": dimension_counts["maker"]["profiles"],
        "makerDiscoveryAttempted": dimension_counts["maker"]["attempted"],
        "makerDiscoveryErrors": dimension_counts["maker"]["errors"],
        "seriesDiscoveryFetched": dimension_counts["series"]["rows"],
        "seriesDiscoveryProfiles": dimension_counts["series"]["profiles"],
        "seriesDiscoveryAttempted": dimension_counts["series"]["attempted"],
        "seriesDiscoveryErrors": dimension_counts["series"]["errors"],
        "genreDiscoveryFetched": dimension_counts["genre"]["rows"],
        "genreDiscoveryProfiles": dimension_counts["genre"]["profiles"],
        "genreDiscoveryAttempted": dimension_counts["genre"]["attempted"],
        "genreDiscoveryErrors": dimension_counts["genre"]["errors"],
        "combinedRowsReviewed": len(all_items),
        "newCandidates": len(candidates),
        "vrCandidates": vr_count,
        "latestCandidateReleaseDate": release_dates[-1] if release_dates else None,
        "oldestCandidateReleaseDate": release_dates[0] if release_dates else None,
        "skippedExistingOrIncomplete": skipped,
        "candidates": candidates
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Primary scan: {base_scan_fetched} of {api_total}; actress discovery {actress_discovery_fetched} rows; maker {dimension_counts['maker']['rows']}; series {dimension_counts['series']['rows']}; genre {dimension_counts['genre']['rows']}; combined {len(all_items)} rows reviewed; {len(candidates)} new candidates; {vr_count} VR candidates; {skipped} skipped.")
    print(f"Candidate release-date range: {release_dates[0] if release_dates else 'n/a'} to {release_dates[-1] if release_dates else 'n/a'}.")
    print("Saved review-only candidates to data/fanza_candidates.json. Live catalog was NOT changed.")

if __name__ == "__main__":
    main()
