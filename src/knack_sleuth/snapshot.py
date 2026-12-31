"""A metadata snapshot meant for a repository.

Knack's metadata endpoint returns more than the app's structure. Beside the
objects and scenes it carries the account that owns the app: the builder's
session user (email address and utility key), billing status, plan limits and
storage buckets. Inside the app, every email rule carries its message body,
its sender and any address typed into it. A raw export committed to a
repository carries all of it along.

:func:`trim_metadata` keeps what describes the app and drops the rest:

- At the application level it works from a list of keys to keep, so a block
  Knack adds later is dropped until someone decides it is structure.
- Inside an email rule's payload it keeps the subject and the keys that say
  who receives the message, and replaces every other piece of text with the
  field references that text made. A key it does not know is treated as
  text, so a shape Knack adds later is trimmed, not passed through.
- Everywhere in objects and scenes, an email address keeps only its domain.

Everything else in objects and scenes is kept as it is, including text the
builder wrote elsewhere (rich text views, form instructions, a subject line).
A trimmed snapshot is not a reviewed one.

``trim_metadata(data, objects_only=True)`` goes further, for a caller that
needs the data model and nothing about pages: it drops scenes, record counts,
tasks and rules, and keeps each object and field by a list of keys. The
usage analyses lose every page and view to look in, so most fields look
unused: it is a schema to read, not an app to analyse.
"""

import copy
import json
import re
from typing import Any

from knack_sleuth.models import Application
from knack_sleuth.sleuth import FIELD_KEY_PATTERN

# The application keys that describe the app's structure. Everything the
# analyses read is here; `account` and `settings` are cut down separately.
KEPT_APPLICATION_KEYS = (
    "id",
    "name",
    "slug",
    "description",
    "home_scene",
    "objects",
    "scenes",
    "counts",
)

# `account.slug` is half of every builder link (see `core.builder_url`).
KEPT_ACCOUNT_KEYS = ("slug",)

# The app's time zone decides what "today" means to a date filter.
KEPT_SETTINGS_KEYS = ("timezone",)

# What an objects-only snapshot keeps of each object and field. Left out on
# purpose: an object's tasks, and a field's rules and validation, which hold
# values somebody typed.
OBJECTS_ONLY_OBJECT_KEYS = (
    "key",
    "name",
    "type",
    "user",
    "status",
    "identifier",
    "profile_key",
    "inflections",
    "sort",
    "connections",
)
OBJECTS_ONLY_FIELD_KEYS = (
    "key",
    "name",
    "type",
    "required",
    "unique",
    "immutable",
    "user",
    "isSystemField",
    "format",
    "relationship",
)
# Format keys that hold a default somebody typed. The rest of a format is
# kept, including what a formula is told to count or add up.
OBJECTS_ONLY_FORMAT_DROPS = frozenset(
    {"default", "default_date", "default_time", "blank", "label"}
)

TRIMMED = "[trimmed]"

# Keys of an email payload whose text is kept: the subject, and the ones
# that say who gets the message and how. Text under any other key is
# replaced, so an unknown key cannot carry a body or a name through.
_PAYLOAD_KEPT_KEYS = frozenset(
    {
        "subject",
        "recipient_mode",
        "recipient_type",
        "field",
        "connection",
        "key",
        "action",
    }
)

# A field reference in running text: a merge tag kept whole, such as
# `{field_4}` or `{field_107.field_89}`, or a bare key as the analyses
# recognise one.
_FIELD_REFERENCE = re.compile(
    r"\{field_\d+(?:\.field_\d+)*\}|" + FIELD_KEY_PATTERN.pattern
)

# An email address, or one this module already masked. Group 1 is the domain.
_ADDRESS = re.compile(
    r"(?:[A-Za-z0-9._%+-]+|\*\*\*)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)"
)


def _mask_addresses(text: str) -> str:
    """The text with each address in it cut down to its domain."""
    return _ADDRESS.sub(lambda match: f"***@{match.group(1)}", text)


def _only_domains(text: str) -> str:
    """What is left of a value that should hold addresses: their domains.

    Nothing else in the value survives, so a display name beside the
    address does not either. One address gives the form
    `rules.mask_address` reports, so a rules report reads the same.
    """
    if not text.strip():
        return text
    domains = _ADDRESS.findall(text)
    return ", ".join(f"***@{domain}" for domain in domains) if domains else "***"


def _only_references(text: str) -> str:
    """What is left of written text: the field references it made.

    They are what makes a field count as used, so they stay, in order.
    """
    if not text:
        return text
    references = [match.group(0) for match in _FIELD_REFERENCE.finditer(text)]
    return " ".join([TRIMMED, *references])


def _trim_payload(value: Any, key: str = "") -> Any:
    """A copy of an email payload, or any part of one, with its text trimmed.

    ``key`` is the key the value sits under; a list's items sit under the
    list's key.
    """
    if isinstance(value, dict):
        return {name: _trim_payload(item, str(name)) for name, item in value.items()}
    if isinstance(value, list):
        return [_trim_payload(item, key) for item in value]
    if not isinstance(value, str):
        return value
    if key in _PAYLOAD_KEPT_KEYS:
        return _mask_addresses(value)
    if "email" in key or key == "recipients":
        return _only_domains(value)
    return _only_references(value)


def trim_content(value: Any) -> Any:
    """A deep copy of any part of the metadata, safe to keep.

    An email payload is whatever is stored under the key ``email``, which is
    where form rules, action links and scheduled tasks all keep theirs.
    Outside a payload only addresses change.
    """
    if isinstance(value, list):
        return [trim_content(item) for item in value]
    if isinstance(value, str):
        return _mask_addresses(value)
    if not isinstance(value, dict):
        return value
    return {
        key: _trim_payload(item, "email")
        if key == "email" and isinstance(item, dict | list)
        else trim_content(item)
        for key, item in value.items()
    }


def _require(shape_is_right: bool, problem: str) -> None:
    """Refuse to write an objects-only file from metadata of another shape.

    Passing such a part through would put untrimmed content in a file that
    is named as having none.
    """
    if not shape_is_right:
        raise ValueError(f"Cannot keep objects only: {problem}")


def _object_only(obj: Any) -> dict[str, Any]:
    """One object as an objects-only snapshot keeps it."""
    _require(isinstance(obj, dict), "an object is not a JSON object")
    kept = {key: obj[key] for key in OBJECTS_ONLY_OBJECT_KEYS if key in obj}
    fields = obj.get("fields")
    if fields is not None:
        _require(
            isinstance(fields, list), f"'fields' of {obj.get('key')} is not a list"
        )
        kept["fields"] = [_field_only(field) for field in fields]
    return kept


def _field_only(field: Any) -> dict[str, Any]:
    _require(isinstance(field, dict), "a field is not a JSON object")
    kept = {key: field[key] for key in OBJECTS_ONLY_FIELD_KEYS if key in field}
    if isinstance(kept.get("format"), dict):
        kept["format"] = {
            key: value
            for key, value in kept["format"].items()
            if key not in OBJECTS_ONLY_FORMAT_DROPS
        }
    return kept


def _objects_only(objects: Any) -> list[dict[str, Any]]:
    _require(isinstance(objects, list), "'objects' is not a list")
    return [_object_only(obj) for obj in objects]


def _application(data: Any) -> dict[str, Any] | None:
    application = data.get("application") if isinstance(data, dict) else None
    return application if isinstance(application, dict) else None


def trim_metadata(
    data: dict[str, Any], *, objects_only: bool = False, counts: bool = True
) -> dict[str, Any]:
    """Return a copy of a raw metadata export with only the app's structure.

    Kept: the application's id, name, slug, description, home scene, objects,
    scenes and record counts, plus the account's slug and the app's time
    zone. Dropped: every other application key (the rest of the account
    block, settings, design, storage and so on) and anything beside
    ``application`` at the top level. Inside objects and scenes, each email
    rule loses its body and its sender, and every address keeps only its
    domain.

    The result loads as :class:`~knack_sleuth.models.KnackAppMetadata` and
    every analysis finds the same things in it. It shares nothing with the
    input, which is not modified.

    ``counts=False`` leaves the record counts out. They change whenever a
    record is added, so a snapshot that is committed on a schedule changes
    with them; without them the analyses report every object as empty.

    With ``objects_only`` the result is the data model alone. Scenes and
    record counts go, and each object and field keeps only the keys in
    ``OBJECTS_ONLY_OBJECT_KEYS`` and ``OBJECTS_ONLY_FIELD_KEYS``: no tasks,
    no field rules or validation, and no default values in a field's format.
    It still loads as ``KnackAppMetadata`` and fields classify the same, but
    the usage analyses have no page or view to look in, so most fields look
    unused.

    Raises:
        ValueError: ``data`` is not a metadata export, or with
            ``objects_only`` its objects or fields are not lists of JSON
            objects.
    """
    application = _application(data)
    if application is None:
        raise ValueError("Not a Knack metadata export: no 'application' object")

    trimmed = {
        key: application[key] for key in KEPT_APPLICATION_KEYS if key in application
    }
    if objects_only:
        trimmed.pop("scenes", None)
        if "objects" in trimmed:
            trimmed["objects"] = _objects_only(trimmed["objects"])
    if objects_only or not counts:
        trimmed.pop("counts", None)
    for block, keys in (
        ("account", KEPT_ACCOUNT_KEYS),
        ("settings", KEPT_SETTINGS_KEYS),
    ):
        source = application.get(block)
        if isinstance(source, dict) and (
            kept := {key: source[key] for key in keys if key in source}
        ):
            trimmed[block] = kept

    return {
        "application": {
            key: trim_content(value)
            if key in ("objects", "scenes")
            else copy.deepcopy(value)
            for key, value in trimmed.items()
        }
    }


def is_trimmed(app: Application) -> bool:
    """Whether :func:`trim_metadata` would find nothing to drop.

    Checks the application's keys, then its pages, so a small hand-made export
    that still has an email body does not count as trimmed.
    """
    if (
        app.model_extra
        or app.design
        or app.account.keys() - set(KEPT_ACCOUNT_KEYS)
        or app.settings.keys() - set(KEPT_SETTINGS_KEYS)
    ):
        return False
    scenes = [scene.model_dump(mode="json") for scene in app.scenes]
    return trim_content(scenes) == scenes


def dump_snapshot(data: dict[str, Any]) -> str:
    """Serialize a snapshot so that the same metadata always gives the same text.

    Dictionary keys are sorted; lists keep Knack's order, which carries
    meaning (field order, form inputs, rule order). The text is ASCII, with
    other characters escaped, so it reads the same under any encoding. It
    ends with a newline.

    Sorted keys do not change what any analysis finds. Outputs that follow
    key order come out arranged differently than for the raw export: the
    usages inside one view (impact analysis and the two searches), and each
    field's format in the YAML database schema.
    """
    return json.dumps(data, indent=2, sort_keys=True) + "\n"
