#!/usr/bin/env python3
"""Read-only integrity checks for the public catalog. Never edits site data."""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
ERRORS = []
WARNINGS = []


def is_safe_https_url(value):
    """Accept only absolute HTTPS URLs with a hostname and no embedded credentials."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urlparse(value.strip())
        hostname = parsed.hostname
        # Accessing .port also detects malformed or out-of-range port values.
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(hostname)
        and not any(char.isspace() for char in hostname)
        and not parsed.username
        and not parsed.password
        and (port is None or 1 <= port <= 65535)
    )

def normalized_product_code_keys(value):
    """Return exact and zero-padding-insensitive keys for a product code."""
    compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    if not compact:
        return set()
    keys = {compact}
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys

def image_url_matches_product(image_url, product_code, content_id=None, image_content_id=None, image_path_id=None):
    """Check that an image path identifies the work by its API image ID or product IDs."""
    if not is_safe_https_url(image_url):
        return False
    expected = (
        normalized_product_code_keys(product_code)
        | normalized_product_code_keys(content_id)
        | normalized_product_code_keys(image_content_id)
        | normalized_product_code_keys(image_path_id)
    )
    if not expected:
        return False
    path_segments = urlparse(image_url).path.split("/")
    for segment in path_segments:
        token = segment.rsplit(".", 1)[0].lower()
        for suffix in ("pl", "bod"):
            if token.endswith(suffix):
                token = token[:-len(suffix)]
                break
        for key in normalized_product_code_keys(token):
            if key in expected or any(key.endswith(candidate) for candidate in expected):
                return True
    return False



class _CanonicalLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "link":
            return
        attributes = {key.lower(): value for key, value in attrs}
        if str(attributes.get("rel", "")).lower() == "canonical":
            self.hrefs.append(attributes.get("href", ""))


def has_expected_canonical(html, expected_url):
    """Return whether an HTML page declares the exact expected canonical URL."""
    parser = _CanonicalLinkParser()
    try:
        parser.feed(str(html or ""))
        parser.close()
    except Exception:
        return False
    return expected_url in parser.hrefs


def api_content_id_matches(source_url, affiliate_url, content_id):
    """Require API-origin source and affiliate destinations to identify the same item."""
    expected = str(content_id or "").strip().lower()
    if not expected or not is_safe_https_url(source_url) or not is_safe_https_url(affiliate_url):
        return False
    source_ids = parse_qs(urlparse(source_url).query).get("id", [])
    landing_urls = parse_qs(urlparse(affiliate_url).query).get("lurl", [])
    if not any(str(value).strip().lower() == expected for value in source_ids):
        return False
    for landing_url in landing_urls:
        if not is_safe_https_url(landing_url):
            continue
        landing_ids = parse_qs(urlparse(landing_url).query).get("id", [])
        if any(str(value).strip().lower() == expected for value in landing_ids):
            return True
    return False

def page_structure_errors(html, required_ids):
    """Validate dynamic page hooks while allowing older fully static detail pages."""
    source = str(html or "")
    present_ids = set(re.findall('id="([^"]+)"', source))
    dynamic_markers = set(required_ids) & present_ids
    if not dynamic_markers:
        return []
    errors = [f"missing required element id: {element_id}"
              for element_id in required_ids if element_id not in present_ids]
    if "app.js" not in source:
        errors.append("shared app.js script is missing")
    return errors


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
    normalized_codes = {}
    for code in product_codes:
        for key in normalized_product_code_keys(code):
            normalized_codes.setdefault(key, set()).add(code)
    normalized_duplicates = sorted(
        ", ".join(sorted(values))
        for values in normalized_codes.values()
        if len(values) > 1
    )
    if normalized_duplicates:
        error("product codes collide after zero-padding normalization: " + "; ".join(normalized_duplicates))
    # Trusted affiliate IDs are sourced only from manually/officially verified records.
    trusted_affiliate_ids = {
        affiliate_id
        for work in works
        if str(work.get("verificationStatus", "")) != "fanza_api_item"
        for affiliate_id in parse_qs(urlparse(work.get("affiliateUrl", "")).query).get("af_id", [])
        if affiliate_id
    }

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
        source_url = p.get("sourceUrl")
        if not is_safe_https_url(source_url):
            error(f"performer {pid}: sourceUrl must be a valid HTTPS URL without credentials")
        page = ROOT / f"performer-{pid}.html"
        if not page.is_file():
            error(f"missing performer page: {page.name}")
        else:
            expected_url = "https://annainin.github.io/yoru-no-sakuhin-annai/" + page.name
            page_html = page.read_text(encoding="utf-8")
            if not has_expected_canonical(page_html, expected_url):
                error(f"{page.name}: canonical URL does not match its page path")
            for issue in page_structure_errors(
                page_html, ("actorName", "actorSource", "actorStatus", "actorWorkCount", "actorWorks")
            ):
                error(f"{page.name}: {issue}")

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
        if not is_safe_https_url(w.get("sourceUrl")):
            error(f"{wid or code}: sourceUrl must be a valid HTTPS URL without credentials")
        if not is_safe_https_url(w.get("imageUrl")):
            error(f"{wid or code}: imageUrl must be a valid HTTPS URL without credentials")
        elif not image_url_matches_product(
            w.get("imageUrl"), code, w.get("contentId"), w.get("imageContentId"), w.get("imagePathId")
        ):
            error(f"{wid or code}: imageUrl path does not match productCode/contentId/imageContentId/imagePathId")
        affiliate_url = w.get("affiliateUrl")
        if affiliate_url and not is_safe_https_url(affiliate_url):
            error(f"{wid or code}: affiliateUrl must be a valid HTTPS URL without credentials when present")
        status = str(w.get("verificationStatus", ""))
        if not (status.startswith("official_") or status == "fanza_api_item"):
            error(f"{wid or code}: verificationStatus must be official_* or fanza_api_item")
        if status == "fanza_api_item":
            if w.get("sourceLabel") != "FANZA/DMM Webサービス 商品情報API":
                error(f"{wid or code}: API-origin record must disclose its source")
            if w.get("dataSource") != "DMM Webサービス 商品情報API":
                error(f"{wid or code}: API-origin record must disclose its data source")
            if not str(w.get("verificationNote", "")).strip():
                error(f"{wid or code}: API-origin record must disclose its verification limits")
            if not api_content_id_matches(w.get("sourceUrl"), affiliate_url, w.get("contentId")):
                error(f"{wid or code}: API-origin source and affiliate destination must match contentId")
            if not is_safe_https_url(affiliate_url):
                error(f"{wid or code}: API-origin record requires a valid HTTPS affiliateUrl")
            else:
                affiliate_ids = parse_qs(urlparse(affiliate_url).query).get("af_id", [])
                if not affiliate_ids or not any(aid in trusted_affiliate_ids for aid in affiliate_ids):
                    error(f"{wid or code}: API-origin affiliate ID does not match trusted catalog IDs")
        refs = w.get("performerIds")
        if not isinstance(refs, list) or not refs:
            error(f"{wid or code}: performerIds missing")
        else:
            for ref in refs:
                if ref not in performer_set:
                    error(f"{wid or code}: unknown performer id {ref}")
        page_name = wid + ".html"
        page_path = ROOT / page_name
        if not page_path.is_file():
            error(f"missing work page: {page_name}")
        else:
            expected_url = "https://annainin.github.io/yoru-no-sakuhin-annai/" + page_name
            page_html = page_path.read_text(encoding="utf-8")
            if not has_expected_canonical(page_html, expected_url):
                error(f"{page_name}: canonical URL does not match its page path")
            for issue in page_structure_errors(
                page_html, ("detailTitle", "detailPerformers", "detailSpecs", "detailSource", "relatedGrid")
            ):
                error(f"{page_name}: {issue}")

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
            base_url = "https://annainin.github.io/yoru-no-sakuhin-annai/"
            for w in works:
                expected = base_url + str(w.get("id", "")).strip() + ".html"
                if expected not in locs:
                    error(f"sitemap.xml missing {expected}")
            for p in performers:
                expected = base_url + "performer-" + str(p.get("id", "")).strip() + ".html"
                if expected not in locs:
                    error(f"sitemap.xml missing {expected}")
        except Exception as exc:
            error(f"sitemap.xml is invalid: {exc}")

    # Catalog description stays aligned with live totals. The homepage is a
    # navigation-only hub, so catalog counters intentionally do not appear there.
    description = str(catalog.get("description", ""))
    expected_work_label = f"掲載作品{len(works)}件"
    expected_performer_label = f"出演者{len(performers)}名"
    if expected_work_label not in description:
        error(f"catalog.description does not disclose {expected_work_label}")
    if expected_performer_label not in description:
        error(f"catalog.description does not disclose {expected_performer_label}")

    # The homepage keeps the live published-work counter while remaining a navigation hub.
    index_path = ROOT / "index.html"
    if index_path.is_file():
        index_html = index_path.read_text(encoding="utf-8")
        match = re.search(r'<strong id="statWorks">\s*(\d+)\s*</strong>', index_html)
        if not match:
            error("index.html missing numeric counter statWorks")
        elif int(match.group(1)) != len(works):
            error(f"index.html work counter is {match.group(1)}; catalog has {len(works)}")
    # The public dashboard is generated after catalog validation in the workflow.
    status_path = ROOT / "automation-status.json"
    if status_path.is_file():
        try:
            public_status = json.loads(status_path.read_text(encoding="utf-8"))
            status_catalog = public_status.get("catalog", {})
            if status_catalog.get("works") != len(works):
                error(f"automation-status.json work count is {status_catalog.get('works')}; catalog has {len(works)}")
            if status_catalog.get("performers") != len(performers):
                error(f"automation-status.json performer count is {status_catalog.get('performers')}; catalog has {len(performers)}")
        except Exception as exc:
            error(f"automation-status.json is invalid JSON: {exc}")

    policy_path = ROOT / "editorial-policy.html"
    if policy_path.is_file():
        policy_html = policy_path.read_text(encoding="utf-8")
        if f"現行カタログは{len(works)}件" not in policy_html and f"{len(works)}件中" not in policy_html:
            error(f"editorial-policy.html does not disclose current total of {len(works)} works")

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
