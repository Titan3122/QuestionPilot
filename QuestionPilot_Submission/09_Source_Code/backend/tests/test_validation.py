import pytest

from common.errors import ApiError
from common.validation import EMAIL_RE, validate

SPEC = {"name": {"required": True, "min": 2, "max": 5}, "age": {"type": "int", "min": 1, "max": 120}, "tags": {"type": "list", "max": 2, "items": {"enum": ["a", "b"]}},
        "email": {"pattern": EMAIL_RE}, "on": {"type": "bool"}, "x": {"type": "int", "nullable": True}}


def test_valid_body_is_trimmed():
    assert validate({"name": "  Bob "}, SPEC) == {"name": "Bob"}


@pytest.mark.parametrize("body,fragment", [
    ({}, "'name' is required"), ({"name": "B"}, "at least 2"), ({"name": "Bobbyx"}, "at most 5"),
    ({"name": "Bob", "age": "3"}, "must be of type int"), ({"name": "Bob", "age": True}, "must be a int"),
    ({"name": "Bob", "age": 0}, "at least 1"), ({"name": "Bob", "age": 121}, "at most 120"),
    ({"name": "Bob", "tags": ["c"]}, "must be one of"), ({"name": "Bob", "tags": ["a", "a", "b"]}, "at most 2"),
    ({"name": "Bob", "email": "not-an-email"}, "invalid format"), ({"name": "Bob", "zzz": 1}, "Unknown field"),
    ("text", "JSON object"),
])
def test_invalid_bodies_are_rejected_with_400(body, fragment):
    with pytest.raises(ApiError) as e:
        validate(body, SPEC)
    assert e.value.status == 400 and e.value.code == "VALIDATION_ERROR" and fragment in e.value.message


def test_nullable_field_accepts_null():
    assert validate({"name": "Bob", "x": None}, SPEC)["x"] is None


def test_non_nullable_null_is_treated_as_missing():
    assert "age" not in validate({"name": "Bob", "age": None}, SPEC)
