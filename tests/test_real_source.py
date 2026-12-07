"""The real source/ against the preset files on disk (read only), and the CLI on the fixture."""

import subprocess

import pytest

from presetgen import build, cli
from presetgen.resolve import resolve_all
from presetgen.source import load_source

from conftest import REPO
from fixture_project import make_project

def test_real_source_matches_the_presets_on_disk(bundles):
    """The committed presets are what the committed source generates (no drift, no stale build)."""
    if not (REPO / "source" / "presetgen.yaml").exists():
        pytest.skip("no source/")
    source = load_source(REPO)
    generated = build.generate(source, resolve_all(source), ("prusaslicer",))
    found = {}
    for g in generated:
        path = REPO / g.rel
        if not path.exists():
            if not g.local:  # a machine-local preset is not committed: `build` writes it
                found[g.rel] = "missing"
        elif diffs := build.differences(source, g):
            found[g.rel] = [(d.key, d.a, d.b) for d in diffs]
    assert found == {}
    assert generated


def test_machine_local_outputs_are_git_ignored(bundles):
    """A preset that names this checkout's location differs per machine, so git must not track it."""
    if not (REPO / ".git").exists() or not (REPO / "source" / "presetgen.yaml").exists():
        pytest.skip("not a git checkout with source/")
    source = load_source(REPO)
    local = [g.rel for g in build.generate(source, resolve_all(source)) if g.local] + [build.LOCAL_MANIFEST]
    tracked = subprocess.run(["git", "ls-files", "--", *local], cwd=REPO, capture_output=True, text=True, check=True)
    assert tracked.stdout.splitlines() == []
    for rel in local:
        assert subprocess.run(["git", "check-ignore", "-q", "--", rel], cwd=REPO).returncode == 0, rel


def test_cli_diff_explain_and_build_out(tmp_path, capsys):
    root = make_project(tmp_path)
    assert cli.main(["--root", str(root), "diff"]) == 1  # nothing on disk yet
    assert "ps/filament/Child @P.ini: missing on disk" in capsys.readouterr().out
    assert cli.main(["--root", str(root), "build", "--out", str(root)]) == 0  # stage straight into place
    assert cli.main(["--root", str(root), "diff"]) == 0
    assert "6 outputs compared, 0 differ" in capsys.readouterr().out

    assert cli.main(["--root", str(root), "explain", "Child @P", "temperature"]) == 0
    out = capsys.readouterr().out
    assert "temperature = 225\n      from source/filaments/a.yaml: Child.printers.p.variants.0.4\n" in out
    assert "      over source/filaments/a.yaml: Root: 210\n" in out

    assert cli.main(["--root", str(root), "explain", "Nope"]) == 2
    assert "no output named 'Nope'" in capsys.readouterr().err

    assert cli.main(["--root", str(root), "status"]) == 0
    assert "Child @P" in capsys.readouterr().out
