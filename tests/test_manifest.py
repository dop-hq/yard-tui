from pathlib import Path

import pytest

from yard_tui.manifest import ManifestError, find_manifest, parse_manifest

BASE = Path("/tmp")


def minimal(**view):
    v = {"title": "Tasks", "source": {"command": ["tool", "list"]}, "columns": ["id"]}
    v.update(view)
    return {"views": [v]}


def test_the_demo_manifest_loads(demo):
    assert [v.title for v in demo.views] == ["Tasks", "Runs"]
    tasks = demo.views[0]
    assert tasks.detail and tasks.detail.format == "markdown"
    assert [a.key for a in tasks.actions] == ["b", "v", "d", "c", "g"]
    assert (tasks.enter, tasks.actions[4].goto, tasks.actions[4].goto_filter) == ("v", "2", "task:={id}")
    assert tasks.actions[1].show == "markdown"
    assert tasks.actions[2].preview == ("./demo.py", "plan", "{id}") and tasks.actions[2].confirm == "yes"
    assert demo.views[1].source.kind == "glob"
    assert demo.views[1].id_field == "run"


def test_defaults():
    m = parse_manifest(minimal(), BASE)
    assert m.agent == ("claude",)
    assert m.views[0].key == "1"
    assert m.views[0].id_field == "id"


@pytest.mark.parametrize(
    ("view", "message"),
    [
        ({"source": {"command": ["a"], "glob": "*.json"}}, "exactly one of 'command', 'stream' or 'glob'"),
        ({"columns": []}, "columns"),
        ({"key": "x"}, "one digit"),
        ({"source": {"command": "tool list"}}, "list of strings"),
        ({"actions": [{"key": "q", "label": "Quit?", "run": ["a"]}]}, "yard-tui's own keys"),
        ({"actions": [{"key": "a", "label": "A", "run": ["a"], "chat": "hi"}]}, "exactly one of 'run'"),
        ({"actions": [{"key": "a", "label": "A", "run": ["a"], "confirm": "maybe"}]}, "confirm"),
        ({"actions": [{"key": "a", "label": "A", "run": ["a"], "show": "html"}]}, "show"),
        ({"actions": [{"key": "a", "label": "A", "chat": "hi", "show": True}]}, "only a 'run' action"),
        ({"actions": [{"key": "a", "label": "A", "chat": "hi", "preview": ["p"]}]}, "only a 'run' action is previewed"),
        ({"actions": [{"key": "a", "label": "A", "run": ["a"], "preview": "p {id}"}]}, "list of strings"),
        ({"actions": [{"key": "a", "label": "A", "run": ["a"]}, {"key": "a", "label": "B", "run": ["b"]}]}, "used twice"),
    ],
)
def test_a_wrong_manifest_names_the_place_and_the_fix(view, message):
    with pytest.raises(ManifestError, match=message):
        parse_manifest(minimal(**view), BASE)


def test_a_global_action_cannot_use_row_placeholders():
    data = minimal()
    data["actions"] = [{"key": "a", "label": "All", "run": ["tool", "{id}"]}]
    with pytest.raises(ManifestError, match="has no row"):
        parse_manifest(data, BASE)


def test_confirm_true_means_yes():
    m = parse_manifest(minimal(actions=[{"key": "a", "label": "A", "run": ["a"], "confirm": True}]), BASE)
    assert m.views[0].actions[0].confirm == "yes"


def test_find_manifest_prefers_the_flag_and_says_what_it_tried(tmp_path, monkeypatch):
    monkeypatch.delenv("YARD_TUI_MANIFEST", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    with pytest.raises(ManifestError, match="tried"):
        find_manifest(None, cwd=tmp_path)
    (tmp_path / "yard-tui.toml").write_text("")
    assert find_manifest(None, cwd=tmp_path) == (tmp_path / "yard-tui.toml").resolve()


def test_a_misspelled_key_is_refused_with_the_likely_one():
    data = minimal(actions=[{"key": "d", "label": "Delete", "run": ["rm"], "confrim": "typed"}])
    with pytest.raises(ManifestError, match="unknown key 'confrim' \\(did you mean 'confirm'\\?\\)"):
        parse_manifest(data, BASE)
    with pytest.raises(ManifestError, match="unknown key 'colums'"):
        parse_manifest({"views": [{"title": "T", "source": {"command": ["a"]}, "colums": ["id"]}]}, BASE)
    with pytest.raises(ManifestError, match="unknown key 'view'"):
        parse_manifest({**minimal(), "view": []}, BASE)


def test_cwd_must_be_a_directory():
    with pytest.raises(ManifestError, match="is not a directory"):
        parse_manifest({**minimal(), "yard-tui": {"cwd": "no/such/dir"}}, BASE)


@pytest.mark.parametrize("key", [" ", "\n", ""])
def test_an_action_key_must_be_a_visible_character(key):
    with pytest.raises(ManifestError):
        parse_manifest(minimal(actions=[{"key": key, "label": "A", "run": ["a"]}]), BASE)


def test_an_empty_glob_is_refused():
    with pytest.raises(ManifestError, match="give a pattern"):
        parse_manifest(minimal(source={"glob": " "}), BASE)


def test_errors_from_a_file_name_the_file(tmp_path):
    from yard_tui.manifest import load_manifest

    path = tmp_path / "yard-tui.toml"
    path.write_text('[[views]]\ntitle = "T"\nsource = { command = ["a"] }\ncolums = ["id"]\n')
    with pytest.raises(ManifestError, match=f"^{path}: "):
        load_manifest(path)
