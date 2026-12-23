#!/usr/bin/env python3
"""Prepare non-publishing draft records from officially verified, editorially cleared candidates."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone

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


def is_eligible(verified):
    status = str(verified.get("verificationStatus", "")).lower()
    return (
        ("official" in status and ("maker" in status or "product" in status))
        and verified.get("publishable") is True
        and not verified.get("remainingChecks")
        and not verified.get("publicationHoldReason")
        and verified.get("publicationStatus") != "published_in_catalog"
    )


def build_drafts(queue_data, verification_data, catalog_data):
    catalog_keys = set()
    for work in catalog_data.get("works", []):
        catalog_keys |= code_keys(work.get("productCode"))
        catalog_keys |= code_keys(work.get("apiProductCode"))
        catalog_keys |= code_keys(work.get("id"))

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
    for verified in verification_data.get("records", []):
        if not is_eligible(verified):
            continue
        verified_keys = code_keys(verified.get("productCode"))
        verified_keys |= code_keys(verified.get("apiProductCode"))
        verified_keys |= code_keys(verified.get("manufacturerProductCode"))
        if not verified_keys or verified_keys & catalog_keys:
            continue

        match = None
        for candidate in queue_records:
            candidate_keys = code_keys(candidate.get("productCode"))
            candidate_keys |= code_keys(candidate.get("apiProductCode"))
            candidate_keys |= code_keys(candidate.get("manufacturerProductCode"))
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
            "format": match.get("formatCandidate", "配信"),
            "officialSourceUrl": official_url,
            "performerSourceUrl": verified.get("performerUrl"),
            "imageUrl": image_url,
            "affiliateUrl": affiliate_url,
            "verifiedFields": verified.get("verifiedFields", []),
            "checkedAt": verified.get("checkedAt"),
            "publicationGate": "人による最終編集確認と掲載承認が必要。自動公開は禁止。",
        })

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
