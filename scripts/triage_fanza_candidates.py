#!/usr/bin/env python3
"""Build a conservative, review-only queue from the latest FANZA API candidate batch."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone
try:
    from .fanza_review_state import collect_blocked_codes
except ImportError:
    from fanza_review_state import collect_blocked_codes

INPUT = Path("data/fanza_candidates.json")
OUTPUT = Path("data/fanza_priority_review.json")
VERIFICATION_LOG = Path("data/fanza_official_verification.json")
REVIEW_QUEUE = Path("data/fanza_review_queue.json")

RULES = {
    "age_or_school_ambiguity": r"女子校生|女子高生|高校|中学|小学生|未成年|少女|児童|幼女|ＪＫ|JK|J○|Ｊ○|J●|制服|学生|勉強|成績|教育ママ|保母|保育|部員|ブルマ|体操服|家庭教師|保健室|ランドセル|幼なじみ|幼馴染|思春期|学生寮|学園|生徒|教室|スクール|女子大生",
    "coercion_or_criminal_theme": r"強制|強●|監禁|痴漢|凌辱|レイプ|レ●プ|無理やり|抵抗|嫌が|睡眠|昏睡|泥酔|盗撮|隠し撮り|拉致|強姦|暴行|不意打ち|つけ回し|つけまわし|戸惑|泣き叫|脅迫|弱みを握|言いなり|逆らえ|無断|ハメ撮り|盗み撮り|辱め|羞恥|力づく|力ずく|強要|させられ|逃げ|嫌だ|嫌なのに|帰してくれない|帰さない|捕食|声が出せない|気絶|薬漬け|奴隷|奴●|脅す|脅|黙って|痛めつけ|拘束|縛り|縛|折檻|強引|襲う|襲われ|NTR|寝取られ|媚薬|理解らせ|調教|服従|支配|洗脳|薬で|追い込|屈服|お仕置|監視|ストーカー",
    "family_relationship_ambiguity": r"義父|義母|義兄|義妹|義姉|実父|実母|父親|親父|母親|母娘|父娘|近親|親子|兄妹|姉弟|叔父|叔母|祖父|祖母|家族",
    "compilation_or_collection": r"BEST|ベスト|総集編|完全版|コンプリート|コレクション|100タイトル|1000タイトル|全[0-9０-９]+タイトル|[0-9０-９]+タイトル|[0-9０-９]+人全員|ランキング",
    # Conservative editorial hold for bodily-waste / scatological themes.
    "scatological_or_excretion_theme": r"うんこ|糞|便|排泄|スカトロ|飲尿|放尿|おしっこ|小便|尿道|尿|お漏らし|おもらし|ゲロ|嘔吐|浣腸|便器|肉便器",
}
COMPILED = {name: re.compile(pattern, re.I) for name, pattern in RULES.items()}


def is_vr(item):
    genres = item.get("genres") or []
    return any("VR" in str(g.get("name", "")).upper() for g in genres) or bool(
        re.search(r"【VR】|VR", item.get("title", ""), re.I)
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


def collect_reviewed_codes(value, found):
    if isinstance(value, dict):
        for key in ("productCode", "manufacturerProductCode", "apiProductCode", "contentId", "imageContentId", "officialProductCode"):
            if value.get(key):
                found.update(code_keys(value.get(key)))
        for child in value.values():
            collect_reviewed_codes(child, found)
    elif isinstance(value, list):
        for child in value:
            collect_reviewed_codes(child, found)


def find_verified_record(candidate, records):
    """Match a candidate to a prior official check despite zero-padding or code-field differences."""
    candidate_keys = set()
    for field in ("productCode", "contentId", "imageContentId", "manufacturerProductCode", "officialProductCode"):
        candidate_keys.update(code_keys(candidate.get(field)))
    if not candidate_keys:
        return None
    for row in records:
        row_keys = set()
        for field in ("productCode", "contentId", "imageContentId", "manufacturerProductCode", "apiProductCode", "officialProductCode"):
            row_keys.update(code_keys(row.get(field)))
        if candidate_keys.intersection(row_keys):
            return row
    return None


def hold_reasons(item):
    text = str(item.get("title", "")) + " " + " ".join(
        str(g.get("name", "")) for g in item.get("genres") or []
    )
    return [name for name, pattern in COMPILED.items() if pattern.search(text)]


def official_editorial_hold_reasons(record):
    """Apply the same conservative screen to manually recorded manufacturer-page text."""
    text_fields = (
        "officialTitle", "officialDescription", "officialSynopsis",
        "description", "synopsis", "editorialNotes",
    )
    text = " ".join(str(record.get(field, "")) for field in text_fields)
    reasons = [name for name, pattern in COMPILED.items() if pattern.search(text)]
    explicit = record.get("editorialHoldReasons") or []
    if isinstance(explicit, str):
        explicit = [explicit]
    reasons.extend(str(reason) for reason in explicit if str(reason))
    if record.get("publicationHoldReason") and "manual_publication_hold" not in reasons:
        reasons.append("manual_publication_hold")
    return list(dict.fromkeys(reasons))


def apply_official_verification(candidate_record, verified):
    """Copy official checks without allowing an editorial hold to become publishable."""
    reasons = official_editorial_hold_reasons(verified)
    candidate_record.update({
        "verificationStatus": verified.get("verificationStatus", "pending_official_maker_check"),
        "manufacturerOfficialUrl": verified.get("officialUrl"),
        "officialCheckedAt": verified.get("checkedAt"),
        "officiallyVerifiedFields": verified.get("verifiedFields", []),
        "officialProductCode": verified.get("manufacturerProductCode"),
        "officialDuration": verified.get("duration"),
        "remainingChecks": verified.get("remainingChecks", []),
        "editorialHoldReasons": reasons,
        "publicationHoldReason": verified.get("publicationHoldReason"),
        "publishable": bool(verified.get("publishable", False)) and not reasons,
    })
    return candidate_record


def make_record(item, rank, work_type):
    actress = item["actresses"][0]
    return {
        "reviewRank": rank,
        "productCode": item.get("productCode", ""),
        "contentId": item.get("contentId", ""),
        "officialTitleCandidate": item.get("title", ""),
        "performerCandidate": actress.get("name", ""),
        "performerApiId": actress.get("id", ""),
        "makerCandidate": item.get("maker", ""),
        "labelCandidate": item.get("label", ""),
        "releaseDateCandidate": str(item.get("releaseDate", ""))[:10],
        "durationCandidate": item.get("duration", ""),
        "workType": work_type,
        "formatCandidate": "配信",
        "imageUrl": item.get("imageUrl", ""),
        "affiliateUrl": item.get("affiliateUrl", ""),
        "productUrl": item.get("productUrl", ""),
        "genres": [g.get("name", "") for g in item.get("genres") or []],
        "informationSource": "DMM Webサービス 商品情報API",
        "verificationStatus": "pending_official_maker_check",
        "manufacturerOfficialUrl": None,
        "reviewChecklist": [
            "メーカー公式個別商品ページで正式タイトルを確認",
            "出演者名を確認",
            "品番を確認",
            "発売日を確認",
            "作品区分と安全性を確認",
            "確認日を記録",
        ],
        "publishable": False,
    }


def main():
    if not INPUT.exists():
        print("No FANZA candidate batch found; leaving the existing review priority queue unchanged.")
        return
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    items = data.get("candidates", [])
    pool = []
    hold_counts = {}
    review_documents = []
    if REVIEW_QUEUE.exists():
        review_documents.append(json.loads(REVIEW_QUEUE.read_text(encoding="utf-8")))
    if VERIFICATION_LOG.exists():
        review_documents.append(json.loads(VERIFICATION_LOG.read_text(encoding="utf-8")))
    blocked = collect_blocked_codes(*review_documents)
    published_codes = blocked["published"]
    safety_hold_codes = blocked["safety_hold"]
    already_published = 0
    safety_held = 0

    for item in items:
        item_keys = code_keys(item.get("productCode")) | code_keys(item.get("contentId"))
        if item_keys & published_codes:
            already_published += 1
            continue
        if item_keys & safety_hold_codes:
            safety_held += 1
            continue
        item_reasons = hold_reasons(item)
        for reason in item_reasons:
            hold_counts[reason] = hold_counts.get(reason, 0) + 1

        actresses = item.get("actresses") or []
        genres = item.get("genres") or []
        single_work = any(g.get("name") == "単体作品" for g in genres)
        required_fields = ("title", "productCode", "maker", "releaseDate", "imageUrl", "affiliateUrl")
        complete = all(item.get(key) for key in required_fields)

        if len(actresses) == 1 and single_work and complete and not item_reasons:
            pool.append(item)

    # Keep ordering deterministic: newest release first, then product code ascending.
    pool.sort(key=lambda x: str(x.get("productCode", "")))
    pool.sort(key=lambda x: str(x.get("releaseDate", "")), reverse=True)

    standard = [item for item in pool if not is_vr(item)][:20]
    vr = [item for item in pool if is_vr(item)][:15]
    selected = [make_record(item, i + 1, "standard") for i, item in enumerate(standard)]
    selected.extend(make_record(item, i + 1, "vr") for i, item in enumerate(vr))

    # Preserve manually checked manufacturer-page confirmations across future scans.
    if VERIFICATION_LOG.exists():
        verification_data = json.loads(VERIFICATION_LOG.read_text(encoding="utf-8"))
        verification_records = verification_data.get("records", [])
        for record in selected:
            verified = find_verified_record(record, verification_records)
            if verified:
                    apply_official_verification(record, verified)

    result = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "sourceFile": str(INPUT),
        "source": "FANZA digital/videoa API candidate batch",
        "scanned": len(items),
        "candidatePoolAfterConservativeScreen": len(pool),
        "alreadyPublishedExcluded": already_published,
        "safetyHeldExcluded": safety_held,
        "publishedCodeKeyCount": len(published_codes),
        "safetyHoldCodeKeyCount": len(safety_hold_codes),
        "priorityBatch": {
            "standard": len(standard),
            "vr": len(vr),
            "total": len(selected),
        },
        "notSelectedFromCandidatePool": len(pool) - len(selected),
        "holdReasonCountsOverlap": hold_counts,
        "selectionRules": [
            "出演者情報が1名だけ取得できている",
            "ジャンル情報に「単体作品」がある",
            "作品名・メーカー・発売日・画像・アフィリエイトリンクがそろっている",
            "年齢・学校設定、非同意・犯罪・暴力、近親関係、総集編、排泄・スカトロ系テーマを示す語句が見つかった候補は自動で保留",
            "公開済みの品番と明示的な安全・編集保留だけを除外。情報不足・確認中の候補は新しいAPI情報で再審査",
            "通常作品は発売日の新しい順に最大20件、VR作品は最大15件を選定",
        ],
        "importantLimitations": [
            "この自動判定は候補を優先順位付けするための一次スクリーニングであり、安全性や公式情報を証明するものではない。",
            "選定した作品もメーカー公式個別商品ページでの照合が完了するまで公開不可。",
            "メーカー公式ページURLは推測で作成せず、確認後に登録する。",
            "既存の公開カタログ catalog.json は変更していない。",
        ],
        "candidates": selected,
    }

    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Priority review queue: {len(standard)} standard + {len(vr)} VR = {len(selected)}.")
    print("Review-only. Live catalog was NOT changed.")


if __name__ == "__main__":
    main()
