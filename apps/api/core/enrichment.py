"""Turning a freshly captured profile into an auditable update.

The refresh queue never overwrites a record blindly. Every pass computes a
field-level diff against what Noxus already believed, records each difference as
its own audit row, and only then applies whichever differences the run's merge
policy allows.
"""

from urllib.parse import urlparse

from django.utils import timezone

from .models import Contact, ContactChange, RefreshRun

# The fields a LinkedIn profile capture can contribute. Anything outside this
# list is ignored, so a change in the collector cannot silently widen what the
# refresh stores about a person.
TRACKED_FIELDS = (
    "full_name",
    "headline",
    "location",
    "about",
    "experience",
    "education",
    "skills",
)

# Fields that carry the most weight when judging how complete a record is.
QUALITY_WEIGHTS = {
    "full_name": 30,
    "headline": 20,
    "location": 15,
    "about": 10,
    "experience": 15,
    "education": 5,
    "skills": 5,
}


class ProfileUrlError(ValueError):
    """The supplied value is not a LinkedIn profile URL Noxus will accept."""


def normalize_profile_url(raw: str) -> tuple[str, str]:
    """Return the canonical URL and the dedup key for a LinkedIn profile.

    `https://LinkedIn.com/in/Some-Person/?trk=x` and
    `https://www.linkedin.com/in/some-person` are the same person, so both
    collapse onto the key `some-person`.
    """
    value = (raw or "").strip()
    if not value:
        raise ProfileUrlError("A LinkedIn profile URL is required.")
    if "://" not in value:
        value = f"https://{value.lstrip('/')}"
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in {"linkedin.com", "www.linkedin.com"} or parsed.scheme not in {
        "http",
        "https",
    }:
        raise ProfileUrlError(f"{raw} is not a linkedin.com URL.")
    segments = [segment for segment in parsed.path.split("/") if segment]
    if len(segments) < 2 or segments[0].lower() != "in":
        raise ProfileUrlError(f"{raw} is not a /in/ profile URL.")
    key = segments[1].lower()
    return f"https://www.linkedin.com/in/{key}", key


def clean_value(value):  # type: ignore[no-untyped-def]
    """Trim strings and lists so cosmetic whitespace never reads as a change."""
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, list):
        cleaned = [clean_value(item) for item in value]
        return [item for item in cleaned if item not in ("", None)]
    return value


def is_empty(value) -> bool:  # type: ignore[no-untyped-def]
    return value in (None, "", [], {})


def quality_score(data: dict) -> int:
    """0-100, how complete the stored record is across the weighted fields."""
    return sum(
        weight
        for field, weight in QUALITY_WEIGHTS.items()
        if not is_empty(clean_value(data.get(field)))
    )


def diff_profile(current: dict, captured: dict) -> list[dict]:
    """Field-level differences between the stored record and a new capture.

    A field the capture did not see at all is not a difference: LinkedIn hides
    sections depending on who is looking, and treating an unseen section as
    "deleted" would quietly destroy good data.
    """
    changes = []
    for field in TRACKED_FIELDS:
        if field not in captured:
            continue
        new_value = clean_value(captured.get(field))
        old_value = clean_value(current.get(field))
        if is_empty(new_value) and not is_empty(old_value):
            continue
        if new_value != old_value:
            changes.append(
                {"field": field, "old_value": old_value, "new_value": new_value}
            )
    return changes


def should_apply(policy, change: dict) -> bool:  # type: ignore[no-untyped-def]
    if policy == RefreshRun.MergePolicy.NEWEST_WINS:
        return True
    if policy == RefreshRun.MergePolicy.FILL_EMPTY_ONLY:
        return is_empty(change["old_value"])
    return False


def apply_capture(
    contact: Contact, captured: dict, run: RefreshRun | None = None
) -> dict:
    """Diff a capture into a contact, writing one audit row per changed field.

    Returns a summary the queue uses to advance: how many differences were seen,
    how many were applied, and whether the record actually moved.
    """
    policy = run.merge_policy if run else RefreshRun.MergePolicy.NEWEST_WINS
    changes = diff_profile(contact.data or {}, captured)
    data = dict(contact.data or {})
    applied_fields = []
    rows = []
    for change in changes:
        applied = should_apply(policy, change)
        if applied:
            data[change["field"]] = change["new_value"]
            applied_fields.append(change["field"])
        rows.append(
            ContactChange(
                contact=contact,
                run=run,
                field=change["field"],
                old_value=change["old_value"],
                new_value=change["new_value"],
                applied=applied,
            )
        )
    if rows:
        ContactChange.objects.bulk_create(rows)

    now = timezone.now()
    contact.data = data
    contact.state = Contact.State.FRESH
    contact.last_refreshed_at = now
    contact.quality_score = quality_score(data)
    fields = ["data", "state", "last_refreshed_at", "quality_score", "updated_at"]
    if applied_fields:
        contact.revision += 1
        contact.last_changed_at = now
        fields += ["revision", "last_changed_at"]
    contact.save(update_fields=fields)
    return {
        "changed_fields": [change["field"] for change in changes],
        "applied_fields": applied_fields,
        "pending_review": len(changes) - len(applied_fields),
        "updated": bool(applied_fields),
    }


def approve_change(change: ContactChange, user) -> ContactChange:  # type: ignore[no-untyped-def]
    """Apply a change that a manual-review run had held back."""
    contact = change.contact
    data = dict(contact.data or {})
    data[change.field] = change.new_value
    now = timezone.now()
    contact.data = data
    contact.revision += 1
    contact.last_changed_at = now
    contact.quality_score = quality_score(data)
    contact.save(
        update_fields=[
            "data",
            "revision",
            "last_changed_at",
            "quality_score",
            "updated_at",
        ]
    )
    change.applied = True
    change.reviewed_by = user
    change.reviewed_at = now
    change.save(update_fields=["applied", "reviewed_by", "reviewed_at", "updated_at"])
    return change


def erase_contact(contact: Contact) -> Contact:
    """Honour an erasure request while keeping the fact of the record.

    Values go, including inside the audit trail; the row and its history remain
    so the erasure itself stays provable.
    """
    now = timezone.now()
    contact.changes.update(old_value=None, new_value=None)
    contact.data = {}
    contact.state = Contact.State.ERASED
    contact.erased_at = now
    contact.quality_score = 0
    contact.save(
        update_fields=["data", "state", "erased_at", "quality_score", "updated_at"]
    )
    return contact
