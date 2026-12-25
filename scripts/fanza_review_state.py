"""State-aware exclusions for FANZA review and publication pipelines."""
import re

CODE_FIELDS = (
    "productCode", "manufacturerProductCode", "apiProductCode",
    "contentId", "imageContentId", "officialProductCode",
)
PUBLISHED_STATES = {
    "published", "published_in_catalog", "already_published",
}


def code_keys(value):
    compact = re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    if not compact:
        return set()
    keys = {compact}
    match = re.fullmatch(r"([a-z]+)0*(\\d+)", compact)
    if match:
        keys.add(match.group(1) + str(int(match.group(2))))
    return keys


def collect_blocked_codes(*documents):
    """Return published product codes only.

    Legacy content/editorial holds do not suppress FANZA API candidates;
    published records remain blocked to prevent duplicate catalog entries.
    """
    published = set()

    def walk(value, inherited_published=False):
        if isinstance(value, list):
            for child in value:
                walk(child, inherited_published)
            return
        if not isinstance(value, dict):
            return

        statuses = {
            str(value.get(field, "")).strip().lower()
            for field in ("publicationStatus", "reviewStatus", "status")
            if value.get(field)
        }
        is_published = inherited_published or bool(
            statuses & PUBLISHED_STATES or value.get("catalogEntryId")
        )
        keys = set()
        for field in CODE_FIELDS:
            keys.update(code_keys(value.get(field)))
        if is_published:
            published.update(keys)

        for child in value.values():
            if isinstance(child, (dict, list)):
                walk(child, is_published)

    for document in documents:
        walk(document)
    return {"published": published, "safety_hold": set()}
