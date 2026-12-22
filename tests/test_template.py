import pytest

from yard_tui.template import TemplateError, fill_argv, fill_text, lookup, show_argv


def test_a_value_with_spaces_and_shell_characters_stays_one_argument():
    row = {"id": "T-1; rm -rf ~", "title": "a 'quoted' $title"}
    argv = fill_argv(["tool", "show", "{id}", "--title={title}"], row)
    assert argv == ["tool", "show", "T-1; rm -rf ~", "--title=a 'quoted' $title"]


def test_a_missing_field_is_an_error_not_an_empty_argument():
    with pytest.raises(TemplateError, match="no field 'lane'"):
        fill_argv(["tool", "{lane}"], {"id": "T-1"})


def test_double_braces_are_literal():
    assert fill_text("{{id}} is {id}", {"id": 7}) == "{id} is 7"


def test_dotted_lookup_reaches_nested_fields_and_list_items():
    row = {"run": {"lanes": [{"name": "a"}]}}
    assert lookup(row, "run.lanes.0.name") == "a"
    assert lookup(row, "run.lanes.3.name") is None


def test_the_shown_command_quotes_like_a_shell():
    assert show_argv(["echo", "a b"]) == "echo 'a b'"
