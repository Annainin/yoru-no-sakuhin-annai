"""State-aware exclusions for FANZA review and publication pipelines."""
import re

CODE_FIELDS = (
    "productCode", "manufacturerProductCode", "apiProductCode",
    "contentId", "imageContentId", "officialProductCode",
)
PUBLISHED_STATES = {
    "published", "published_in_catalog", "already_published",
}
HOLD_STATES = {
    "editorial_hold", "editorial_hold_consent_review",
    "editorial_hold_coercion", "editorial_hold_age_wording",
    "safety_hold", "publication_hold", "held",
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
    """Return only published and explicit safety/editorial holds.

    Merely appearing in a review queue, verification log, or pending record
    does not block a candidate from being evaluated again.
    """
    published, safety_hold = set(), set()

    def walk(value, inherited_state=None):
        if isinstance(value, list):
            for child in value:
                walk(child, inherited_state)
            return
        if not isinstance(value, dict):
            return

        statuses = {
            str(value.get(field, "")).strip().lower()
            for field in ("publicationStatus", "reviewStatus", "status")
            if value.get(field)
        }
        explicit_hold = bool(
            value.get("publicationHoldReason")
            or value.get("editorialHoldReasons")
            or value.get("safetyHold")
        )
        if statuses & PUBLISHED_STATES or value.get("catalogEntryId"):
            state = "published"
        elif statuses & HOLD_STATES or any(s.startswith("editorial_hold") for s in statuses) or explicit_hold:
            state = "safety_hold"
        else:
            state = inherited_state

        keys = set()
        for field in CODE_FIELDS:
            keys.update(code_keys(value.get(field)))
        if state == "published":
            published.update(keys)
        elif state == "safety_hold":
            safety_hold.update(keys)

        for child in value.values():
            if isinstance(child, (dict, list)):
                walk(child, state)

    for document in documents:
        walk(document)
    return {"published": published, "safety_hold": safety_hold}
