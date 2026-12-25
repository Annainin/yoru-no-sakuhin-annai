#!/usr/bin/env python3
"""Build a maker-prioritized official verification queue from the live catalog."""
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

CATALOG = Path("catalog.json")
VERIFICATION = Path("data/fanza_official_verification.json")
OUTPUT = Path("data/fanza_manufacturer_verification_queue.json")

CODE_FIELDS = (
    "productCode", "contentId", "imageContentId", "manufacturerProductCode",
    "apiProductCode", "officialProductCode",
)


def code_keys(value):
    compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    if not compact:
        return set()
    keys = {compact}
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def record_keys(record):
    found = set()
    for field in CODE_FIELDS:
        found.update(code_keys(record.get(field)))
    return found


def maker_name(work):
    return str(work.get("maker") or work.get("label") or "メーカー不明").strip() or "メーカー不明"


def build_report(catalog, verification):
    verified_records = verification.get("records", [])
    verified_by_code = {}
    for record in verified_records:
        for key in record_keys(record):
            verified_by_code.setdefault(key, []).append(record)

    performer_names = {str(row.get("id")): row.get("name") for row in catalog.get("performers", []) if row.get("id") and row.get("name")}
    catalog_codes = set()
    for work in catalog.get("works", []):
        catalog_codes.update(record_keys(work))

    makers = {}
    api_total = 0
    official_total = 0
    matched_api_total = 0
    status_totals = Counter()

    for work in catalog.get("works", []):
        if work.get("verificationStatus") != "fanza_api_item":
            official_total += 1
            continue
        api_total += 1
        maker = maker_name(work)
        bucket = makers.setdefault(maker, {
            "maker": maker, "apiWorks": 0, "matchedToOfficialCheck": 0,
            "unmatchedApiWorks": 0, "candidates": [],
        })
        bucket["apiWorks"] += 1
        keys = record_keys(work)
        matches = []
        seen_matches = set()
        for key in keys:
            for record in verified_by_code.get(key, []):
                marker = tuple(sorted(record_keys(record)))
                if marker not in seen_matches:
                    seen_matches.add(marker)
                    matches.append(record)
        if matches:
            matched_api_total += 1
            bucket["matchedToOfficialCheck"] += 1
            best = sorted(matches, key=lambda row: (
                bool(row.get("officialUrl")),
                bool(row.get("verifiedFields")),
                str(row.get("checkedAt", "")),
            ), reverse=True)[0]
            status = str(best.get("verificationStatus") or "official_check_recorded")
            status_totals[status] += 1
            candidate_status = "official_check_recorded"
            official_url = best.get("officialUrl")
            checked_at = best.get("checkedAt")
            remaining = best.get("remainingChecks", [])
        else:
            bucket["unmatchedApiWorks"] += 1
            candidate_status = "not_yet_matched"
            official_url = None
            checked_at = None
            remaining = ["メーカー公式個別商品ページで品番・正式タイトル・出演者・発売日を照合"]
        bucket["candidates"].append({
            "productCode": work.get("productCode"),
            "contentId": work.get("contentId"),
            "title": work.get("displayTitle") or work.get("title") or work.get("officialTitle"),
            "performer": work.get("performer") or work.get("actress") or [performer_names.get(str(pid), str(pid)) for pid in work.get("performerIds", [])],
            "releaseDate": str(work.get("releaseDate") or "")[:10],
            "verificationQueueStatus": candidate_status,
            "officialUrl": official_url,
            "checkedAt": checked_at,
            "remainingChecks": remaining,
            "catalogPage": work.get("pageUrl") or work.get("url"),
        })

    rows = []
    for bucket in makers.values():
        bucket["candidates"].sort(
            key=lambda row: (row["verificationQueueStatus"] != "not_yet_matched",
                             row["releaseDate"], str(row.get("productCode") or "")),
            reverse=False,
        )
        bucket["candidates"].sort(
            key=lambda row: (row["verificationQueueStatus"] == "not_yet_matched",
                             row["releaseDate"], str(row.get("productCode") or "")),
            reverse=True,
        )
        bucket["priorityScore"] = bucket["unmatchedApiWorks"] * 10 + min(bucket["apiWorks"], 9)
        rows.append(bucket)
    rows.sort(key=lambda row: (
        row["unmatchedApiWorks"], row["apiWorks"], row["maker"]
    ), reverse=True)

    catalog_matched_records = [record for record in verified_records if record_keys(record) & catalog_codes]
    log_only_records = []
    for record in verified_records:
        if not (record_keys(record) & catalog_codes):
            log_only_records.append({
                "productCode": record.get("productCode"),
                "manufacturerProductCode": record.get("manufacturerProductCode"),
                "maker": record.get("maker"),
                "officialTitle": record.get("officialTitle"),
                "performer": record.get("performer"),
                "verificationStatus": record.get("verificationStatus"),
                "checkedAt": record.get("checkedAt"),
                "officialUrl": record.get("officialUrl"),
                "publishable": bool(record.get("publishable", False)),
                "publicationStatus": record.get("publicationStatus"),
                "remainingChecks": record.get("remainingChecks", []),
            })

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": "catalog.json + data/fanza_official_verification.json",
        "summary": {
            "catalogWorks": len(catalog.get("works", [])),
            "apiOriginWorks": api_total,
            "nonApiOrOfficialOriginWorks": official_total,
            "officialMakerVerifiedCatalogWorks": sum(1 for work in catalog.get("works", []) if work.get("verificationStatus") == "official_maker_product_page"),
            "apiWorksMatchedToOfficialVerificationLog": matched_api_total,
            "apiWorksNotMatchedToOfficialVerificationLog": api_total - matched_api_total,
            "makerCountWithApiWorks": len(rows),
            "verificationLogRecords": len(verified_records),
            "verificationLogRecordsMatchedToCatalog": len(catalog_matched_records),
            "verificationLogRecordsNotInCatalog": len(log_only_records),
            "matchedVerificationStatuses": dict(status_totals),
        },
        "matchingRules": [
            "productCode/contentId/imageContentId/manufacturerProductCode/apiProductCode/officialProductCodeを照合",
            "英字の大文字小文字・ハイフン・数字のゼロ埋め差を正規化",
            "公式確認ログとの品番一致は確認記録の存在を示すだけで、公開可を意味しない",
            "公式URLが未記録の場合はURLを推測せず、未確認として残す",
        ],
        "makers": rows,
        "verificationLogRecordsNotInCatalog": log_only_records,
    }


def main():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    verification = json.loads(VERIFICATION.read_text(encoding="utf-8")) if VERIFICATION.exists() else {"records": []}
    report = build_report(catalog, verification)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(
        "Manufacturer verification queue: "
        f"{summary['makerCountWithApiWorks']} makers, "
        f"{summary['apiWorksNotMatchedToOfficialVerificationLog']} unmatched API works. "
        "This report does not modify the live catalog."
    )


if __name__ == "__main__":
    main()
