"""KnackField's classification properties, and that they stay out of dumps."""

from importlib.resources import files

import pytest

import knack_sleuth
from knack_sleuth import (
    COMPUTED_FIELD_TYPES,
    READ_ONLY_FIELD_TYPES,
    KnackAppMetadata,
    KnackField,
    KnackSleuth,
)


def field(**data) -> KnackField:
    return KnackField(**{"key": "field_1", "name": "F", "type": "short_text", **data})


@pytest.mark.parametrize(
    "field_type", ["concatenation", "equation", "count", "sum", "min", "max", "average"]
)
def test_computed_types(field_type):
    assert field(type=field_type).is_computed


@pytest.mark.parametrize(
    "field_type", ["short_text", "connection", "auto_increment", "multiple_choice"]
)
def test_stored_types_are_not_computed(field_type):
    assert not field(type=field_type).is_computed


@pytest.mark.parametrize("field_type", [*COMPUTED_FIELD_TYPES, "auto_increment"])
def test_read_only_types(field_type):
    assert field(type=field_type).is_read_only


@pytest.mark.parametrize("field_type", ["short_text", "connection", "date_time"])
def test_writable_types(field_type):
    assert not field(type=field_type).is_read_only


def test_connection_to_one():
    f = field(
        type="connection",
        relationship={"has": "one", "object": "object_7", "belongs_to": "many"},
    )
    assert f.is_connection
    assert f.target_object == "object_7"
    assert not f.has_many


def test_connection_to_many():
    f = field(
        type="connection",
        relationship={"has": "many", "object": "object_7", "belongs_to": "one"},
    )
    assert f.has_many


def test_a_plain_field_has_no_target():
    f = field()
    assert not f.is_connection
    assert f.target_object is None
    assert not f.has_many
    assert f.options == []


def test_options_of_a_multiple_choice_field():
    f = field(
        type="multiple_choice",
        format={"type": "single", "options": ["b", "a", "c"], "default": "a"},
    )
    assert f.options == ["b", "a", "c"]


@pytest.mark.parametrize("fmt", ["", None, {}, {"options": "a,b"}, {"options": None}])
def test_options_when_the_format_has_none(fmt):
    assert field(type="multiple_choice", format=fmt).options == []


@pytest.mark.parametrize(
    ("layout", "expected"),
    [("multi", True), ("checkboxes", True), ("single", False), ("radios", False)],
)
def test_multi_choice_layouts(layout, expected):
    f = field(type="multiple_choice", format={"type": layout, "options": ["a"]})
    assert f.is_multi_choice is expected


def test_only_a_multiple_choice_field_is_multi_choice():
    assert not field(type="short_text", format={"type": "multi"}).is_multi_choice
    assert not field(type="multiple_choice", format="").is_multi_choice


@pytest.mark.parametrize("layout", [["multi"], {"a": 1}, None, 3])
def test_an_odd_layout_is_not_multi_choice(layout):
    f = field(type="multiple_choice", format={"type": layout})
    assert f.is_multi_choice is False


def test_numeric_choices_are_given_as_text():
    f = field(
        type="multiple_choice", format={"options": [1, "two", 2.5, None, True, {}]}
    )
    assert f.options == ["1", "two", "2.5"]


def test_an_unexpected_has_counts_as_many():
    """The same reading as Connection.relationship_type."""
    f = field(
        type="connection",
        relationship={"has": "several", "object": "object_7", "belongs_to": "one"},
    )
    assert f.has_many


def test_a_relationship_on_another_type_is_not_a_connection():
    f = field(
        type="short_text",
        relationship={"has": "many", "object": "object_7", "belongs_to": "one"},
    )
    assert f.target_object is None
    assert not f.has_many


def test_a_connection_without_a_relationship():
    f = field(type="connection")
    assert f.is_connection
    assert f.target_object is None
    assert not f.has_many


def _formula_fields(metadata: dict) -> int:
    summary = KnackSleuth(KnackAppMetadata(**metadata)).generate_app_summary()
    return summary["data_patterns"]["calculation_complexity"]["total_formula_fields"]


def test_min_and_max_count_as_formulas_in_the_app_summary(sample_metadata_dict):
    """app-summary and is_computed read one list."""
    before = _formula_fields(sample_metadata_dict)
    sample_metadata_dict["application"]["objects"][0]["fields"] += [
        {"key": "field_9001", "name": "Low", "type": "min"},
        {"key": "field_9002", "name": "High", "type": "max"},
    ]
    assert _formula_fields(sample_metadata_dict) == before + 2


def test_the_root_exports_resolve():
    for name in knack_sleuth.__all__:
        assert getattr(knack_sleuth, name) is not None
    assert {"RulesReport", "collect_rules", "diff_applications"} <= set(
        knack_sleuth.__all__
    )


def test_options_are_only_for_multiple_choice():
    assert field(type="short_text", format={"options": ["a"]}).options == []


def test_properties_stay_out_of_serialized_output():
    dumped = field(type="count").model_dump()
    schema = KnackField.model_json_schema()["properties"]
    for name in (
        "is_computed",
        "is_read_only",
        "is_connection",
        "is_multi_choice",
        "target_object",
        "has_many",
        "options",
    ):
        assert name not in dumped
        assert name not in schema


def test_sample_app_classification(sample_metadata_dict):
    """Against real metadata: counts by hand from the fixture's field types."""
    app = KnackAppMetadata(**sample_metadata_dict).application
    fields = [f for obj in app.objects for f in obj.fields]
    assert sum(f.is_connection for f in fields) == 32
    assert sum(f.is_computed for f in fields) == 9  # 6 count + 3 concatenation
    assert all(f.target_object for f in fields if f.is_connection)
    assert all(f.options for f in fields if f.type == "multiple_choice")
    assert {f.type for f in fields if f.is_computed} <= COMPUTED_FIELD_TYPES
    assert sum(f.is_read_only for f in fields) == 11  # plus 2 auto_increment
    not_computed = READ_ONLY_FIELD_TYPES - COMPUTED_FIELD_TYPES
    assert not_computed == {"auto_increment"}


def test_package_ships_a_py_typed_marker():
    assert files(knack_sleuth).joinpath("py.typed").is_file()
