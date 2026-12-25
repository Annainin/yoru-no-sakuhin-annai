#!/usr/bin/env python3
"""Prepare non-publishing draft records from officially verified, editorially cleared candidates."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse

QUEUE = Path("data/fanza_review_queue.json")
VERIFICATION = Path("data/fanza_official_verification.json")
CATALOG = Path("catalog.json")
OUTPUT = Path("data/fanza_publication_drafts.json")


def code_keys(value):
    """Return comparable code forms, including maker codes with zero-padded suffixes."""
    raw = str(value or "").strip().lower()
    compact = re.sub(r"[^a-z0-9]", "", raw)
    keys = {compact} if compact else set()
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def record_code_keys(record):
    """Collect every supported product-code alias from one catalog or review record."""
    keys = set()
    for field in (
        "productCode", "apiProductCode", "manufacturerProductCode",
        "officialProductCode", "contentId", "imageContentId", "id",
    ):
        keys.update(code_keys(record.get(field)))
    return keys


def is_secure_https_url(value):
    """Require a well-formed HTTPS URL for any external resource in a draft."""
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value.strip())
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
    )


def is_secure_official_url(value):
    """Require HTTPS for the manufacturer's official source page."""
    return is_secure_https_url(value)


def is_eligible(verified):
    # Accept only explicit manufacturer-official product-page verification states.
    # A loose substring check could accidentally admit unrelated statuses containing
    # the word "product" without proving that a primary source was checked.
    status = str(verified.get("verificationStatus", "")).lower()
    official_statuses = {
        "official_maker_product_page",
        "manufacturer_official_product_page_verified",
        # Explicitly cleared records also prove that the official maker page,
        # API CID, and editorial review were checked together.
        "official_maker_product_page_api_cid_verified_editorial_cleared",
    }
    return (
        status in official_statuses
        and is_secure_official_url(verified.get("officialUrl"))
        and verified.get("publishable") is True
        and not verified.get("remainingChecks")
        and not verified.get("publicationHoldReason")
        and verified.get("publicationStatus") != "published_in_catalog"
    )


def resolve_format_label(queue_record, verification_record):
    """Use an explicit queue label, or a narrowly evidenced official format note."""
    explicit = queue_record.get("formatCandidate")
    if explicit:
        return explicit

    note = str(verification_record.get("formatNote", ""))
    has_download_streaming = re.search(r"ダウンロード\s*[＋+]\s*ストリーミング", note)
    has_publication_context = any(
        phrase in note
        for phrase in ("公開形式", "公開対象形式", "FANZA動画購入導線", "購入導線")
    )
    if has_download_streaming and has_publication_context:
        return "ダウンロード＋ストリーミング"

    # Keep the conservative legacy label when official notes do not specify
    # the exact format attached to the candidate affiliate URL.
    return "配信"


def build_drafts(queue_data, verification_data, catalog_data):
    catalog_keys = set()
    for work in catalog_data.get("works", []):
        catalog_keys |= record_code_keys(work)

    # The current review queue groups candidates under firstBatch/secondBatch
    # by work type. Also accept a flat records array for future schema versions.
    queue_records = list(queue_data.get("records", []))
    for batch_name in ("firstBatch", "secondBatch"):
        batch = queue_data.get(batch_name, {})
        if isinstance(batch, dict):
            for group in batch.values():
                if isinstance(group, list):
                    queue_records.extend(group)
    drafts = []
    drafted_keys = set()
    for verified in verification_data.get("records", []):
        if not is_eligible(verified):
            continue
        verified_keys = record_code_keys(verified)
        # Different verification rows can refer to the same work under different
        # API/manufacturer/image-code aliases. Emit at most one draft per work.
        if not verified_keys or verified_keys & catalog_keys or verified_keys & drafted_keys:
            continue

        match = None
        for candidate in queue_records:
            candidate_keys = record_code_keys(candidate)
            if verified_keys & candidate_keys:
                match = candidate
                break
        if not match:
            continue

        title = verified.get("officialTitle")
        performer = verified.get("performer")
        official_url = verified.get("officialUrl")
        affiliate_url = match.get("affiliateUrl")
        image_url = match.get("imageUrl")
        release_date = verified.get("releaseDate")
        required = (title, performer, official_url, affiliate_url, image_url, release_date)
        if not all(required):
            continue
        # Never place insecure or malformed external links into a draft.
        performer_url = verified.get("performerUrl")
        if (
            not is_secure_https_url(affiliate_url)
            or not is_secure_https_url(image_url)
            or (performer_url and not is_secure_https_url(performer_url))
        ):
            continue

        drafts.append({
            "draftStatus": "awaiting_human_review",
            "productCode": verified.get("manufacturerProductCode") or verified.get("productCode"),
            "apiProductCode": match.get("apiProductCode") or match.get("productCode"),
            "officialTitle": title,
            "performer": performer,
            "maker": verified.get("maker") or match.get("maker"),
            "releaseDate": release_date,
            "duration": verified.get("duration"),
            "label": verified.get("label") or match.get("label"),
            "workType": verified.get("workType") or match.get("workType", "standard"),
            "format": resolve_format_label(match, verified),
            "officialSourceUrl": official_url,
            "performerSourceUrl": performer_url,
            "imageUrl": image_url,
            "affiliateUrl": affiliate_url,
            "verifiedFields": verified.get("verifiedFields", []),
            "checkedAt": verified.get("checkedAt"),
            "publicationGate": "人による最終編集確認と掲載承認が必要。自動公開は禁止。",
        })
        drafted_keys.update(verified_keys)

    drafts.sort(key=lambda item: (str(item.get("releaseDate", "")), str(item.get("productCode", ""))), reverse=True)
    return drafts


def main():
    queue = json.loads(QUEUE.read_text(encoding="utf-8"))
    verification = json.loads(VERIFICATION.read_text(encoding="utf-8"))
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    drafts = build_drafts(queue, verification, catalog)
    result = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "description": "公式情報照合と編集審査が完了した未掲載候補の下書き。人の最終承認前に公開してはならない。",
        "draftCount": len(drafts),
        "automaticPublication": False,
        "drafts": drafts,
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(drafts)} publication draft(s). No catalog or public pages changed.")


if __name__ == "__main__":
    main()
