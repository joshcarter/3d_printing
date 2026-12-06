"""Run the real PrusaSlicer CLI in a scratch data dir (never the live one).

The command comes from $PRESETGEN_PRUSASLICER (a shell command line), else the
Flatpak binary called directly (the Flatpak's default entrypoint backgrounds the
slicer and returns early), else `prusa-slicer` on PATH. The Flatpak sandbox cannot
see /tmp, so every file the slicer touches lives under the repo's `.cache/`.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from presetgen import ini

FLATPAK_APP = "com.prusa3d.PrusaSlicer"
REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / ".cache"


class SlicerError(RuntimeError):
    pass


@cache
def prusaslicer_command() -> tuple[str, ...] | None:
    """The argv prefix that runs PrusaSlicer's CLI, or None if there is none."""
    env = os.environ.get("PRESETGEN_PRUSASLICER")
    if env:
        return tuple(shlex.split(env))
    if shutil.which("flatpak"):
        probe = subprocess.run(["flatpak", "info", FLATPAK_APP], capture_output=True)
        if probe.returncode == 0:
            return ("flatpak", "run", "--command=prusa-slicer", FLATPAK_APP)
    exe = shutil.which("prusa-slicer")
    return (exe,) if exe else None


def load_and_save(ini_texts: list[str], scratch_root: Path = CACHE_DIR / "slicer") -> str:
    """`--load` each text in order (later wins), `--save` the result; return the saved text.

    The saved file holds every FullPrintConfig key (defaults filled in) plus any
    preset-only keys that were loaded, in PrusaSlicer's canonical serialisation.
    Safe to call from several threads (each call has its own scratch dir).
    """
    cmd = prusaslicer_command()
    if cmd is None:
        raise SlicerError("PrusaSlicer CLI not found (set PRESETGEN_PRUSASLICER)")
    scratch_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch_root) as tmp:
        work = Path(tmp)
        datadir = work / "datadir"
        datadir.mkdir()
        args = [*cmd, "--datadir", str(datadir)]
        for i, text in enumerate(ini_texts):
            path = work / f"in{i}.ini"
            path.write_text(text)
            args += ["--load", str(path)]
        out = work / "out.ini"
        args += ["--save", str(out)]
        # A config with post_process makes the CLI ask "Continue(Y/N)?" on stdin. Saying yes
        # is safe: scripts only run on G-code export, and this never exports.
        proc = subprocess.run(args, input="Y\n", capture_output=True, text=True, timeout=120)
        # The exit code is unreliable in 2.9.x: judge by the output file and stderr.
        if not out.exists():
            raise SlicerError(
                f"PrusaSlicer wrote no output (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return out.read_text()


@dataclass
class CanonicalCheck:
    compared: list[str]  # keys PrusaSlicer echoed back
    not_echoed: list[str]  # keys of ours missing from PrusaSlicer's output
    mismatches: dict[str, tuple[str, str]]  # key -> (ours, PrusaSlicer's)


def canonical_check(ini_text: str) -> CanonicalCheck:
    """Load `ini_text` into PrusaSlicer, save it back, and compare every key it echoes.

    A file without nozzle_diameter (any print preset) gets `nozzle_diameter = 0.4`
    added: 2.9.7's normalize_fdm() reads it when wipe_tower_extruder or
    bed_temperature_extruder is present and segfaults when it is missing.
    """
    ours = ini.read_ini(ini_text)[""]
    if "nozzle_diameter" not in ours:
        ini_text += "nozzle_diameter = 0.4\n"
    theirs = ini.read_ini(load_and_save([ini_text]))[""]
    return CanonicalCheck(
        compared=[k for k in ours if k in theirs],
        not_echoed=[k for k in ours if k not in theirs],
        mismatches={k: (v, theirs[k]) for k, v in ours.items() if k in theirs and theirs[k] != v},
    )
