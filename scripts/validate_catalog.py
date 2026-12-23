#!/usr/bin/env python3
"""Read-only integrity checks for the public catalog. Never edits site data."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERRORS = []
WARNINGS = []

def error(message):
    ERRORS.append(message)

def main():
    catalog_path = ROOT / "catalog.json"
    if not catalog_path.exists():
        error("catalog.json is missing")
        return finish()

    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except Exception as exc:
        error(f"catalog.json is invalid JSON: {exc}")
        return finish()

    works = catalog.get("works")
    performers = catalog.get("performers")
    if not isinstance(works, list):
        error("catalog.works must be an array")
        works = []
    if not isinstance(performers, list):
        error("catalog.performers must be an array")
        performers = []

    performer_ids = [str(p.get("id", "")).strip() for p in performers]
    work_ids = [str(w.get("id", "")).strip() for w in works]
    product_codes = [str(w.get("productCode", "")).replace("-", "").strip().lower() for w in works]

    for label, values in (("performer id", performer_ids), ("work id", work_ids), ("product code", product_codes)):
        if any(not value for value in values):
            error(f"empty {label} found")
        duplicates = sorted({value for value in values if values.count(value) > 1 and value})
        if duplicates:
            error(f"duplicate {label}: {', '.join(duplicates)}")

    performer_set = set(performer_ids)
    for p in performers:
        pid = str(p.get("id", "")).strip()
        name = str(p.get("name", "")).strip()
        if not pid or not name:
            error(f"performer missing id/name: {p}")
            continue
        page = ROOT / f"performer-{pid}.html"
        if not page.is_file():
            error(f"missing performer page: {page.name}")

    for w in works:
        wid = str(w.get("id", "")).strip()
        code = str(w.get("productCode", "")).strip()
        if not wid.startswith("work-"):
            error(f"work id must start with work-: {wid or '(empty)'}")
        if not code:
            error(f"{wid or '(unknown)'}: productCode missing")
        if not str(w.get("displayTitle", "")).strip():
            error(f"{wid or code}: displayTitle missing")
        if not str(w.get("releaseDate", "")).strip():
            error(f"{wid or code}: releaseDate missing")
        if not str(w.get("sourceUrl", "")).startswith("https://"):
            error(f"{wid or code}: sourceUrl must be https")
        if not str(w.get("verificationStatus", "")).startswith("official_"):
            error(f"{wid or code}: not marked as official-source verified")
        refs = w.get("performerIds")
        if not isinstance(refs, list) or not refs:
            error(f"{wid or code}: performerIds missing")
        else:
            for ref in refs:
                if ref not in performer_set:
                    error(f"{wid or code}: unknown performer id {ref}")
        page_name = wid + ".html"
        if not (ROOT / page_name).is_file():
            error(f"missing work page: {page_name}")

    # Verify the HTML sitemap points to all catalog detail pages exactly once.
    sitemap_path = ROOT / "sitemap.html"
    if not sitemap_path.is_file():
        error("sitemap.html is missing")
    else:
        sitemap = sitemap_path.read_text(encoding="utf-8")
        for w in works:
            page = str(w.get("id", "")).strip() + ".html"
            if sitemap.count(page) != 1:
                error(f"sitemap.html should contain {page} exactly once (found {sitemap.count(page)})")
        for p in performers:
            page = "performer-" + str(p.get("id", "")).strip() + ".html"
            if sitemap.count(page) != 1:
                error(f"sitemap.html should contain {page} exactly once (found {sitemap.count(page)})")

    # XML sitemap must be parseable and contain no duplicate locations.
    xml_path = ROOT / "sitemap.xml"
    if not xml_path.is_file():
        error("sitemap.xml is missing")
    else:
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(xml_path).getroot()
            locs = [node.text for node in root.iter() if node.tag.endswith("loc")]
            if len(locs) != len(set(locs)):
                error("sitemap.xml contains duplicate URLs")
            for w in works:
                expected = "https://annainin.github.io/yoru-no-sakuhin-annai/" + str(w.get("id", "")).strip() + ".html"
                if expected not in locs:
                    error(f"sitemap.xml missing {expected}")
        except Exception as exc:
            error(f"sitemap.xml is invalid: {exc}")

    print(f"Catalog version: {catalog.get('version', '(missing)')}")
    print(f"Works: {len(works)} | Performers: {len(performers)}")
    print(f"Errors: {len(ERRORS)} | Warnings: {len(WARNINGS)}")
    for item in ERRORS:
        print(f"ERROR: {item}")
    for item in WARNINGS:
        print(f"WARNING: {item}")
    return 1 if ERRORS else 0

def finish():
    for item in ERRORS:
        print(f"ERROR: {item}")
    return 1

if __name__ == "__main__":
    sys.exit(main())
