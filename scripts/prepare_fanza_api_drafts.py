#!/usr/bin/env python3
"""Prepare API-first catalog drafts from FANZA API data; never publishes to the live catalog."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

INPUT = Path("data/fanza_candidates.json")
CATALOG = Path("catalog.json")
OUTPUT = Path("data/fanza_api_publication_drafts.json")

HOLD_PATTERNS = {
    "age_or_school_ambiguity": r"女子校生|女子高生|高校|中学|小学生|未成年|少女|児童|幼女|JK|ＪＫ|学生|学園|生徒|教室|スクール|女子大生",
    "coercion_or_criminal_theme": r"強制|監禁|痴漢|凌辱|レイプ|レ●プ|無理やり|抵抗|嫌が|睡眠|昏睡|泥酔|盗撮|拉致|強姦|暴行|脅迫|強要|帰してくれない|奴隷|媚薬|調教|洗脳|薬漬け|襲われ|NTR|寝取られ",
    "family_relationship_ambiguity": r"義父|義母|義兄|義妹|義姉|実父|実母|父親|母親|母娘|父娘|近親|親子|兄妹|姉弟|叔父|叔母|祖父|祖母",
    "compilation_or_collection": r"BEST|ベスト|総集編|完全版|コンプリート|コレクション|ランキング",
    "scatological_or_excretion_theme": r"うんこ|糞|便|排泄|スカトロ|飲尿|放尿|おしっこ|小便|尿道|お漏らし|おもらし|ゲロ|嘔吐|浣腸",
}
COMPILED = {key: re.compile(value, re.I) for key, value in HOLD_PATTERNS.items()}


def safe_https(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urlparse(value.strip())
        _ = parsed.port
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password


def code_keys(value):
    compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    if not compact:
        return set()
    keys = {compact}
    match = re.fullmatch(r"([a-z]+)0*(\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def existing_codes(catalog):
    found = set()
    for work in catalog.get("works", []):
        for field in ("productCode", "contentId", "imageContentId", "id"):
            found.update(code_keys(work.get(field)))
    return found


def main():
    source = json.loads(INPUT.read_text(encoding="utf-8"))
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    seen = existing_codes(catalog)
    drafts, holds = [], {}
    for item in source.get("candidates", []):
        code = item.get("productCode") or item.get("contentId")
        keys = code_keys(code) | code_keys(item.get("contentId"))
        if not keys or keys & seen:
            continue
        actresses = item.get("actresses") or []
        genres = item.get("genres") or []
        text = str(item.get("title", "")) + " " + " ".join(str(g.get("name", "")) for g in genres)
        reasons = [name for name, pattern in COMPILED.items() if pattern.search(text)]
        for reason in reasons:
            holds[reason] = holds.get(reason, 0) + 1
        if reasons or len(actresses) != 1:
            continue
        if not any(str(g.get("name", "")) == "単体作品" for g in genres):
            continue
        required = (item.get("title"), item.get("maker"), item.get("releaseDate"),
                    item.get("imageUrl"), item.get("affiliateUrl"), actresses[0].get("name"))
        if not all(required):
            continue
        if not all(safe_https(item.get(field)) for field in ("imageUrl", "affiliateUrl", "productUrl")):
            continue
        draft = {
            "draftStatus": "api_data_ready_for_editorial_review",
            "dataSource": "FANZA/DMM Webサービス 商品情報API",
            "productCode": item.get("productCode") or item.get("contentId"),
            "contentId": item.get("contentId"),
            "officialTitle": item.get("title"),
            "performer": actresses[0].get("name"),
            "performerApiId": actresses[0].get("id"),
            "maker": item.get("maker"),
            "label": item.get("label"),
            "releaseDate": str(item.get("releaseDate", ""))[:10],
            "duration": item.get("duration"),
            "workType": "vr" if any("VR" in str(g.get("name", "")).upper() for g in genres) else "standard",
            "format": "ダウンロード＋ストリーミング",
            "imageUrl": item.get("imageUrl"),
            "affiliateUrl": item.get("affiliateUrl"),
            "productUrl": item.get("productUrl"),
            "genres": [g.get("name", "") for g in genres],
            "verificationStatus": "fanza_api_item",
            "manufacturerCheckRequired": False,
            "editorialReviewRequired": True,
            "publicationApprovalRequired": True,
        }
        drafts.append(draft)
        seen.update(keys)
    drafts.sort(key=lambda x: (str(x.get("releaseDate", "")), str(x.get("productCode", ""))), reverse=True)
    result = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "sourceCreatedAt": source.get("createdAt"),
        "description": "FANZA API情報を基本データとして作成した掲載候補。メーカー公式個別ページ確認は原則不要。APIリンク・画像のHTTPS確認と編集審査を通過した候補のみを収録。",
        "draftCount": len(drafts),
        "automaticPublication": False,
        "manufacturerPageCheckRequired": False,
        "editorialApprovalRequired": True,
        "holdCounts": holds,
        "drafts": drafts,
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(drafts)} API-first drafts. Live catalog was NOT changed.")


if __name__ == "__main__":
    main()
