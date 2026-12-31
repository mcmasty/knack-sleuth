"""Tests for knack_sleuth.diff."""

import copy

import pytest

from knack_sleuth.diff import diff_applications, diff_to_markdown
from knack_sleuth.models import KnackAppMetadata
from knack_sleuth.snapshot import trim_metadata


@pytest.fixture
def old_app(sample_metadata_dict):
    return KnackAppMetadata(**sample_metadata_dict).application


@pytest.fixture
def mutated_dict(sample_metadata_dict):
    """A copy of the sample metadata with one of every kind of change applied."""
    d = copy.deepcopy(sample_metadata_dict)
    app = d["application"]

    objects_by_key = {obj["key"]: obj for obj in app["objects"]}

    # Object renamed
    objects_by_key["object_12"]["name"] = "Object Twelve Renamed"

    # Field changed (type + required) inside object_12
    # (field_89 is required=True in the sample data, so flip it to False)
    for field in objects_by_key["object_12"]["fields"]:
        if field["key"] == "field_89":
            field["type"] = "paragraph_text"
            field["required"] = False

    # Field removed from object_12
    objects_by_key["object_12"]["fields"] = [
        f for f in objects_by_key["object_12"]["fields"] if f["key"] != "field_104"
    ]

    # Field added to object_12
    objects_by_key["object_12"]["fields"].append(
        {"key": "field_9999", "name": "New Field", "type": "short_text"}
    )

    # Object removed (noise rule: its fields must NOT appear as removed fields)
    app["objects"] = [o for o in app["objects"] if o["key"] != "object_23"]

    # Object added (noise rule: its fields must NOT appear as added fields)
    app["objects"].append(
        {
            "key": "object_999",
            "name": "Brand New Object",
            "fields": [
                {"key": "field_9001", "name": "Title", "type": "short_text"},
                {"key": "field_9002", "name": "Amount", "type": "number"},
            ],
        }
    )

    scenes = app["scenes"]

    # Scene renamed
    scenes[0]["name"] = scenes[0]["name"] + " (Renamed)"

    # Scene removed
    scenes.pop()

    # Scene added (noise rule: its views must NOT appear as added views)
    scenes.append(
        {
            "key": "scene_999",
            "name": "Brand New Scene",
            "slug": "brand-new",
            "views": [{"key": "view_9001", "name": "New View", "type": "table"}],
        }
    )

    # View added + view renamed, in the first remaining scene that has views
    for scene in scenes:
        if scene.get("views") and scene["key"] != "scene_999":
            scene["views"][0]["name"] = "Totally Renamed View"
            scene["views"].append(
                {"key": "view_9999", "name": "Added View", "type": "form"}
            )
            break

    return d


@pytest.fixture
def new_app(mutated_dict):
    return KnackAppMetadata(**mutated_dict).application


@pytest.fixture
def result(old_app, new_app):
    return diff_applications(old_app, new_app)


class TestNoChanges:
    def test_identical_snapshots(self, old_app):
        diff = diff_applications(old_app, old_app)
        assert diff["has_changes"] is False
        for section in ("objects", "fields", "scenes", "views"):
            assert all(not entries for entries in diff[section].values())

    def test_has_changes_flag_set(self, result):
        assert result["has_changes"] is True


class TestObjectDiffs:
    def test_added(self, result):
        added = {e["key"]: e for e in result["objects"]["added"]}
        assert added["object_999"]["name"] == "Brand New Object"
        assert added["object_999"]["field_count"] == 2

    def test_removed(self, result):
        assert "object_23" in {e["key"] for e in result["objects"]["removed"]}

    def test_renamed(self, result):
        renamed = {e["key"]: e for e in result["objects"]["renamed"]}
        assert renamed["object_12"]["old_name"] == "Object Name 12"
        assert renamed["object_12"]["new_name"] == "Object Twelve Renamed"


class TestFieldDiffs:
    def test_added(self, result):
        assert "field_9999" in {e["key"] for e in result["fields"]["added"]}

    def test_removed(self, result):
        assert "field_104" in {e["key"] for e in result["fields"]["removed"]}

    def test_changed_attributes(self, result):
        changed = {e["key"]: e for e in result["fields"]["changed"]}
        assert "field_89" in changed
        changes = changed["field_89"]["changes"]
        assert changes["type"]["new"] == "paragraph_text"
        assert changes["required"] == {"old": True, "new": False}

    def test_removed_object_fields_not_listed(self, result, old_app):
        """Noise rule: removing object_23 must not spam the removed-fields list."""
        removed_obj = next(o for o in old_app.objects if o.key == "object_23")
        removed_field_keys = {f.key for f in removed_obj.fields}
        listed = {e["key"] for e in result["fields"]["removed"]}
        assert not (removed_field_keys & listed)

    def test_added_object_fields_not_listed(self, result):
        """Noise rule: adding object_999 must not spam the added-fields list."""
        listed = {e["key"] for e in result["fields"]["added"]}
        assert "field_9001" not in listed
        assert "field_9002" not in listed


class TestSceneAndViewDiffs:
    def test_scene_added(self, result):
        assert "scene_999" in {e["key"] for e in result["scenes"]["added"]}

    def test_scene_removed(self, result, old_app):
        assert old_app.scenes[-1].key in {e["key"] for e in result["scenes"]["removed"]}

    def test_scene_renamed(self, result, old_app):
        renamed = {e["key"]: e for e in result["scenes"]["renamed"]}
        assert old_app.scenes[0].key in renamed

    def test_view_added(self, result):
        assert "view_9999" in {e["key"] for e in result["views"]["added"]}

    def test_view_renamed(self, result, old_app):
        # The mutation renames the first view of the first remaining scene
        # that has views — recompute which one that was.
        target_scene = next(s for s in old_app.scenes[:-1] if s.views)
        renamed_view_key = target_scene.views[0].key

        changed = {e["key"]: e for e in result["views"]["changed"]}
        assert renamed_view_key in changed
        assert (
            changed[renamed_view_key]["changes"]["name"]["new"]
            == "Totally Renamed View"
        )

    def test_added_scene_views_not_listed(self, result):
        """Noise rule: adding scene_999 must not spam the added-views list."""
        assert "view_9001" not in {e["key"] for e in result["views"]["added"]}


class TestMarkdownReport:
    def test_contains_all_sections(self, result):
        md = diff_to_markdown(result)
        assert "# Metadata Diff" in md
        assert "## Objects Added (1)" in md
        assert "## Objects Removed (1)" in md
        assert "field_9999" in md
        assert "Object Twelve Renamed" in md

    def test_no_changes_report(self, old_app):
        md = diff_to_markdown(diff_applications(old_app, old_app))
        assert "No structural changes" in md


def _app(view: dict):
    fields = [("field_1", "Name"), ("field_2", "Email"), ("field_3", "Phone")]
    return KnackAppMetadata(
        application={
            "id": "app",
            "name": "App",
            "slug": "app",
            "account": {"slug": "acme", "name": "Not in a trimmed snapshot"},
            "home_scene": {"key": "scene_1", "slug": "page"},
            "objects": [
                {
                    "key": "object_1",
                    "name": "People",
                    "fields": [
                        {"key": key, "name": label, "type": "short_text"}
                        for key, label in fields
                    ],
                }
            ],
            "scenes": [
                {
                    "key": "scene_1",
                    "name": "Page",
                    "slug": "page",
                    "views": [{"key": "view_1", "name": "View", **view}],
                }
            ],
        }
    ).application


def _column(key: str, **extra) -> dict:
    return {"type": "field", "field": {"key": key}, "header": key, **extra}


def _table(*columns: dict, **extra) -> dict:
    return {"type": "table", "columns": list(columns), **extra}


def _list(*keys: str) -> dict:
    return _table(*map(_column, keys)) | {"type": "list"}


def _details(*keys: str) -> dict:
    entries = [{"key": key, "name": key} for key in keys]
    return {"type": "details", "columns": [{"groups": [{"columns": [entries]}]}]}


def _form(*keys: str) -> dict:
    inputs = [{"type": "short_text", "field": {"key": key}} for key in keys]
    return {"type": "form", "groups": [{"columns": [{"inputs": inputs}]}]}


def _emailing(body: str) -> dict:
    """A table whose first column's action link and whose own rules send email."""
    rule = {"email": {"message": body, "from_email": "a@example.com"}}
    return _table(
        _column("field_1", action_rules=[rule]), rules={"emails": [dict(rule)]}
    )


def _changes(old: dict, new: dict) -> dict:
    diff = diff_applications(_app(old), _app(new))
    changed = diff["views"]["changed"]
    assert diff["has_changes"] is bool(changed)
    return changed[0]["changes"] if changed else {}


class TestViewContents:
    """Issue #90: a change inside a view was reported as no change."""

    @pytest.mark.parametrize(
        "view",
        [lambda *keys: _table(*map(_column, keys)), _list, _details, _form],
        ids=["table", "list", "details", "form"],
    )
    def test_field_added_removed_reordered(self, view):
        one, two = view("field_1"), view("field_1", "field_2")
        email = [{"key": "field_2", "name": "Email"}]

        assert _changes(one, two) == {
            "fields": {
                "old": ["field_1"],
                "new": ["field_1", "field_2"],
                "added": email,
                "removed": [],
                "moved": [],
            }
        }
        assert _changes(two, one)["fields"]["removed"] == email
        moved = _changes(two, view("field_2", "field_1"))["fields"]
        assert (moved["added"], moved["removed"]) == ([], [])
        assert len(moved["moved"]) == 1

    def test_same_field_shown_twice(self):
        fields = _changes(
            _table(_column("field_1")), _table(_column("field_1"), _column("field_1"))
        )["fields"]
        assert fields["added"] == [{"key": "field_1", "name": "Name"}]
        assert fields["moved"] == []

    def test_other_setting_changed(self):
        old = _table(_column("field_1"), title="Old", description="Same")
        new = _table(_column("field_1"), title="New", description="Same")
        assert _changes(old, new) == {
            "settings": {"old": {"title": "Old"}, "new": {"title": "New"}}
        }

    def test_column_setting_changed_alongside_an_added_column(self):
        changes = _changes(
            _table(_column("field_1")),
            _table(_column("field_1", align="right"), _column("field_2")),
        )
        assert list(changes) == ["fields", "settings"]
        assert list(changes["settings"]["new"]) == ["columns"]

    def test_link_column_added(self):
        link = {"type": "link", "header": "Edit", "scene": "edit-person"}
        changes = _changes(_table(_column("field_1")), _table(_column("field_1"), link))
        assert list(changes) == ["settings"]

    def test_null_id_and_empty_defaults_are_not_changes(self):
        old = _table(_column("field_1"), _id="a", rules=None)
        new = _table(_column("field_1"), _id="b", links=[])
        assert _changes(old, new) == {}

    def test_field_deleted_from_the_app_is_still_named(self):
        old = _app(_table(_column("field_1"), _column("field_2")))
        new = _app(_table(_column("field_1")))
        new.objects[0].fields.pop(1)
        (view,) = diff_applications(old, new)["views"]["changed"]
        assert view["changes"]["fields"]["removed"][0]["name"] == "Email"

    def test_email_body_changed(self):
        assert list(_changes(_emailing("Hello"), _emailing("Goodbye"))) == ["settings"]

    def test_trimmed_snapshot_against_a_full_one(self, sample_metadata_dict):
        """What trimming removed is not a change, and is never printed."""
        full = copy.deepcopy(sample_metadata_dict)
        view = next(s for s in full["application"]["scenes"] if s["views"])["views"][0]
        rule = {"message": "SECRET", "from_email": "boss@corp.example", "subject": "A"}
        view["rules"] = {"emails": [{"email": rule}]}
        trimmed = KnackAppMetadata(**trim_metadata(full)).application

        def against_trimmed():
            live = KnackAppMetadata(**full).application
            return diff_applications(trimmed, live), diff_applications(live, trimmed)

        assert not any(diff["has_changes"] for diff in against_trimmed())
        rule["subject"] = "B"
        for diff in against_trimmed():
            assert list(diff["views"]["changed"][0]["changes"]) == ["settings"]
            assert "SECRET" not in str(diff)
            assert "boss@" not in str(diff)

    def test_link_moved_alongside_an_added_field(self):
        link = {"type": "link", "header": "Edit", "scene": "edit-person"}
        changes = _changes(
            _table(_column("field_1"), link),
            _table(link, _column("field_1"), _column("field_2")),
        )
        assert list(changes) == ["fields", "settings"]

    def test_field_moved_to_another_group_alongside_an_added_field(self):
        def form(*groups):
            return {"type": "form", "groups": [_form(*g)["groups"][0] for g in groups]}

        old = form(["field_1", "field_2"], ["field_3"])
        assert list(_changes(old, form(["field_1"], ["field_2"]))) == [
            "fields",
            "settings",
        ]
        assert list(_changes(old, form(["field_1", "field_2"]))) == ["fields"]

    def test_first_field_in_an_empty_column(self):
        def details(*columns):
            return {"type": "details", "columns": [{"groups": [{"columns": columns}]}]}

        one, two = {"key": "field_1"}, {"key": "field_2"}
        assert list(_changes(details([one], []), details([one], [two]))) == ["fields"]

    def test_repeated_field_added_while_the_first_copy_is_edited(self):
        changes = _changes(
            _table(_column("field_1")),
            _table(_column("field_1", align="right"), _column("field_1")),
        )
        assert list(changes) == ["fields", "settings"]

    def test_repeated_field_added_and_moved(self):
        fields = _changes(
            _table(_column("field_1"), _column("field_2")),
            _table(_column("field_2"), _column("field_1"), _column("field_1")),
        )["fields"]
        assert [f["key"] for f in fields["added"]] == ["field_1"]
        assert len(fields["moved"]) == 1

    def test_report_names_the_field_that_moved(self):
        old, new = (
            _app(_table(*map(_column, keys)))
            for keys in (
                ("field_1", "field_2", "field_3"),
                ("field_3", "field_1", "field_2"),
            )
        )
        md = diff_to_markdown(diff_applications(old, new))
        assert md.rstrip().endswith("fields: moved Phone (field_3)")

    def test_report_text(self):
        old = _table(_column("field_1"), _column("field_2"), title="Old")
        new = _table(_column("field_3"), _column("field_1"), title="New")
        md = diff_to_markdown(diff_applications(_app(old), _app(new)))
        assert (
            "- Page → **View** (`view_1`): fields: +Phone (field_3), "
            "-Email (field_2); settings: title"
        ) in md
