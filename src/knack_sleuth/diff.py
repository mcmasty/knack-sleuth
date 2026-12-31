"""Structural diff between two Knack application metadata snapshots.

Knack keys (``object_N``, ``field_N``, ``scene_N``, ``view_N``) are stable
identifiers, so entities are matched by key: a rename shows up as a rename,
not as a removal plus an addition.

Noise rules:
- Fields of an added/removed object are NOT also reported as added/removed
  fields — the object-level entry covers them.
- Views of an added/removed scene are NOT also reported as added/removed
  views, for the same reason.

Record counts are data, not structure, and are deliberately excluded.

A view's contents are compared in two parts: the fields it shows, by key, and
every other setting, so that no view edit goes unreported. A trimmed snapshot
(see ``snapshot``) has lost its email bodies and addresses, so against a full
one that loss is not a change, and an edit to a body cannot be seen.
"""

from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

from knack_sleuth.models import Application, KnackField, KnackObject, Scene, View
from knack_sleuth.snapshot import trim_content

# Field attributes compared for change detection (beyond the relationship,
# which is handled separately for connection fields).
_FIELD_ATTRS = ("name", "type", "required", "unique")
_VIEW_ATTRS = ("name", "type")
# View attributes that lay out its columns, details fields or form inputs.
_LAYOUT_ATTRS = ("columns", "groups", "inputs")
# Compared separately, or an internal ID rather than a setting.
_NOT_SETTINGS = {*_VIEW_ATTRS, "key", "_id"}


def _sort_key(key: str) -> tuple[str, int]:
    """Natural sort for Knack keys: object_10 sorts after object_2."""
    prefix, _, num = key.rpartition("_")
    return (prefix, int(num)) if num.isdigit() else (key, 0)


def _relationship_repr(field: KnackField) -> dict[str, str] | None:
    """Comparable representation of a connection field's relationship."""
    rel = field.relationship
    if rel is None:
        return None
    return {"object": rel.object, "has": rel.has, "belongs_to": rel.belongs_to}


def _match(old: list, new: list) -> tuple[list, list, list[tuple[Any, Any]]]:
    """(added, removed, kept) entities matched by key, each in key order.

    ``kept`` pairs the old and new version of an entity in both snapshots.
    """
    old_by_key = {entity.key: entity for entity in old}
    new_by_key = {entity.key: entity for entity in new}
    return (
        [new_by_key[k] for k in sorted(new_by_key.keys() - old_by_key, key=_sort_key)],
        [old_by_key[k] for k in sorted(old_by_key.keys() - new_by_key, key=_sort_key)],
        [
            (old_by_key[k], new_by_key[k])
            for k in sorted(old_by_key.keys() & new_by_key, key=_sort_key)
        ],
    )


def _attr_changes(old: Any, new: Any, attrs: tuple[str, ...]) -> dict[str, Any]:
    return {
        attr: {"old": getattr(old, attr), "new": getattr(new, attr)}
        for attr in attrs
        if getattr(old, attr) != getattr(new, attr)
    }


def _field_changes(old: KnackField, new: KnackField) -> dict[str, Any]:
    changes = _attr_changes(old, new, _FIELD_ATTRS)
    old_rel, new_rel = _relationship_repr(old), _relationship_repr(new)
    if old_rel != new_rel:
        changes["relationship"] = {"old": old_rel, "new": new_rel}
    return changes


def _layout_entries(value: Any) -> Iterator[dict[str, Any]]:
    """Every column, details field, form input or link in a view's layout.

    Tables list them directly; details views and forms nest them in groups and
    columns, to a depth that varies by view type.
    """
    if isinstance(value, list):
        for item in value:
            yield from _layout_entries(item)
    elif isinstance(value, dict):
        nested = [value[a] for a in _LAYOUT_ATTRS if isinstance(value.get(a), list)]
        if nested:
            yield from _layout_entries(nested)
        else:
            yield value


def _same(old: Any, new: Any) -> bool:
    """Equal, or one is the trimmed copy of the other."""
    return old == new or trim_content(old) == new or old == trim_content(new)


def _shown_field(entry: dict[str, Any], field_names: dict[str, str]) -> str | None:
    """The key of the field a layout entry shows; None for links and the like."""
    field = entry.get("field")
    key = field.get("key") if isinstance(field, dict) else entry.get("key")
    return key if isinstance(key, str) and key in field_names else None


def _shown_field_changes(
    old: list[str], new: list[str], field_names: dict[str, str]
) -> dict[str, Any]:
    """How the fields a view shows changed. A field can be shown twice."""
    if old == new:
        return {}
    added, removed = Counter(new) - Counter(old), Counter(old) - Counter(new)
    return {
        "old": old,
        "new": new,
        "added": [{"key": k, "name": field_names[k]} for k in added.elements()],
        "removed": [{"key": k, "name": field_names[k]} for k in removed.elements()],
        "reordered": [k for k in old if k not in removed and k not in added]
        != [k for k in new if k not in removed and k not in added],
    }


def _view_changes(old: View, new: View, field_names: dict[str, str]) -> dict[str, Any]:
    """``fields`` holds the changes to the fields shown, ``settings`` the old
    and new value of every other attribute that differs."""
    changes = _attr_changes(old, new, _VIEW_ATTRS)
    old_data = old.model_dump(mode="json", exclude_none=True, exclude=_NOT_SETTINGS)
    new_data = new.model_dump(mode="json", exclude_none=True, exclude=_NOT_SETTINGS)
    if old_data == new_data:
        return changes

    def shown(data: dict[str, Any]) -> list[str]:
        entries = _layout_entries([data.get(attr) for attr in _LAYOUT_ATTRS])
        return [key for e in entries if (key := _shown_field(e, field_names))]

    fields = _shown_field_changes(shown(old_data), shown(new_data), field_names)
    if fields:
        changes["fields"] = fields
    moved = {f["key"] for kind in ("added", "removed") for f in fields.get(kind, [])}

    def differs(attr: str) -> bool:
        old_value, new_value = old_data.get(attr), new_data.get(attr)
        if _same(old_value, new_value):
            return False
        if not fields or attr not in _LAYOUT_ATTRS:
            return True
        # The field changes explain some of the difference. Look for more in
        # what is left: another field's column settings, or a link.
        old_rest, new_rest = (
            [e for e in _layout_entries(v) if _shown_field(e, field_names) not in moved]
            for v in (old_value, new_value)
        )
        return any(
            not any(_same(entry, other) for other in others)
            for entries, others in ((old_rest, new_rest), (new_rest, old_rest))
            for entry in entries
        )

    settings = [a for a in sorted(old_data.keys() | new_data.keys()) if differs(a)]
    if settings:
        changes["settings"] = {
            "old": {a: old_data[a] for a in settings if a in old_data},
            "new": {a: new_data[a] for a in settings if a in new_data},
        }
    return changes


def _object_entry(obj: KnackObject) -> dict[str, Any]:
    return {"key": obj.key, "name": obj.name, "field_count": len(obj.fields)}


def _scene_entry(scene: Scene) -> dict[str, Any]:
    return {
        "key": scene.key,
        "name": scene.name,
        "slug": scene.slug,
        "view_count": len(scene.views),
    }


def _diff_parents(
    old: list, new: list, describe: Callable[[Any], dict[str, Any]]
) -> tuple[dict[str, list[dict]], list[tuple[Any, Any]]]:
    """The added/removed/renamed section for objects or scenes, and the
    (old, new) pairs in both snapshots."""
    added, removed, kept = _match(old, new)
    section = {
        "added": [describe(entity) for entity in added],
        "removed": [describe(entity) for entity in removed],
        "renamed": [
            {"key": o.key, "old_name": o.name, "new_name": n.name}
            for o, n in kept
            if o.name != n.name
        ],
    }
    return section, kept


def _diff_children(
    parents: list[tuple[Any, Any]],
    prefix: str,
    children: str,
    compare: Callable[[Any, Any], dict[str, Any]],
) -> dict[str, list[dict]]:
    """The added/removed/changed section for fields or views.

    Only for parents in both snapshots (noise rule). ``prefix`` names the
    parent in each entry ("object" or "scene"); ``children`` is the parent's
    attribute that lists them.
    """

    def entry(parent: Any, child: Any) -> dict[str, Any]:
        return {
            f"{prefix}_key": parent.key,
            f"{prefix}_name": parent.name,
            "key": child.key,
            "name": child.name,
        }

    section: dict[str, list[dict]] = {"added": [], "removed": [], "changed": []}
    for old, new in parents:
        added, removed, kept = _match(getattr(old, children), getattr(new, children))
        section["added"] += [{**entry(new, c), "type": c.type} for c in added]
        section["removed"] += [{**entry(old, c), "type": c.type} for c in removed]
        section["changed"] += [
            {**entry(new, new_child), "changes": changes}
            for old_child, new_child in kept
            if (changes := compare(old_child, new_child))
        ]
    return section


def _counts(app: Application) -> dict[str, int]:
    return {
        "objects": len(app.objects),
        "fields": sum(len(obj.fields) for obj in app.objects),
        "scenes": len(app.scenes),
        "views": sum(len(scene.views) for scene in app.scenes),
    }


def diff_applications(old: Application, new: Application) -> dict[str, Any]:
    """Compute a structural diff between two application snapshots.

    Returns a JSON-serializable dict with ``objects``, ``fields``, ``scenes``,
    and ``views`` sections (each with added/removed/renamed-or-changed lists),
    a ``summary`` section, and a top-level ``has_changes`` flag.
    """
    field_names = {
        f.key: f.name for app in (old, new) for o in app.objects for f in o.fields
    }
    objects, kept_objects = _diff_parents(old.objects, new.objects, _object_entry)
    scenes, kept_scenes = _diff_parents(old.scenes, new.scenes, _scene_entry)
    sections = {
        "objects": objects,
        "fields": _diff_children(kept_objects, "object", "fields", _field_changes),
        "scenes": scenes,
        "views": _diff_children(
            kept_scenes,
            "scene",
            "views",
            lambda old_view, new_view: _view_changes(old_view, new_view, field_names),
        ),
    }
    return {
        "summary": {
            "old_app_name": old.name,
            "new_app_name": new.name,
            "old_counts": _counts(old),
            "new_counts": _counts(new),
        },
        **sections,
        "has_changes": any(
            entries for section in sections.values() for entries in section.values()
        ),
    }


# (title, section, kind) of every list in a diff, in the order reports print them.
DIFF_SECTIONS = tuple(
    (f"{section} {kind}".title(), section, kind)
    for section, last in (
        ("objects", "renamed"),
        ("fields", "changed"),
        ("scenes", "renamed"),
        ("views", "changed"),
    )
    for kind in ("added", "removed", last)
)


def _format_change(attr: str, change: dict[str, Any]) -> str:
    if attr == "fields":
        parts = [f"+{f['name']} ({f['key']})" for f in change["added"]]
        parts += [f"-{f['name']} ({f['key']})" for f in change["removed"]]
        parts += ["reordered"] if change["reordered"] else []
        return f"fields: {', '.join(parts)}"
    if attr == "settings":
        # Names only: a value can be a whole rule set. The JSON output has them.
        return f"settings: {', '.join(sorted(change['old'].keys() | change['new']))}"
    return f"{attr}: {change['old']!r} → {change['new']!r}"


def format_changes(entry: dict[str, Any]) -> str:
    """A changed field or view's changes, as 'attr: old → new; ...'."""
    return "; ".join(
        _format_change(attr, change) for attr, change in entry["changes"].items()
    )


def _markdown_item(section: str, kind: str, e: dict[str, Any]) -> str:
    if kind == "renamed":
        return f"`{e['key']}`: {e['old_name']} → {e['new_name']}"
    if section == "objects":
        return f"**{e['name']}** (`{e['key']}`) — {e['field_count']} fields"
    if section == "scenes":
        return f"**{e['name']}** (`{e['key']}`, /{e['slug']}) — {e['view_count']} views"
    parent = e["object_name" if section == "fields" else "scene_name"]
    if kind == "changed":
        return f"{parent} → **{e['name']}** (`{e['key']}`): {format_changes(e)}"
    return f"{parent} → **{e['name']}** (`{e['key']}`, {e['type']})"


def diff_to_markdown(diff: dict[str, Any]) -> str:
    """Render a diff result as a human-friendly markdown report."""
    summary = diff["summary"]
    lines = [
        f"# Metadata Diff: {summary['new_app_name']}",
        "",
        "| | Old | New |",
        "|---|---|---|",
    ]
    for label, kind in (
        ("Objects", "objects"),
        ("Fields", "fields"),
        ("Scenes", "scenes"),
        ("Views", "views"),
    ):
        lines.append(
            f"| {label} | {summary['old_counts'][kind]} | {summary['new_counts'][kind]} |"
        )
    lines.append("")

    if not diff["has_changes"]:
        lines.append("**No structural changes detected.**")
        return "\n".join(lines)

    if summary["old_app_name"] != summary["new_app_name"]:
        lines.append(
            f"**Application renamed:** {summary['old_app_name']} → {summary['new_app_name']}"
        )
        lines.append("")

    for title, section, kind in DIFF_SECTIONS:
        entries = diff[section][kind]
        if entries:
            lines += [f"## {title} ({len(entries)})", ""]
            lines += [f"- {_markdown_item(section, kind, entry)}" for entry in entries]
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
