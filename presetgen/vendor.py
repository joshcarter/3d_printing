"""Resolve PrusaSlicer system presets from vendor bundles (e.g. vendor/PrusaResearch.ini).

Mirrors PresetBundle::load_configbundle and flatten_configbundle_hierarchy:

- sections are `[filament:Name]`, `[print:Name]`, `[printer:Name]`; names `*like_this*`
  are abstract and only serve as parents;
- `inherits = A; B` merges parents in order (a later parent wins over an earlier one,
  the section's own keys win over both);
- a preset is found by its name, else through the `renamed_from` lists of the
  presets (when a section has neither `alias` nor `renamed_from`, PrusaSlicer adds
  its name with the '@' removed, e.g. "Generic PLA @MINI" -> "Generic PLA MINI");
- filaments of a templates bundle (`templates_profile = 1`) are shown with
  " @Template" appended; `inherits` inside the bundle uses the bare section names.

History: `find_history_bundles` collects older versions of a bundle (the owner's
snapshots, Prusa's published profile repositories). Old bundles may predate keys or
syntax, so they are resolved with `tolerant=True`: a value that does not parse with
the current schema, or a parent that does not exist, is skipped instead of being an
error. The normal build never uses that mode.

Not mirrored: PrusaSlicer merges `custom_parameters_*` JSON values along the chain
instead of replacing them; no bundle in use sets those keys.

The resolved values are the schema defaults for the kind overlaid with the
flattened section, keeping only keys a user preset of that kind holds, minus
`inherits` (a generated preset sets its own). printer_model and printer_variant
stay: a user printer preset derived from a system printer carries them too.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from presetgen import codec, ini
from presetgen.codec import Value
from presetgen.presetfile import effective_config
from presetgen.schema import KINDS, Schema, load_schema

TEMPLATE_SUFFIX = " @Template"


class UnknownPresetError(LookupError):
    pass


@dataclass
class VendorBundle:
    path: Path
    vendor_id: str  # file stem, e.g. "PrusaResearch"
    version: str  # [vendor] config_version
    templates: bool  # a templates bundle: filament names get TEMPLATE_SUFFIX
    sections: dict[tuple[str, str], dict[str, str]]  # (kind, section name) -> raw keys
    _flat: dict[tuple[str, str, bool], dict[str, str]] = field(default_factory=dict, repr=False)

    def public_name(self, kind: str, section: str) -> str:
        return section + TEMPLATE_SUFFIX if self.templates and kind == "filament" else section

    def flattened(self, kind: str, section: str, _chain: tuple[str, ...] = (),
                  tolerant: bool = False) -> dict[str, str]:
        """Raw keys of a section with its `inherits` chain applied (`inherits` itself removed).

        tolerant: an unknown parent or a cycle is skipped instead of raising (old bundles)."""
        if (kind, section, tolerant) in self._flat:
            return self._flat[(kind, section, tolerant)]
        if section in _chain:
            if tolerant:
                return {}
            raise ValueError(f"{self.path}: cyclic inherits: {' -> '.join(_chain + (section,))}")
        own = self.sections[(kind, section)]
        out: dict[str, str] = {}
        for parent in codec.unescape_strings(own.get("inherits", "")):
            if (kind, parent) not in self.sections:
                if tolerant:
                    continue
                raise UnknownPresetError(f"{self.path}: [{kind}:{section}] inherits unknown {kind} preset {parent!r}")
            out.update(self.flattened(kind, parent, _chain + (section,), tolerant))
        out.update(own)
        out.pop("inherits", None)
        self._flat[(kind, section, tolerant)] = out
        return out


def load_bundle(path: Path, vendor_id: str | None = None) -> VendorBundle:
    """Parse a vendor bundle. Malformed INI is an error; other section kinds are ignored.

    The vendor id is the file stem unless given (history files are named by version)."""
    path = Path(path)
    raw = ini.read_ini(path.read_text(), str(path))
    vendor = raw.get("vendor", {})
    sections = {}
    for section, keys in raw.items():
        kind, sep, name = section.partition(":")
        if sep and kind in KINDS:
            sections[(kind, name)] = keys
    return VendorBundle(
        path, vendor_id or path.stem, vendor.get("config_version", ""), vendor.get("templates_profile") == "1",
        sections,
    )


@dataclass(frozen=True)
class SystemPreset:
    kind: str
    name: str  # current name
    values: dict[str, Value]
    vendor_id: str
    bundle_version: str
    # Keys the bundle sets for this preset (after `inherits`), as opposed to built-in defaults.
    keys: frozenset[str] = frozenset()


class SystemPresets:
    """The system presets of one or more vendor bundles, looked up by current or former name."""

    def __init__(self, bundles: list[VendorBundle], schema: Schema | None = None):
        self.bundles = bundles
        self.schema = schema or load_schema()
        # (kind, public name) -> (bundle, section name); abstract sections are not presets.
        self._presets: dict[tuple[str, str], tuple[VendorBundle, str]] = {}
        for b in bundles:
            for kind, section in b.sections:
                if not section.startswith("*"):
                    self._presets.setdefault((kind, b.public_name(kind, section)), (b, section))
        # PresetCollection::update_map_system_profile_renamed: presets in name order, first claim wins.
        self._renamed: dict[tuple[str, str], str] = {}
        for kind, name in sorted(self._presets):
            for old in self._renamed_from(kind, name):
                self._renamed.setdefault((kind, old), name)

    def _renamed_from(self, kind: str, name: str) -> list[str]:
        b, section = self._presets[(kind, name)]
        own = b.sections[(kind, section)]
        if "renamed_from" in own:
            return codec.unescape_strings(own["renamed_from"])
        at = name.find("@")
        if "alias" in own or at < 0:
            return []
        return [name[:at] + name[at + 1:]]

    def names(self, kind: str) -> list[str]:
        return sorted(n for k, n in self._presets if k == kind)

    def canonical_name(self, kind: str, name: str) -> str:
        """The current name of a system preset given its current or a former name."""
        if (kind, name) in self._presets:
            return name
        if (kind, name) in self._renamed:
            return self._renamed[(kind, name)]
        bundles = ", ".join(str(b.path) for b in self.bundles)
        raise UnknownPresetError(f"no {kind} system preset named {name!r} (current or former) in {bundles}")

    def renamed_from(self, kind: str, name: str) -> list[str]:
        """Former names of a system preset (its current name given)."""
        return self._renamed_from(kind, self.canonical_name(kind, name))

    def resolve(self, kind: str, name: str, tolerant: bool = False) -> SystemPreset:
        """Values of a system preset as PrusaSlicer holds them (bundle keys over defaults).

        tolerant (for old bundles only): a value that does not parse with the current
        schema, or an unknown parent, is skipped instead of being an error."""
        canonical = self.canonical_name(kind, name)
        b, section = self._presets[(kind, canonical)]
        values = {}
        for key, s in b.flattened(kind, section, tolerant=tolerant).items():
            if self.schema.has(kind, key):
                try:
                    values[key] = codec.parse_value(self.schema.option(key), s)
                except codec.CodecError as e:
                    if tolerant:
                        continue
                    raise codec.CodecError(f"{b.path}: [{kind}:{section}]: {e}") from None
        keys = frozenset(values) - {"inherits"}
        values = effective_config(kind, values, self.schema)
        del values["inherits"]
        return SystemPreset(kind, canonical, values, b.vendor_id, b.version, keys)


@cache
def _system_presets(bundle_paths: tuple[Path, ...], _stamps: tuple) -> SystemPresets:
    return SystemPresets([load_bundle(p) for p in bundle_paths])


def system_presets(bundle_paths: tuple[Path, ...]) -> SystemPresets:
    """Parsed bundles, cached per set of paths (parsed again when a file changes)."""
    stamps = tuple((s.st_mtime_ns, s.st_size) if (s := _stat(p)) else None for p in bundle_paths)
    return _system_presets(bundle_paths, stamps)


def _stat(path: Path) -> os.stat_result | None:
    try:
        return os.stat(path)
    except OSError:
        return None


def resolve_system_preset(bundle_paths: list[Path], kind: str, name: str, tolerant: bool = False) -> SystemPreset:
    """Resolve `name` (current or former) across the given bundles; tolerant as in SystemPresets.resolve
    (for old bundles; the build never sets it)."""
    return system_presets(tuple(Path(p).resolve() for p in bundle_paths)).resolve(kind, name, tolerant)


# --- history -----------------------------------------------------------------------

_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([A-Za-z]*)(\d*))?")


def version_key(version: str) -> tuple:
    """Sort key for a config_version: "1.2.0-alpha1" < "1.2.0-beta0" < "1.2.0-rc" < "1.2.0".

    An unparsable version sorts first."""
    m = _VERSION.fullmatch(version.strip())
    if not m:
        return (-1,)
    major, minor, patch, pre, num = m.groups()
    release = (1, "", 0) if pre is None else (0, pre.lower(), int(num or 0))
    return (int(major), int(minor), int(patch), *release)


def history_vendor_id(path: Path) -> str:
    """Vendor id of a history file: `PrusaResearch.ini` -> PrusaResearch, and a file named
    by version, `PrusaResearch/2.5.16.ini` -> PrusaResearch."""
    path = Path(path)
    return path.parent.name if path.stem[:1].isdigit() else path.stem


def find_history_bundles(paths: list[Path], vendor_ids: set[str]) -> list[Path]:
    """Bundle files of the given vendors under paths (files, or directories searched
    recursively, skipping .git): `<Vendor>.ini` and `<Vendor>/<version>.ini`."""
    found: list[Path] = []
    for root in paths:
        root = Path(root)
        if root.is_file():
            found.append(root)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d != ".git")
            for name in sorted(filenames):
                p = Path(dirpath) / name
                if p.suffix == ".ini" and history_vendor_id(p) in vendor_ids and \
                        (p.stem in vendor_ids or p.parent.name in vendor_ids):
                    found.append(p)
    return found
