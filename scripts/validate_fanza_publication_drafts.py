#!/usr/bin/env python3
"""Validate FANZA publication draft metadata and cross-linked product resources."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DRAFTS = Path("data/fanza_publication_drafts.json")


def normalized_code(value):
    compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    return match.group(1) + str(int(match.group(2))) if match else compact


def validate_drafts(payload):
    errors = []
    drafts = payload.get("drafts")
    if not isinstance(drafts, list):
        return ["drafts must be a list"]
    if payload.get("automaticPublication") is not False:
        errors.append("automaticPublication must remain false")
    if payload.get("draftCount") != len(drafts):
        errors.append("draftCount does not match the number of drafts")

    for index, draft in enumerate(drafts, start=1):
        prefix = f"draft[{index}]"
        required = (
            "productCode", "apiProductCode", "officialTitle", "performer",
            "releaseDate", "officialSourceUrl", "imageUrl", "affiliateUrl",
        )
        for field in required:
            if not draft.get(field):
                errors.append(f"{prefix}: missing {field}")

        maker_code = normalized_code(draft.get("productCode"))
        api_code = normalized_code(draft.get("apiProductCode"))
        if not maker_code or maker_code != api_code:
            errors.append(f"{prefix}: manufacturer product code and API product code differ")

        official = urlparse(str(draft.get("officialSourceUrl", "")))
        if official.scheme != "https" or not official.hostname:
            errors.append(f"{prefix}: official source must be a valid HTTPS URL")

        image = urlparse(str(draft.get("imageUrl", "")))
        image_parts = [part.lower() for part in image.path.strip("/").split("/")]
        if (
            image.scheme != "https"
            or image.hostname != "pics.dmm.co.jp"
            or len(image_parts) != 4
            or image_parts[0:2] != ["digital", "video"]
            or normalized_code(image_parts[2]) != api_code
            or normalized_code(image_parts[3].removesuffix("pl.jpg")) != api_code
            or not image_parts[3].endswith("pl.jpg")
        ):
            errors.append(f"{prefix}: jacket image path does not match the API product code")

        affiliate = urlparse(str(draft.get("affiliateUrl", "")))
        affiliate_query = parse_qs(affiliate.query)
        target_url = affiliate_query.get("lurl", [""])[0]
        target = urlparse(target_url)
        target_id = parse_qs(target.query).get("id", [""])[0]
        if (
            affiliate.scheme != "https"
            or affiliate.hostname != "al.fanza.co.jp"
            or not affiliate_query.get("af_id")
            or target.scheme != "https"
            or target.hostname != "video.dmm.co.jp"
            or target.path.rstrip("/") != "/av/content"
            or normalized_code(target_id) != api_code
        ):
            errors.append(f"{prefix}: affiliate destination does not match the API product code")

    return errors


def main():
    payload = json.loads(DRAFTS.read_text(encoding="utf-8"))
    errors = validate_drafts(payload)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        raise SystemExit(1)
    print(f"Validated {len(payload['drafts'])} publication draft(s): product codes, jacket paths, affiliate destinations, and review-only gate are consistent.")


if __name__ == "__main__":
    main()
