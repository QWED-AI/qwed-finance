"""The GitHub Action reads its data file only from inside the workspace.

`.qwed.yml` excepts action_entrypoint.py from one path rule because
`_safe_resolve` checks the workflow input before it is opened (#133). The
exception covers the whole file, so these tests hold what it relies on: a file
outside the workspace is never opened, and the file gains no other open().
"""

import ast
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parent.parent / "action_entrypoint.py"
_spec = importlib.util.spec_from_file_location("action_file_access", ENTRYPOINT)
action = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(action)

ROWS = "cashflows,rate,llm_npv\n" '"-1000,300,400,400,300",0.1,$108.74\n'

# Python reports every open, by any function, to its audit hooks. A hook cannot
# be removed, so this one records only while a test asks it to.
_opened: list | None = None


def _record_open(event, args):
    if _opened is not None and event == "open" and isinstance(args[0], (str, bytes)):
        _opened.append(os.fsdecode(args[0]))


sys.addaudithook(_record_open)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A workspace with a good file, next to good files it must not reach."""
    root = tmp_path / "workspace"
    for folder in (root / "sub", tmp_path / "workspace-other"):
        folder.mkdir(parents=True)
        (folder / "rows.csv").write_text(ROWS)
    (tmp_path / "outside.csv").write_text(ROWS)
    (tmp_path / "outside.json").write_text("[]")
    monkeypatch.chdir(root)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(root))
    for home in ("HOME", "USERPROFILE"):  # so that ~ is a folder scan() watches
        monkeypatch.setenv(home, str(tmp_path))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
    monkeypatch.setenv("INPUT_FAIL_ON_ERROR", "true")
    monkeypatch.setenv("INPUT_OUTPUT_FORMAT", "text")
    return root


def scan(data_file, monkeypatch):
    """Run a scan; return its exit code and the files it opened, with links
    followed: those in the test's folder, and the one data_file names, wherever
    it is. Other files are left out, as Python opens modules of its own."""
    global _opened
    monkeypatch.setenv("INPUT_DATA_FILE", str(data_file))
    _opened = seen = []
    code = 0
    try:
        action.action_scan_file("scan-npv")
    except SystemExit as stopped:
        code = stopped.code
    finally:
        _opened = None
    here = Path.cwd().resolve().parent
    named = Path(data_file).resolve()
    files = [Path(name).resolve() for name in seen]
    return code, [file for file in files if file == named or here in file.parents]


def assert_scanned(data_file, workspace, monkeypatch, capsys):
    code, opened = scan(data_file, monkeypatch)
    assert code == 0
    assert "All calculations verified!" in capsys.readouterr().out
    assert (workspace / "sub" / "rows.csv").resolve() in opened


def assert_refused(data_file, monkeypatch, capsys):
    code, opened = scan(data_file, monkeypatch)
    assert code == 1
    assert "Path traversal detected" in capsys.readouterr().out
    assert opened == []


@pytest.mark.parametrize("path", ["sub/rows.csv", "./sub/../sub/rows.csv"])
def test_a_file_in_the_workspace_is_scanned(path, workspace, monkeypatch, capsys):
    assert_scanned(path, workspace, monkeypatch, capsys)


def test_an_absolute_path_in_the_workspace_is_scanned(workspace, monkeypatch, capsys):
    assert_scanned(workspace / "sub" / "rows.csv", workspace, monkeypatch, capsys)


@pytest.mark.parametrize(
    "path",
    [
        "../outside.csv",
        "../outside.json",
        "sub/../../outside.csv",
        "./.././outside.csv",
        "../workspace-other/rows.csv",  # its name starts with the workspace's
        "..",
    ],
)
def test_a_path_that_leaves_the_workspace_is_refused(
    path, workspace, monkeypatch, capsys
):
    assert_refused(path, monkeypatch, capsys)


@pytest.mark.parametrize(
    "name",
    ["outside.csv", "workspace-other/rows.csv", "workspace/../outside.csv"],
)
def test_an_absolute_path_outside_is_refused(name, workspace, monkeypatch, capsys):
    assert_refused(f"{workspace.parent}/{name}", monkeypatch, capsys)


@pytest.mark.parametrize(
    "target, path",
    [("outside.csv", "link"), ("workspace-other", "link/rows.csv")],
)
@pytest.mark.parametrize("absolute", [False, True])
def test_a_link_that_leaves_the_workspace_is_refused(
    target, path, absolute, workspace, monkeypatch, capsys
):
    target = workspace.parent / target
    try:
        os.symlink(target, workspace / "link", target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("this system does not let the user make links")
    if absolute:
        path = workspace / path
    assert_refused(path, monkeypatch, capsys)


@pytest.mark.parametrize(
    "path",
    [
        "",
        " ../outside.csv",
        "../outside.csv ",
        "\t../outside.csv",
        "../outside.csv\n",
        "..\\outside.csv",
        "../OUTSIDE.CSV",
        "\uff0e\uff0e/outside.csv",  # full-width dots
        "..\u2215outside.csv",  # a slash look-alike
        "\u200b../outside.csv",  # a zero-width space first
        "%2e%2e/outside.csv",
        "....//outside.csv",
        "~/outside.csv",
        "file://{parent}/outside.csv",
    ],
)
def test_an_odd_spelling_does_not_leave_the_workspace(path, workspace, monkeypatch):
    """Some are refused and some are names that do not exist in the workspace."""
    code, opened = scan(path.format(parent=workspace.parent.as_posix()), monkeypatch)
    assert code == 1
    assert [file for file in opened if workspace.resolve() not in file.parents] == []


def test_a_file_far_outside_the_workspace_is_refused(workspace, monkeypatch, capsys):
    """Its folder is not the test's, so this holds that scan() still sees it."""
    assert_refused("../" * 300 + "outside.csv", monkeypatch, capsys)


@pytest.mark.parametrize("value", [None, ""])
def test_without_github_workspace_the_current_folder_is_the_limit(
    value, workspace, monkeypatch, capsys
):
    if value is None:
        monkeypatch.delenv("GITHUB_WORKSPACE")
    else:
        monkeypatch.setenv("GITHUB_WORKSPACE", value)
    assert_scanned("sub/rows.csv", workspace, monkeypatch, capsys)
    assert_refused("../outside.csv", monkeypatch, capsys)


def _calls(tree, name):
    """Calls to `name`, also as a method or through a module (io.open)."""
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and ast.unparse(node.func).rpartition(".")[2] == name
    ]


def test_the_action_has_no_other_open():
    """A new open() needs its own review: the exception would hide it."""
    tree = ast.parse(ENTRYPOINT.read_text(encoding="utf-8"))
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    opened = sorted(
        (name, ast.unparse(call.args[0] if call.args else call.func))
        for name, function in functions.items()
        for call in _calls(function, "open")
    )
    assert opened == [
        ("_csv_record_lines", "path"),
        ("action_scan_file", "data_file"),
        ("action_scan_file", "sarif_path"),
        ("set_output", "github_output"),
    ]
    assert len(_calls(tree, "open")) == len(opened)

    # The two reads get data_file, and its last value is the checked path.
    readers = _calls(tree, "_csv_record_lines")
    assert [ast.unparse(call.args[0]) for call in readers] == ["data_file"]
    values = [
        ast.unparse(node.value)
        for node in ast.walk(functions["action_scan_file"])
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "data_file"
    ]
    assert values == ["os.getenv('INPUT_DATA_FILE', '')", "_safe_resolve(data_file)"]
