"""trim_metadata: nothing sensitive survives, and no analysis changes."""

import copy
import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from knack_sleuth import (
    KnackAppMetadata,
    KnackSleuth,
    builder_url,
    collect_rules,
    diff_applications,
    dump_snapshot,
    load_app_metadata,
    trim_metadata,
)
from knack_sleuth.cli import cli
from knack_sleuth.db_schema import export_database_schema
from knack_sleuth.security import generate_security_report
from knack_sleuth.sleuth import FIELD_KEY_PATTERN
from knack_sleuth.snapshot import (
    OBJECTS_ONLY_FIELD_KEYS,
    OBJECTS_ONLY_FORMAT_DROPS,
    OBJECTS_ONLY_OBJECT_KEYS,
    is_trimmed,
)

runner = CliRunner()
DATA = Path(__file__).parent / "data"


def _round_trip(data: dict) -> KnackAppMetadata:
    """Load a trimmed snapshot the way a user would: from its saved text."""
    return KnackAppMetadata(**json.loads(dump_snapshot(trim_metadata(data))))


def test_account_and_app_level_blocks_are_dropped(sample_metadata_dict):
    user = sample_metadata_dict["application"]["account"]["session"]["user"]
    assert user["email"]
    assert user["utility_key"]

    text = dump_snapshot(trim_metadata(sample_metadata_dict))

    assert user["email"] not in text
    assert user["utility_key"] not in text
    application = json.loads(text)["application"]
    assert application["account"] == {
        "slug": sample_metadata_dict["application"]["account"]["slug"]
    }
    assert set(application) == {
        "id",
        "name",
        "slug",
        "description",
        "home_scene",
        "objects",
        "scenes",
        "counts",
        "account",
        "settings",
    }
    assert application["settings"] == {
        "timezone": sample_metadata_dict["application"]["settings"]["timezone"]
    }


def test_an_unknown_block_is_dropped(sample_metadata_dict):
    """A key Knack adds later is left out until it is listed as structure."""
    sample_metadata_dict["application"]["new_secret_block"] = {"token": "t0p"}
    sample_metadata_dict["beside_application"] = {"token": "t0p"}
    assert "t0p" not in dump_snapshot(trim_metadata(sample_metadata_dict))


def test_an_app_without_email_rules_keeps_objects_and_scenes(sample_metadata_dict):
    trimmed = trim_metadata(sample_metadata_dict)["application"]
    original = sample_metadata_dict["application"]
    assert trimmed["objects"] == original["objects"]
    assert trimmed["scenes"] == original["scenes"]


def test_email_rule_content_is_removed():
    raw = (DATA / "rules_app_meta.json").read_text()
    text = dump_snapshot(trim_metadata(json.loads(raw)))

    # Bodies, from form rules, action links and a scheduled task.
    for body in ("BODY_SECRET", "APPROVE_", "NOTIFY_", "TASK_"):
        assert body in raw
        assert body not in text
    # Mailboxes: custom recipients, senders and the leftovers Knack keeps on
    # field recipients.
    for mailbox in ("intake.officer", "task.custom", "noreply", "leftover"):
        assert f"{mailbox}@" in raw
        assert f"{mailbox}@" not in text
    assert '"from_name": "Intake"' in raw
    assert '"from_name": "[trimmed]"' in text
    # What stays: domains, subjects, and the field a body referred to.
    assert "***@staff.example" in text
    assert "Thanks for applying" in text
    assert '"message": "[trimmed] {field_4}"' in text


@pytest.mark.parametrize(
    ("body", "kept"),
    [
        (
            "Hi {field_1}, see {field_2.field_3}.",
            "[trimmed] {field_1} {field_2.field_3}",
        ),
        ("code field_7 and {Dear Ann field_8}", "[trimmed] field_7 field_8"),
        ("xfield_9 field_10x plain text", "[trimmed]"),
        ("", ""),
        (None, None),
    ],
)
def test_a_body_keeps_only_its_field_references(body, kept):
    rule = {
        "action": "email",
        "email": {"message": body, "recipients": ["a@b.example", 7]},
    }
    data = {"application": {"objects": [{"tasks": [{"action": rule}]}]}}
    email = trim_metadata(data)["application"]["objects"][0]["tasks"][0]["action"][
        "email"
    ]
    assert email["message"] == kept
    assert email["recipients"] == ["***@b.example", 7]


def test_input_is_not_modified(sample_metadata_dict):
    before = copy.deepcopy(sample_metadata_dict)
    trim_metadata(sample_metadata_dict)
    assert sample_metadata_dict == before


@pytest.mark.parametrize("account", [None, {}, {"name": "No slug"}, "absent"])
def test_an_app_without_an_account_slug(sample_metadata_dict, account):
    if account == "absent":
        del sample_metadata_dict["application"]["account"]
    else:
        sample_metadata_dict["application"]["account"] = account
    assert "account" not in trim_metadata(sample_metadata_dict)["application"]


@pytest.mark.parametrize(
    "data", [{}, {"application": None}, {"application": []}, [], "text", None]
)
def test_rejects_what_is_not_an_export(data):
    with pytest.raises(ValueError, match="Not a Knack metadata export"):
        trim_metadata(data)


def test_dump_is_stable_and_keeps_list_order(sample_metadata_dict):
    trimmed = trim_metadata(sample_metadata_dict)
    shuffled = {"application": dict(reversed(trimmed["application"].items()))}
    assert dump_snapshot(shuffled) == dump_snapshot(trimmed)
    assert dump_snapshot(trimmed).endswith("}\n")
    keys = [obj["key"] for obj in sample_metadata_dict["application"]["objects"]]
    saved = json.loads(dump_snapshot(trimmed))["application"]["objects"]
    assert [obj["key"] for obj in saved] == keys


def _analyses(metadata: KnackAppMetadata) -> dict:
    """Every analysis the library offers, as plain data."""
    sleuth = KnackSleuth(metadata)
    app = metadata.application
    keys = [k for obj in app.objects for k in (obj.key, *(f.key for f in obj.fields))]
    return {
        "summary": sleuth.generate_app_summary(),
        "impact": {key: sleuth.generate_impact_analysis(key) for key in keys},
        "rules": {
            o.key: collect_rules(metadata, object_key=o.key) for o in app.objects
        },
        "search": {
            key: [(u.location_type, u.context) for u in sleuth.search_field(key)]
            for key in keys
            if key.startswith("field_")
        },
        "orphaned_fields": [(o.key, f.key) for o, f in sleuth.find_orphaned_fields()],
        "orphaned_objects": [o.key for o in sleuth.find_orphaned_objects()],
        "orphaned_views": [
            (o.scene.key, o.view.key) for o in sleuth.find_orphaned_views()
        ],
        "security": generate_security_report(app).model_dump(),
        "schema": {
            fmt: export_database_schema(app, fmt)
            for fmt in ("json", "dbml", "yaml", "mermaid")
        },
        "builder_url": builder_url(app, "scene_1"),
    }


def _unordered(value):
    """The same data with every list sorted, to compare regardless of order."""
    if isinstance(value, dict):
        return {key: _unordered(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return sorted(
            (_unordered(item) for item in value),
            key=lambda item: json.dumps(item, sort_keys=True, default=str),
        )
    return value


def _trimmed_objects(*objects) -> str:
    return json.dumps(trim_metadata({"application": {"objects": list(objects)}}))


class TestRedactionFailsClosed:
    """Shapes no fixture has. An unknown shape must be trimmed, not kept."""

    def test_a_rule_stored_under_the_email_key(self):
        rule = {"key": "1", "email": {"message": "SECRET", "from_email": "a@b.example"}}
        text = _trimmed_objects({"action_rules": [{"email": rule}]})
        assert "SECRET" not in text
        assert "a@" not in text

    def test_a_list_under_the_email_key(self):
        text = _trimmed_objects({"email": [{"email": {"message": "SECRET"}}]})
        assert "SECRET" not in text

    @pytest.mark.parametrize(
        "payload",
        [
            {"message": ["SECRET"]},
            {"message": {"html": "SECRET"}},
            {"recipients": {"0": {"email": "SECRET@x.example"}}},
            {"recipients": [{"email": ["SECRET@x.example"]}]},
            {"recipients": [{"email": {"address": "SECRET@x.example"}}]},
            {"a_key_knack_adds_later": "SECRET"},
            {"reply_to_email": "Ann SECRET <ann@x.example>"},
        ],
    )
    def test_an_unexpected_payload(self, payload):
        assert "SECRET" not in _trimmed_objects({"email": payload})

    def test_an_address_in_a_rule_condition(self):
        rule = {
            "action": "email",
            "criteria": [
                {"field": "field_1", "operator": "is", "value": "jane@x.example"}
            ],
            "email": {"message": "m"},
        }
        text = _trimmed_objects({"rules": [rule]})
        assert "jane" not in text
        assert "***@x.example" in text

    def test_an_address_anywhere_keeps_only_its_domain(self):
        view = {"type": "rich_text", "content": "Write to help.desk@x.example today"}
        scenes = trim_metadata({"application": {"scenes": [{"views": [view]}]}})
        content = scenes["application"]["scenes"][0]["views"][0]["content"]
        assert content == "Write to ***@x.example today"

    @pytest.mark.parametrize(
        ("address", "kept"),
        [
            ("jane@corp.example", "***@corp.example"),
            ("jane@corp.example (Jane Doe)", "***@corp.example"),
            ("Jane Doe <jane@corp.example>", "***@corp.example"),
            ("a@x.example, john.smith", "***@x.example"),
            ("a@x.example; b@y.example", "***@x.example, ***@y.example"),
            ("***@corp.example", "***@corp.example"),
            ("not an address", "***"),
            ("", ""),
            ("  ", "  "),
        ],
    )
    def test_an_address_value_keeps_nothing_but_domains(self, address, kept):
        payload = {"from_email": address, "recipients": [{"email": address}, address]}
        email = trim_metadata({"application": {"objects": [{"email": payload}]}})[
            "application"
        ]["objects"][0]["email"]
        assert email == {"from_email": kept, "recipients": [{"email": kept}, kept]}

    @pytest.mark.parametrize(
        "text",
        [
            "x{field_1}field_2",
            "field_{field_1}7",
            "a {field_3.field_4}, b field_5.",
            "xfield_9 field_10x",
            "no references",
        ],
    )
    def test_text_keeps_exactly_the_references_it_made(self, text):
        payload = {"message": text, "from_name": text}
        email = trim_metadata({"application": {"objects": [{"email": payload}]}})[
            "application"
        ]["objects"][0]["email"]
        for trimmed in (email["message"], email["from_name"]):
            assert FIELD_KEY_PATTERN.findall(trimmed) == FIELD_KEY_PATTERN.findall(text)
            assert trimmed.startswith("[trimmed]")

    def test_the_subject_and_recipient_keys_are_kept(self):
        payload = {
            "subject": "Thanks {field_1}",
            "recipients": [
                {"recipient_mode": "to", "recipient_type": "field", "field": "field_2"}
            ],
        }
        assert (
            trim_metadata({"application": {"objects": [{"email": payload}]}})[
                "application"
            ]["objects"][0]["email"]
            == payload
        )


@pytest.mark.parametrize(
    "fixture", ["rules_app_meta.json", "sample_knack_app_meta.json"]
)
def test_trimming_twice_changes_nothing(fixture):
    once = trim_metadata(json.loads((DATA / fixture).read_text()))
    assert trim_metadata(once) == once
    assert trim_metadata(once, objects_only=True) == trim_metadata(
        trim_metadata(once, objects_only=True), objects_only=True
    )


@pytest.mark.parametrize(
    "fixture", ["rules_app_meta.json", "sample_knack_app_meta.json"]
)
@pytest.mark.parametrize("objects_only", [False, True])
def test_the_result_shares_nothing_with_the_input(fixture, objects_only):
    raw = json.loads((DATA / fixture).read_text())
    before = copy.deepcopy(raw)
    trimmed = trim_metadata(raw, objects_only=objects_only)

    def scribble(value):
        if isinstance(value, dict):
            for item in list(value.values()):
                scribble(item)
            value["scribbled"] = True
        elif isinstance(value, list):
            for item in value:
                scribble(item)
            value.append("scribbled")

    scribble(trimmed)
    assert raw == before


def test_counts_can_be_left_out(sample_metadata_dict):
    assert sample_metadata_dict["application"]["counts"]
    with_counts = trim_metadata(sample_metadata_dict)["application"]
    without = trim_metadata(sample_metadata_dict, counts=False)["application"]
    assert with_counts["counts"] == sample_metadata_dict["application"]["counts"]
    assert "counts" not in without
    assert without["objects"] == with_counts["objects"]


def test_a_snapshot_is_ascii_and_loads_through_the_public_loader(tmp_path):
    raw = json.loads((DATA / "schema_cases_meta.json").read_text(encoding="utf-8"))
    names = {f["name"] for o in raw["application"]["objects"] for f in o["fields"]}
    assert "\u00b5-rating m\u00b2" in names

    text = dump_snapshot(trim_metadata(raw))
    assert text.isascii()
    path = tmp_path / "snapshot.json"
    path.write_bytes(text.encode("ascii"))
    loaded = load_app_metadata(file_path=path).application
    assert {f.name for o in loaded.objects for f in o.fields} == names


def test_a_lone_surrogate_does_not_stop_the_dump():
    data = {"application": {"name": json.loads('"\\ud83d"')}}
    assert "\\ud83d" in dump_snapshot(trim_metadata(data))


def test_the_loader_reads_utf8_whatever_the_locale(tmp_path, monkeypatch):
    """A file saved by another tool holds the characters themselves."""
    raw = json.loads((DATA / "schema_cases_meta.json").read_text(encoding="utf-8"))
    path = tmp_path / "saved_elsewhere.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    real_open = Path.open
    encodings = []

    def spy(self, *args, **kwargs):
        if self == path:
            encodings.append(kwargs.get("encoding"))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    load_app_metadata(file_path=path)
    assert encodings == ["utf-8"]


FIXTURES = [
    "sample_knack_app_meta.json",
    "schema_cases_meta.json",
    "rules_app_meta.json",
]


@pytest.fixture(params=FIXTURES)
def any_metadata_dict(request):
    return json.loads((DATA / request.param).read_text())


def test_trimming_changes_no_analysis(any_metadata_dict):
    sample_metadata_dict = any_metadata_dict
    full = KnackAppMetadata(**sample_metadata_dict)
    trimmed = KnackAppMetadata(**trim_metadata(sample_metadata_dict))
    assert _analyses(trimmed) == _analyses(full)
    assert not diff_applications(full.application, trimmed.application)["has_changes"]


def test_a_saved_snapshot_gives_the_same_findings(any_metadata_dict):
    """Sorted keys reorder two outputs and change the content of none."""
    sample_metadata_dict = any_metadata_dict
    full = _analyses(KnackAppMetadata(**sample_metadata_dict))
    saved = _analyses(_round_trip(sample_metadata_dict))

    # Impact analysis and the searches list the same usages; the YAML schema
    # echoes each field's format, whose keys are now sorted.
    for listing in ("impact", "search"):
        assert _unordered(saved.pop(listing)) == _unordered(full.pop(listing))
    assert yaml.safe_load(saved["schema"].pop("yaml")) == yaml.safe_load(
        full["schema"].pop("yaml")
    )
    assert saved == full


class TestObjectsOnly:
    def test_keeps_the_data_model_and_nothing_else(self, sample_metadata_dict):
        application = trim_metadata(sample_metadata_dict, objects_only=True)[
            "application"
        ]
        assert set(application) == {
            "id",
            "name",
            "slug",
            "description",
            "home_scene",
            "objects",
            "account",
            "settings",
        }
        for obj in application["objects"]:
            assert set(obj) <= {*OBJECTS_ONLY_OBJECT_KEYS, "fields"}
            for field in obj["fields"]:
                assert set(field) <= set(OBJECTS_ONLY_FIELD_KEYS)
                if isinstance(field.get("format"), dict):
                    assert not OBJECTS_ONLY_FORMAT_DROPS & set(field["format"])

    def test_typed_values_are_dropped(self, sample_metadata_dict):
        raw = json.dumps(sample_metadata_dict["application"]["objects"])
        text = dump_snapshot(trim_metadata(sample_metadata_dict, objects_only=True))
        for typed in ('"default": "Needs Processors Assigned"', '"blank": "Select..."'):
            assert typed in raw
            assert typed not in text
        # The choices themselves are structure.
        assert "Needs Processors Assigned" in text

    def test_tasks_and_field_rules_are_dropped(self):
        raw = json.loads((DATA / "rules_app_meta.json").read_text())
        assert any(obj.get("tasks") for obj in raw["application"]["objects"])
        text = dump_snapshot(trim_metadata(raw, objects_only=True))
        for gone in ('"tasks"', '"rules"', '"validation"', "TASK_BODY_SECRET", "@"):
            assert gone not in text

    def test_the_data_model_reads_the_same(self, any_metadata_dict):
        full = KnackAppMetadata(**any_metadata_dict).application
        text = dump_snapshot(trim_metadata(any_metadata_dict, objects_only=True))
        model = KnackAppMetadata(**json.loads(text)).application

        def described(app):
            return [
                (
                    obj.key,
                    obj.name,
                    obj.identifier,
                    obj.user,
                    obj.connections,
                    [
                        (
                            f.key,
                            f.name,
                            f.type,
                            f.required,
                            f.unique,
                            f.immutable,
                            f.isSystemField,
                            f.is_read_only,
                            f.target_object,
                            f.has_many,
                            f.is_multi_choice,
                            f.options,
                        )
                        for f in obj.fields
                    ],
                )
                for obj in app.objects
            ]

        assert described(model) == described(full)
        assert model.scenes == []
        assert model.counts == {}
        assert model.settings.get("timezone") == full.settings.get("timezone")

    def test_input_is_not_modified(self, sample_metadata_dict):
        before = copy.deepcopy(sample_metadata_dict)
        trim_metadata(sample_metadata_dict, objects_only=True)
        assert sample_metadata_dict == before

    @pytest.mark.parametrize(
        "objects",
        [
            {"object_1": {"tasks": ["kept by mistake"]}},
            ["x"],
            [{"key": "object_1", "fields": {"field_1": {}}}],
            [{"key": "object_1", "fields": [3]}],
        ],
    )
    def test_refuses_a_shape_it_cannot_trim(self, objects):
        """Passing it through would leave untrimmed content in the file."""
        with pytest.raises(ValueError, match="Cannot keep objects only"):
            trim_metadata({"application": {"objects": objects}}, objects_only=True)

    def test_an_object_without_fields(self):
        data = {"application": {"objects": [{"key": "object_1", "fields": None}]}}
        assert trim_metadata(data, objects_only=True) == {
            "application": {"objects": [{"key": "object_1"}]}
        }


class TestDownloadMetadataTrim:
    @pytest.fixture
    def env(self, tmp_path):
        return {
            "KNACK_CACHE_DIR": str(tmp_path / "cache"),
            "KNACK_APP_ID": "",
            "NO_COLOR": "1",
        }

    @pytest.fixture
    def api(self, monkeypatch, sample_metadata_dict):
        class Response:
            status_code = 200

            def json(self):
                return sample_metadata_dict

            def raise_for_status(self):
                pass

        monkeypatch.setattr("httpx.get", lambda *_, **__: Response())

    def test_trim_writes_a_snapshot(self, env, api, tmp_path, sample_metadata_dict):
        out = tmp_path / "snapshot.json"
        result = runner.invoke(
            cli, ["download-metadata", str(out), "--app-id", "abc", "--trim"], env=env
        )
        assert result.exit_code == 0, result.output
        assert out.read_bytes() == dump_snapshot(
            trim_metadata(sample_metadata_dict)
        ).encode("ascii")
        assert "Objects: 19 | Scenes: 65" in result.stdout
        assert "Contents: trimmed (structure only)" in result.stdout

    @pytest.fixture
    def cwd(self, tmp_path, monkeypatch):
        """An empty working directory, where default filenames land."""
        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.chdir(work)
        return work

    @pytest.mark.parametrize(
        ("flags", "name"),
        [
            ([], "abc_metadata.json"),
            (["--trim"], "abc_snapshot.json"),
            (["--no-counts"], "abc_snapshot.json"),
            (["--objects-only"], "abc_model.json"),
            (["--trim", "--objects-only"], "abc_model.json"),
        ],
    )
    def test_each_kind_has_its_own_default_filename(self, env, api, cwd, flags, name):
        tmp_path = cwd
        result = runner.invoke(
            cli, ["download-metadata", "--app-id", "abc", *flags], env=env
        )
        assert result.exit_code == 0, result.output
        assert [p.name for p in tmp_path.glob("abc_*.json")] == [name]

    def test_a_plain_download_leaves_a_trimmed_file_alone(self, env, api, cwd):
        tmp_path = cwd
        for flags in (["--trim"], []):
            runner.invoke(
                cli, ["download-metadata", "--app-id", "abc", *flags], env=env
            )
        assert "utility_key" not in (tmp_path / "abc_snapshot.json").read_text()
        assert "utility_key" in (tmp_path / "abc_metadata.json").read_text()

    def test_no_counts_implies_trim(self, env, api, tmp_path, sample_metadata_dict):
        out = tmp_path / "snapshot.json"
        result = runner.invoke(
            cli,
            ["download-metadata", str(out), "--app-id", "abc", "--no-counts"],
            env=env,
        )
        assert result.exit_code == 0, result.output
        assert out.read_text() == dump_snapshot(
            trim_metadata(sample_metadata_dict, counts=False)
        )
        assert "no record counts" in result.stdout

    def test_objects_only_implies_trim(self, env, api, tmp_path, sample_metadata_dict):
        out = tmp_path / "model.json"
        result = runner.invoke(
            cli,
            ["download-metadata", str(out), "--app-id", "abc", "--objects-only"],
            env=env,
        )
        assert result.exit_code == 0, result.output
        assert out.read_text() == dump_snapshot(
            trim_metadata(sample_metadata_dict, objects_only=True)
        )
        assert "Objects: 19 | Scenes: 0" in result.stdout
        assert "Contents: objects only" in result.stdout

    def test_without_trim_the_file_is_the_raw_export(
        self, env, api, tmp_path, sample_metadata_dict
    ):
        out = tmp_path / "raw.json"
        result = runner.invoke(
            cli, ["download-metadata", str(out), "--app-id", "abc"], env=env
        )
        assert result.exit_code == 0, result.output
        assert out.read_text() == json.dumps(sample_metadata_dict, indent=2)
        assert "Contents: raw export" in result.stdout

    def test_trim_of_a_malformed_cache_is_one_line(self, env, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        (cache / "abc_app_metadata_209901010000.json").write_text(
            '{"application": null}'
        )
        result = runner.invoke(
            cli,
            [
                "download-metadata",
                str(tmp_path / "o.json"),
                "--app-id",
                "abc",
                "--trim",
            ],
            env=env,
        )
        assert result.exit_code == 1
        assert "Not a Knack metadata export" in result.stderr
        assert "--refresh" in result.stderr
        assert not (tmp_path / "o.json").exists()


def test_is_trimmed(any_metadata_dict):
    """rules_app_meta.json has only the keys a trimmed snapshot has, but still
    holds email bodies."""
    trimmed = trim_metadata(any_metadata_dict)
    assert is_trimmed(KnackAppMetadata(**trimmed).application)
    has_email_text = trimmed["application"] != any_metadata_dict["application"]
    assert is_trimmed(KnackAppMetadata(**any_metadata_dict).application) is (
        not has_email_text
    )
