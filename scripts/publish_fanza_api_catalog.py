#!/usr/bin/env python3
"""Publish every eligible FANZA API record into the static catalog.
The daily workflow runs this after a fresh API scan and commits only after validation."""
import json
import re
import html
import sys
import os
import hashlib
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlparse, parse_qs
try:
    from .fanza_review_state import collect_blocked_codes
except ImportError:
    from fanza_review_state import collect_blocked_codes
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog.json"
CANDIDATES = ROOT / "data/fanza_candidates.json"
WORK_TEMPLATE = ROOT / "work-mngs00079.html"
PERFORMER_TEMPLATE = ROOT / "performer-satsuki-nao.html"
BASE = "https://annainin.github.io/yoru-no-sakuhin-annai/"

JST = ZoneInfo("Asia/Tokyo")


def current_jst_date(now=None):
    """Return the Japan calendar date, independent of the GitHub runner timezone."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return moment.astimezone(JST).date()

# FANZA API-listed products, including compilations and collections, are eligible
# for the same technical data-quality checks as other catalog entries.
# Do not exclude a product based on title/format keywords.
HOLD_RE = {}

def safe_https(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        p = urlparse(value.strip())
        _ = p.port
    except ValueError:
        return False
    return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password

def compact(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def image_path_identifier(image_url):
    """Return the API-provided image folder token for path-integrity validation."""
    if not safe_https(image_url):
        return ""
    segments = [part for part in urlparse(image_url).path.split("/") if part]
    return segments[-2] if len(segments) >= 2 else ""

def performer_catalog_id(api_id, name, performer_by_id):
    """Prefer FANZA's performer ID, but fall back to a stable name ID on ID collisions."""
    normalized_api_id = compact(api_id)
    performer_id = (
        "fanza-" + normalized_api_id
        if normalized_api_id
        else "fanza-name-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    )
    existing = performer_by_id.get(performer_id)
    if existing and existing.get("name") != name:
        performer_id = "fanza-name-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    return performer_id


def publication_batch(eligible):
    """Prioritize single-performer works, then newest releases; retain every eligible record."""
    batch = list(eligible)
    # Preserve compatibility with callers/tests that pass non-record placeholders.
    if not all(
        isinstance(row, tuple) and len(row) >= 3 and isinstance(row[2], dict)
        for row in batch
    ):
        return batch
    # Stable two-pass sort: newest release first within each performer-count group,
    # while all single-performer products are processed before multi-performer ones.
    batch.sort(key=lambda row: (row[0], row[1]), reverse=True)
    batch.sort(
        key=lambda row: len(normalize_actresses(row[2].get("actresses") or []) or []) != 1
    )
    return batch


def normalize_actresses(actresses):
    """Keep all named API performers; an API ID is optional metadata."""
    if not isinstance(actresses, list) or not actresses:
        return None
    normalized = []
    seen = set()
    for actress in actresses:
        if not isinstance(actress, dict):
            continue
        name = str(actress.get("name") or "").strip()
        api_id = str(actress.get("id") or "").strip()
        if not name:
            continue
        key = (compact(api_id), name)
        if key not in seen:
            seen.add(key)
            normalized.append({"name": name, "id": api_id})
    return normalized or None


def serialize_catalog(catalog):
    """Serialize catalog as exactly one valid JSON document with a final newline."""
    return json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"


def code_keys(value):
    key = compact(value)
    if not key:
        return set()
    found = {key}
    m = re.fullmatch(r"([a-z]+)0*(\d+)", key)
    if m:
        found.add(m.group(1) + str(int(m.group(2))))
    return found

def esc(value):
    return html.escape(str(value or ""), quote=True)

def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def collect_reviewed(value, found):
    if isinstance(value, dict):
        for field in ("productCode", "manufacturerProductCode", "apiProductCode", "contentId", "imageContentId", "officialProductCode"):
            if value.get(field):
                found.update(code_keys(value.get(field)))
        for child in value.values():
            collect_reviewed(child, found)
    elif isinstance(value, list):
        for child in value:
            collect_reviewed(child, found)

def normalize_api_detail_page(page):
    """Use API-specific labels so API data is not mistaken for maker-page verification."""
    api_description = "作品名・出演者・品番・発売日など、FANZA/DMM商品情報APIから取得した商品情報を掲載しています。"
    page = re.sub(
        r'(<meta name="description" content=")[^"]*(">)',
        lambda m: m.group(1) + api_description + m.group(2),
        page,
        count=1,
    )
    page = re.sub(
        r'(<meta property="og:description" content=")[^"]*(">)',
        lambda m: m.group(1) + api_description + m.group(2),
        page,
        count=1,
    )
    page = page.replace(
        '<div class="eyebrow">VERIFIED WORK INFORMATION</div>',
        '<div class="eyebrow">FANZA API PRODUCT INFORMATION</div>',
    )
    page = page.replace(
        "メーカー公式の個別商品情報を確認 ↗",
        "FANZA/DMM商品情報APIのデータを確認 ↗",
    )
    return page



def normalize_legacy_site_copy(page):
    """Remove obsolete maker-verification claims across every static page."""
    replacements = {
        "VERIFIED WORK INFORMATION": "FANZA API PRODUCT INFORMATION",
        "メーカー公式の個別商品情報を確認 ↗": "FANZA/DMM商品情報APIのデータを確認 ↗",
        "メーカー公式の個別商品ページを優先し、作品名、出演者、品番、発売日、収録時間などを照合します。": "作品情報はFANZA/DMM商品情報APIから取得し、必須項目・品番・画像・販売リンクなどの整合性を自動確認します。",
        "公式の出演者一覧で名前を確認した段階の情報は、個別作品の確認済みデータとは区別します。": "出演者情報もFANZA/DMM商品情報APIから取得したデータを基準に掲載します。",
        "メーカー公式個別商品ページで照合した作品一覧。": "FANZA/DMM商品情報APIに基づく掲載作品一覧。",
        "公式プロフィール・出演者一覧への出典と、個別作品ページまで照合できた作品を表示します。": "FANZA/DMM商品情報APIの出演者情報と、掲載中の作品情報を表示します。",
        "メーカー公式プロフィールとの照合は未実施です。": "",
        "メーカー公式個別ページの追加照合は未実施です。": "",
        "メーカー公式確認済み": "API取得情報",
        "メーカー公式個別ページ確認済み": "API取得情報",
        "公式個別商品ページ確認済み": "API取得情報",
        "公式個別ページ確認済み": "API取得情報",
        "メーカー公式一覧・発売日照合": "API取得情報",
        "公式プロフィール確認済み・作品照合中": "出演作品情報を取得中",
        "作品の正式表記・販売状況は、必ずリンク先のメーカー公式情報でご確認ください。": "作品の最新表記・販売状況は、FANZAの商品ページでご確認ください。",
        "メーカー公式情報を照合して整理した詳細ページ。": "FANZA/DMM商品情報APIから取得した商品情報を掲載しています。",
        "出演者の公式出典と個別商品ページ確認済みの関連作品。": "FANZA/DMM商品情報APIから取得した出演者情報と掲載作品一覧。",
        "照合済み作品一覧。": "FANZA/DMM商品情報APIに基づく掲載作品一覧。",
        "照合済みの個別作品": "掲載作品",
        "現在、掲載基準を満たす個別商品ページ確認済み作品はありません。未確認作品を推測で表示していません。": "現在、掲載中の作品はありません。",
    }
    for old, new in replacements.items():
        page = page.replace(old, new)
    return page

def make_work_page(template, work_id, title):
    page = template.replace("work-mngs00079.html", work_id + ".html")
    page = page.replace("撮影会を舞台にした彩月七緒出演作品", esc(title))
    page = page.replace("画像・動画・公式紹介文の転載は行わず、正式な広告リンクも未掲載です。", "画像・動画・公式紹介文の転載は行いません。広告リンクはFANZA配信ページへ移動します。")
    return normalize_api_detail_page(page)

def make_performer_page(template, performer_id, name):
    page = template.replace("performer-satsuki-nao.html", "performer-" + performer_id + ".html")
    page = page.replace("彩月七緒", esc(name))
    page = page.replace("メーカー公式個別商品ページで照合した作品一覧。", "FANZA/DMM商品情報APIに基づく掲載作品一覧。")
    page = page.replace("公式プロフィール・出演者一覧への出典と、個別作品ページまで照合できた作品を表示します。", "FANZA/DMM商品情報APIの出演者情報と、掲載中の作品情報を表示します。")
    return normalize_legacy_site_copy(page)

def is_replaceable_orphan_page(page_path, work_id, title):
    """Allow regeneration only for an unlisted, empty generated shell matching this exact work."""
    if not page_path.is_file():
        return False
    page = page_path.read_text(encoding="utf-8")
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page)
    page_title = re.search(r"<title>(.*?)</title>", page, re.S)
    if not canonical or canonical.group(1) != BASE + work_id + ".html" or not page_title:
        return False
    visible_title = html.unescape(page_title.group(1)).split("｜作品詳細｜")[0].strip()
    if visible_title != str(title or "").strip():
        return False
    required_shell_markers = (
        'id="detailTitle">作品情報</h1>',
        'id="detailSpecs"',
        'id="detailPurchase"',
        'id="relatedGrid"',
        "権利確認前の画像は掲載していません",
    )
    return all(marker in page for marker in required_shell_markers)

def main():
    if not CANDIDATES.exists():
        raise SystemExit("candidate file missing")
    catalog = load_json(CATALOG)
    source = load_json(CANDIDATES)
    works = catalog.setdefault("works", [])
    performers = catalog.setdefault("performers", [])
    existing_keys = set()
    review_documents = []
    for review_file in (ROOT / "data/fanza_review_queue.json", ROOT / "data/fanza_official_verification.json"):
        if review_file.exists():
            review_documents.append(load_json(review_file))
    blocked = collect_blocked_codes(*review_documents)
    reviewed_keys = blocked["published"] | blocked["safety_hold"]
    for w in works:
        for field in ("productCode", "contentId", "imageContentId", "id"):
            existing_keys.update(code_keys(w.get(field)))
    # Accept only affiliate IDs already established by trusted catalog links.
    known_affiliate_ids = {
        affiliate_id
        for work in works
        for affiliate_id in parse_qs(urlparse(work.get("affiliateUrl", "")).query).get("af_id", [])
        if affiliate_id
    }
    if not known_affiliate_ids:
        raise SystemExit("No trusted affiliate IDs found in existing catalog; refusing publication.")

    performer_by_name = {p.get("name"): p for p in performers if p.get("name")}
    work_template = WORK_TEMPLATE.read_text(encoding="utf-8")
    performer_template = PERFORMER_TEMPLATE.read_text(encoding="utf-8")
    today = current_jst_date().isoformat()
    eligible = []
    holds = {}
    rejection_counts = {
        "missing_product_code": 0, "already_in_catalog_or_published": 0,
        "missing_actress_names": 0,
        "missing_genre_metadata": 0, "missing_required_fields": 0,
        "invalid_or_missing_https_urls": 0, "affiliate_id_mismatch": 0,
        "invalid_release_date": 0, "not_yet_released": 0,
    }
    candidates = source.get("candidates", [])
    for item in candidates:
        code = item.get("productCode") or item.get("contentId")
        keys = code_keys(code) | code_keys(item.get("contentId"))
        if not keys:
            rejection_counts["missing_product_code"] += 1
            continue
        if keys & existing_keys or keys & reviewed_keys:
            rejection_counts["already_in_catalog_or_published"] += 1
            continue
        actresses = item.get("actresses") or []
        genres = item.get("genres") or []
        genre_names = [str(g.get("name", "")) for g in genres]
        title = str(item.get("title", ""))
        # FANZA may list multiple performers for a single product. The catalog
        # schema and UI already support multiple performerIds, so retain all valid
        # API-listed performers instead of rejecting group/cast works.
        normalized_actresses = normalize_actresses(actresses)
        if normalized_actresses is None:
            rejection_counts["missing_actress_names"] += 1
            continue
        if not genre_names:
            rejection_counts["missing_genre_metadata"] += 1
        if not all((code, title, item.get("maker"), item.get("releaseDate"))):
            rejection_counts["missing_required_fields"] += 1
            continue
        item["actresses"] = normalized_actresses
        if not all(safe_https(item.get(k)) for k in ("imageUrl", "affiliateUrl", "productUrl")):
            rejection_counts["invalid_or_missing_https_urls"] += 1
            continue
        affiliate_query = parse_qs(urlparse(item["affiliateUrl"]).query)
        candidate_affiliate_ids = affiliate_query.get("af_id", [])
        if not candidate_affiliate_ids or not any(
            affiliate_id in known_affiliate_ids for affiliate_id in candidate_affiliate_ids
        ):
            rejection_counts["affiliate_id_mismatch"] += 1
            continue
        release = str(item.get("releaseDate", ""))[:10]
        try:
            parsed = date.fromisoformat(release)
        except ValueError:
            rejection_counts["invalid_release_date"] += 1
            continue
        if release > today:
            rejection_counts["not_yet_released"] += 1
            continue
        eligible.append((release, compact(code), item, keys))
    eligible.sort(key=lambda row: (row[0], row[1]), reverse=True)

    # Deduplicate within this candidate batch as well as against the existing catalog.
    # Keep the newest eligible record when API routes return the same product more than once.
    deduplicated_eligible = []
    seen_eligible_keys = set()
    for row in eligible:
        row_keys = row[3]
        if row_keys & seen_eligible_keys:
            continue
        seen_eligible_keys.update(row_keys)
        deduplicated_eligible.append(row)
    eligible = deduplicated_eligible

    # Publish every record that passes the data-quality and duplicate checks.
    # There is no fixed per-run item cap; API limits and workflow runtime remain the practical bounds.
    catalog["description"] = f"FANZA/DMM公式APIの商品情報を基準に自動掲載。掲載作品{len(works)}件、出演者{len(performers)}名。重複・必須情報・商品コード・画像・リンクの整合性を確認して更新。"

    added = []
    added_performers = []
    publication_skip_reasons = {"invalid_slug": 0, "existing_work_id_or_page": 0, "performer_id_conflict": 0}
    publication_skip_details = []
    reused_orphan_pages = []
    for release, normalized, item, keys in publication_batch(eligible):
        code = str(item.get("productCode") or item.get("contentId"))
        slug = compact(code)
        if not slug:
            publication_skip_reasons["invalid_slug"] += 1
            continue
        work_id = "work-" + slug
        catalog_work_exists = any(w.get("id") == work_id for w in works)
        page_path = ROOT / (work_id + ".html")
        page_exists = page_path.exists()
        replaceable_orphan = (
            page_exists
            and not catalog_work_exists
            and is_replaceable_orphan_page(page_path, work_id, str(item.get("title") or ""))
        )
        if catalog_work_exists or (page_exists and not replaceable_orphan):
            publication_skip_reasons["existing_work_id_or_page"] += 1
            publication_skip_details.append({
                "workId": work_id,
                "productCode": code,
                "title": str(item.get("title") or ""),
                "catalogWorkExists": catalog_work_exists,
                "pageExists": page_exists,
                "replaceableOrphanPage": replaceable_orphan,
            })
            continue
        if replaceable_orphan:
            reused_orphan_pages.append(work_id)
        # Resolve every API-listed performer before mutating the catalog. This
        # avoids leaving orphan performer records if one ID conflicts.
        pending_performers = []
        pending_by_name = {}
        performer_ids_for_work = []
        performer_ids_in_work = set()
        performer_by_id = {p.get("id"): p for p in performers if p.get("id")}
        has_performer_conflict = False
        for actress in item["actresses"]:
            name = str(actress["name"]).strip()
            api_id = str(actress["id"]).strip()
            performer = performer_by_name.get(name) or pending_by_name.get(name)
            if performer:
                performer_id = performer["id"]
            else:
                performer_id = performer_catalog_id(api_id, name, performer_by_id)
                existing_id_record = performer_by_id.get(performer_id)
                if not performer_id or (existing_id_record and existing_id_record.get("name") != name):
                    has_performer_conflict = True
                    break
                if existing_id_record:
                    performer = existing_id_record
                else:
                    performer = {
                        "id": performer_id,
                        "name": name,
                        "apiId": api_id,
                        "sourceUrl": item["productUrl"],
                        "sourceLabel": "FANZA商品情報API（出演者情報）",
                        "sourceType": "fanza_api_item",
                        "catalogStatus": "api_verified",
                        "note": "出演者名はFANZA/DMM商品情報APIの出演者データに基づきます。",
                        "checkedAt": current_jst_date().isoformat(),
                        "verificationSources": [item["productUrl"]],
                    }
                    pending_performers.append(performer)
                    performer_by_id[performer_id] = performer
                    pending_by_name[name] = performer
            if performer_id not in performer_ids_in_work:
                performer_ids_in_work.add(performer_id)
                performer_ids_for_work.append(performer_id)
        if has_performer_conflict or not performer_ids_for_work:
            publication_skip_reasons["performer_id_conflict"] += 1
            continue
        for performer in pending_performers:
            performers.append(performer)
            added_performers.append(performer)
            performer_by_name[performer["name"]] = performer
            (ROOT / ("performer-" + performer["id"] + ".html")).write_text(
                make_performer_page(performer_template, performer["id"], performer["name"]),
                encoding="utf-8",
            )

        duration = item.get("duration")
        try:
            duration_text = str(int(float(duration))) + "分" if duration not in (None, "") else ""
        except (TypeError, ValueError):
            duration_text = ""
        genres = [str(g.get("name", "")) for g in item.get("genres") or [] if g.get("name")]
        is_vr = any("VR" in g.upper() for g in genres) or bool(re.search(r"\bVR\b|【VR】", str(item.get("title", "")), re.I))
        work = {
            "id": work_id,
            "displayTitle": str(item["title"]),
            "titleKind": "official_title",
            "performerIds": performer_ids_for_work,
            "releaseDate": release,
            "duration": duration_text,
            "productCode": code,
            "contentId": item.get("contentId"),
            "maker": str(item["maker"]),
            "makerId": str(item.get("makerId") or ""),
            "label": str(item.get("label") or ""),
            "labelId": str(item.get("labelId") or ""),
            "series": item.get("series") or [],
            "authors": item.get("authors") or [],
            "directors": item.get("directors") or [],
            "sampleImages": [u for u in (item.get("sampleImages") or []) if safe_https(u)][:12],
            "sampleMovieUrl": item.get("sampleMovieUrl") if safe_https(item.get("sampleMovieUrl")) else "",
            "prices": item.get("prices") or {},
            "campaigns": item.get("campaigns") or [],
            "review": item.get("review") or {},
            "workType": "vr" if is_vr else "standard",
            "format": "VR動画配信" if is_vr else "動画配信",
            "sourceUrl": item["productUrl"],
            "sourceLabel": "FANZA/DMM Webサービス 商品情報API",
            "verificationStatus": "fanza_api_item",
            "verificationNote": "作品名・出演者・品番・発売日・販売ページはFANZA/DMM商品情報APIから取得しています。",
            "checkedAt": current_jst_date().isoformat(),
            "editorialSummary": f"{'・'.join(p['name'] for p in item['actresses'])}出演。{item['maker']}の{release}発売作品。作品名・出演者・品番・発売日・商品画像・配信リンクはFANZA/DMM商品情報APIから取得しています。",
            "imageUrl": item["imageUrl"],
            "imageSource": "DMM Webサービス 商品情報API",
            "imageContentId": item.get("contentId") or code,
            "imagePathId": image_path_identifier(item["imageUrl"]),
            "affiliateUrl": item["affiliateUrl"],
            "genres": genres,
            "dataSource": "DMM Webサービス 商品情報API",
        }
        works.append(work)
        existing_keys.update(keys)
        (ROOT / (work_id + ".html")).write_text(
            make_work_page(work_template, work_id, str(item["title"])), encoding="utf-8"
        )
        added.append(work)
    # Correct stale generic labels on existing API-origin detail pages only.
    # Require an exact canonical URL and matching title before touching a page.
    normalized_api_pages = 0
    for work in works:
        if work.get("verificationStatus") != "fanza_api_item":
            continue
        work_id = str(work.get("id") or "")
        if not work_id.startswith("work-"):
            continue
        page_path = ROOT / (work_id + ".html")
        if not page_path.is_file():
            continue
        page = page_path.read_text(encoding="utf-8")
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page)
        page_title = re.search(r"<title>(.*?)</title>", page, re.S)
        expected_title = str(work.get("displayTitle") or work.get("officialTitle") or "").strip()
        if (
            not canonical
            or canonical.group(1) != BASE + work_id + ".html"
            or not page_title
            or html.unescape(page_title.group(1)).split("｜作品詳細｜")[0].strip() != expected_title
            or 'id="detailTitle"' not in page
        ):
            continue
        normalized = normalize_api_detail_page(page)
        if normalized != page:
            page_path.write_text(normalized, encoding="utf-8")
            normalized_api_pages += 1

    print(f"Normalized API-origin detail-page labels: {normalized_api_pages}")

    # Apply copy cleanup to every static HTML page, including articles, profiles,
    # legal pages, legacy work pages, and newly generated pages.
    normalized_site_pages = 0
    for page_path in ROOT.glob("*.html"):
        page = page_path.read_text(encoding="utf-8")
        normalized = normalize_legacy_site_copy(page)
        if normalized != page:
            page_path.write_text(normalized, encoding="utf-8")
            normalized_site_pages += 1
    print(f"Normalized obsolete maker-verification copy across site pages: {normalized_site_pages}")

    # Persist aggregate publication metrics for the public automation dashboard.
    summary = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "candidateRecordsReceived": len(candidates),
        "eligibleAfterStrictChecks": len(eligible),
        "singlePerformerEligible": sum(1 for _, _, item, _ in eligible if len(item.get("actresses") or []) == 1),
        "multiPerformerEligible": sum(1 for _, _, item, _ in eligible if len(item.get("actresses") or []) > 1),
        "singlePerformerPublished": sum(1 for work in added if len(work.get("performerIds") or []) == 1),
        "multiPerformerPublished": sum(1 for work in added if len(work.get("performerIds") or []) > 1),
        "publicationPriority": "single_performer_first_then_newest_release",
        "rejectionCounts": rejection_counts,
        "publicationCapApplied": None,
        "fixedPublicationCap": False,
        "publishedThisRun": len(added),
        "newPerformersThisRun": len(added_performers),
        "publicationSkipReasons": publication_skip_reasons,
        "publicationSkipDetails": publication_skip_details,
        "reusedOrphanPages": reused_orphan_pages,
        "works": len(works),
        "performers": len(performers),
        "holdReasonCounts": holds,
    }
    (ROOT / "data/fanza_publish_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Strictly eligible: {len(eligible)}; published: {len(added)}; reused orphan placeholders: {len(reused_orphan_pages)}; publication skips: {json.dumps(publication_skip_reasons, ensure_ascii=False)}.")

    if not added:
        CATALOG.write_text(serialize_catalog(catalog), encoding="utf-8")
        print("No new eligible records to publish; refreshed catalog description.")
        return 0

    catalog["updatedAt"] = current_jst_date().isoformat()
    old_version = str(catalog.get("version", "6.3.27"))
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", old_version)
    if match:
        catalog["version"] = f"{match.group(1)}.{match.group(2)}.{int(match.group(3)) + 1}"
    catalog["description"] = f"FANZA/DMM公式APIの商品情報を基準に自動掲載。掲載作品{len(works)}件、出演者{len(performers)}名。重複・必須情報・商品コード・画像・リンクの整合性を確認して更新。"
    CATALOG.write_text(serialize_catalog(catalog), encoding="utf-8")

    index_path = ROOT / "index.html"
    index_html = index_path.read_text(encoding="utf-8")
    index_html = re.sub(r'(<strong id="statWorks">)\d+(</strong>)', rf'\g<1>{len(works)}\2', index_html)
    index_html = re.sub(r'(<strong id="statActors">)\d+(</strong>)', rf'\g<1>{len(performers)}\2', index_html)
    index_html = index_html.replace("公式情報を確認した作品", "掲載作品")
    index_html = index_html.replace("40作品を中心に、公式出演者一覧・発売日一覧で確認した2作品は確認範囲を分けて掲載。", "FANZA/DMM商品情報APIを基礎データとして、掲載基準に基づく自動精査を通過した作品を掲載。")
    index_html = re.sub(r"掲載作品\d+件のうち\d+件はメーカー公式.*?掲載しません。", f"掲載作品{len(works)}件。作品情報はFANZA/DMM商品情報APIを基礎に自動精査し、データ品質と技術的整合性を確認しています。画像はAPIから取得した商品画像を使用します。", index_html)
    index_html = re.sub(r"掲載作品\d+件", f"掲載作品{len(works)}件", index_html)
    index_path.write_text(index_html, encoding="utf-8")
    for page_path in ROOT.glob("*.html"):
        page_html = page_path.read_text(encoding="utf-8")
        page_html = re.sub(r'app\.js(?:\?v=[^"\']*)?', f"app.js?v={catalog.get('version', 'latest')}", page_html)
        page_path.write_text(page_html, encoding="utf-8")

    policy_path = ROOT / "editorial-policy.html"
    policy = policy_path.read_text(encoding="utf-8")
    policy = re.sub(r"現行カタログは\d+件です。[^<]*", f"現行カタログは{len(works)}件です。作品情報はFANZA/DMM商品情報APIから取得し、データ品質を自動チェックしています。", policy)
    policy = re.sub(r"現行カタログでは\d+件中\d+件がメーカー公式個別商品ページ確認、\d+件が公式一覧・発売日照合です。", f"現行カタログは{len(works)}件です。作品情報はFANZA/DMM商品情報APIから取得し、データ品質を自動チェックしています。", policy)
    policy = policy.replace("原則として、メーカー公式の個別商品ページ上で作品名、出演者、品番、発売日を照合できる記録を公開します。", "FANZA/DMM商品情報APIを基本データとして利用し、作品名・出演者・品番・発売日・画像・販売URLの完全性、重複、発売状況、掲載基準を自動確認します。人手によるメーカー公式ページとの照合作業は掲載条件としていません。")
    policy = policy.replace("公式個別商品ページの本文まで確認できた記録と、公式出演者一覧に掲載された個別商品リンクおよび公式発売日一覧を照合した記録は、作品ページ上で確認区分を分けています。", "作品ページには、FANZA/DMM商品情報APIから取得した商品情報を表示します。")
    policy_path.write_text(policy, encoding="utf-8")

    sitemap_path = ROOT / "sitemap.html"
    sitemap = sitemap_path.read_text(encoding="utf-8")
    sitemap = re.sub(r"掲載作品\d+件", f"掲載作品{len(works)}件", sitemap)
    sitemap = re.sub(r"出演者情報\d+名", f"出演者情報{len(performers)}名", sitemap)
    sitemap = re.sub(r"個別作品ページ（\d+件）", f"個別作品ページ（{len(works)}件）", sitemap)
    sitemap = re.sub(r"出演者プロフィール（\d+名）", f"出演者プロフィール（{len(performers)}名）", sitemap)
    extra = ['<section class="notice"><strong>新規追加ページ</strong><div class="sitemap-grid">']
    for w in added:
        extra.append(f'<a class="sitemap-item" href="{esc(w["id"])}.html"><strong>{esc(w["displayTitle"])}</strong><span>{esc(w["productCode"])} ・ {esc(w["releaseDate"])} ・ FANZA API情報</span></a>')
    new_performers = added_performers
    for p in new_performers:
        extra.append(f'<a class="sitemap-item" href="performer-{esc(p["id"])}.html"><strong>{esc(p["name"])}</strong><span>出演者情報 ・ FANZA API情報</span></a>')
    extra.append("</div></section>")
    sitemap = sitemap.replace("</main>", "\n" + "".join(extra) + "\n</main>")
    sitemap_path.write_text(sitemap, encoding="utf-8")

    xml_path = ROOT / "sitemap.xml"
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns = "http://www.sitemaps.org/schemas/sitemap/0.9"
    for w in added:
        node = ET.SubElement(root, f"{{{ns}}}url")
        ET.SubElement(node, f"{{{ns}}}loc").text = BASE + w["id"] + ".html"
        ET.SubElement(node, f"{{{ns}}}lastmod").text = current_jst_date().isoformat()
    for p in new_performers:
        node = ET.SubElement(root, f"{{{ns}}}url")
        ET.SubElement(node, f"{{{ns}}}loc").text = BASE + "performer-" + p["id"] + ".html"
        ET.SubElement(node, f"{{{ns}}}lastmod").text = current_jst_date().isoformat()
    ET.register_namespace("", ns)
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)

    print(f"Published {len(added)} API records; catalog now has {len(works)} works and {len(performers)} performers.")
    print("Hold counts (not published): " + json.dumps(holds, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
