"""Build `schema/prusaslicer.json` from PrusaSlicer's source and its CLI.

- Key sets per preset kind: the `s_Preset_*_options` lists in Preset.cpp, the
  extruder (nozzle) option keys in PrintConfig.cpp, and the UI-only keys that
  PresetBundle's constructor adds to the default presets (EXTRA_KIND_KEYS).
- Types, nullability and enum names: `this->add("key", coType)` / `add_nullable`
  blocks in PrintConfig.cpp, the two loops that generate the machine limits and the
  filament_* overrides, and the `s_keys_map_<Enum>` tables.
- Defaults: what the real CLI writes for an otherwise empty config (`--save`), which
  covers every FullPrintConfig key. Keys only presets carry are absent from that dump;
  their default comes from the C++ `set_default_value(...)`, evaluated here. Nullable
  options default to nil (PresetBundle nulls them in the default filament preset).

The C++ evaluator also runs over the keys the CLI echoes and the two are compared,
so a mis-evaluation shows up in the harvest report.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from presetgen import codec, ini, slicer_cli
from presetgen.schema import KINDS, OptionDef, schema_from_json

# Keys PresetBundle::PresetBundle() creates on the default presets because they have no
# counterpart in the static print config classes (src/libslic3r/PresetBundle.cpp).
EXTRA_KIND_KEYS = {
    "print": ["print_settings_id", "compatible_printers_condition", "inherits"],
    "filament": ["filament_settings_id", "compatible_printers_condition", "inherits"],
    "printer": [
        "printer_settings_id", "printer_vendor", "printer_model", "printer_variant", "thumbnails",
        "host_type", "print_host", "printhost_apikey", "printhost_cafile",
        "default_print_profile", "default_filament_profile", "inherits",
    ],
}

# Newest GUI-saved preset of each kind in the repo; its key set must equal the schema's
# when it was saved by the same PrusaSlicer version.
REFERENCE_FILES = {
    "filament": "prusaslicer_settings/filament/PLA Pro @XL.ini",
    "print": "prusaslicer_settings/print/Normal @Mk3 0.4mm.ini",
    "printer": "prusaslicer_settings/printer/Voron 0.6mm.ini",
}

DEFAULT_TAG = "version_2.9.7"

_NUMBER = r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?"
_STRING = r'"(?:\\.|[^"\\])*"'


@dataclass
class CppOption:
    type: str
    nullable: bool
    default: str | None = None  # `ConfigOptionX(...)` text, None if the block sets no default
    enum: str | None = None  # C++ enum type name for coEnum(s)
    has_block: bool = True  # False for loop-generated keys (no literal definition block)


@dataclass
class Harvest:
    data: dict  # the JSON document
    report: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # things a human must look at


def git_show(source: Path, tag: str, path: str) -> str:
    return subprocess.run(
        ["git", "-c", "gc.auto=0", "-C", str(source), "show", f"{tag}:{path}"],
        check=True, capture_output=True, text=True,
    ).stdout


def strip_cpp_comments(text: str) -> str:
    """Remove /* */ and // comments, leaving string literals alone."""
    pattern = re.compile(_STRING + r"|/\*.*?\*/|//[^\n]*", re.S)
    return pattern.sub(lambda m: m.group(0) if m.group(0).startswith('"') else " ", text)


def string_list(cpp: str, name: str) -> list[str]:
    """String literals of the brace initialiser that follows `name` (e.g. a static vector)."""
    m = re.search(re.escape(name) + r"\s*(?:=\s*)?\{(.*?)\};", cpp, re.S)
    if not m:
        raise ValueError(f"cannot find the list {name}")
    return re.findall(r'"([^"]*)"', m.group(1))


def enum_maps(cpp: str) -> dict[str, dict[str, str]]:
    """{EnumType: {C++ enumerator: serialised name}} from the s_keys_map_* tables."""
    maps = {}
    for m in re.finditer(r"s_keys_map_(\w+)\s*=?\s*\{(.*?)\};", cpp, re.S):
        pairs = re.findall(r'\{\s*"([^"]+)"\s*,\s*([^}]+?)\s*\}', m.group(2))
        maps[m.group(1)] = {re.sub(r"^int\(|\)$", "", ident).split("::")[-1]: name for name, ident in pairs}
    return maps


def cpp_options(cpp: str) -> dict[str, CppOption]:
    """Every option PrintConfig.cpp defines, first definition wins (FFF precedes SLA)."""
    out: dict[str, CppOption] = {}
    starts = list(re.finditer(r'this->add(_nullable)?\("([A-Za-z0-9_]+)",\s*(co[A-Za-z0-9]+)\)', cpp))
    for i, m in enumerate(starts):
        body = cpp[m.end(): starts[i + 1].start() if i + 1 < len(starts) else len(cpp)]
        opt = CppOption(m.group(3), bool(m.group(1)))
        d = re.search(r"set_default_value\(new (ConfigOption[A-Za-z]*)(?:<(\w+)>)?\s*([({])", body)
        if d:
            opt.default = d.group(1) + d.group(3) + _balanced(body, d.end() - 1) + {"(": ")", "{": "}"}[d.group(3)]
        e = re.search(r"set_enum<(\w+)>", body)
        opt.enum = e.group(1) if e else (d.group(2) if d else None)
        out.setdefault(m.group(2), opt)

    for kind in ("feedrate", "acceleration", "jerk"):
        if f'"machine_max_{kind}_" + axis.name, coFloats' not in cpp:
            raise ValueError(f"machine_max_{kind}_* loop not found; update the harvester")
        for axis in "xyze":
            out[f"machine_max_{kind}_{axis}"] = CppOption("coFloats", False, has_block=False)
    # for (const char *opt_key : { ... }) { ... add_nullable(std::string("filament_") + opt_key, T) ...
    loops = list(re.finditer(
        r'for \(const char \*opt_key : \{(.*?)\}\)\s*\{(.*?)add_nullable\(std::string\("filament_"\) \+ opt_key, ([^)]*)\)',
        cpp, re.S,
    ))
    if len(loops) != 2:
        raise ValueError(f"expected 2 filament override loops, found {len(loops)}; update the harvester")
    for m in loops:
        for base in re.findall(r'"([^"]*)"', m.group(1)):
            typ = out[base].type if m.group(3).strip() == "it_opt->second.type" else m.group(3).strip()
            out["filament_" + base] = CppOption(typ, True, has_block=False)
    return out


def _balanced(text: str, start: int) -> str:
    """Contents of the bracket opened at text[start], skipping string literals."""
    close = {"(": ")", "{": "}"}
    stack: list[str] = []
    i = start
    while i < len(text):
        c = text[i]
        if c == '"':
            i += 1
            while text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c in close:
            stack.append(close[c])
        elif stack and c == stack[-1]:
            stack.pop()
            if not stack:
                return text[start + 1:i]
        i += 1
    raise ValueError("unbalanced brackets")


def _cpp_scalar(tok: str, enum: dict[str, str] | None) -> bool | float | str:
    tok = tok.strip()
    if tok.startswith("L(") and tok.endswith(")"):  # translation marker, value is the literal
        tok = tok[2:-1].strip()
    if tok in ("true", "false"):
        return tok == "true"
    if tok.startswith('"'):
        return "".join(codec.unescape_string(s[1:-1]) for s in re.findall(_STRING, tok))
    if re.fullmatch(_NUMBER + "f?", tok):
        return float(tok.rstrip("f"))
    if enum is not None and tok.split("::")[-1] in enum:
        return enum[tok.split("::")[-1]]
    raise ValueError(f"cannot evaluate C++ expression {tok!r}")


def _element(scalar_type: str, args: list) -> object:
    """One element's natural value from its C++ constructor arguments."""
    if scalar_type == "coFloatOrPercent":
        num, pct = args
        return f"{codec.format_float(num)}%" if pct else num
    (v,) = args
    if scalar_type == "coPercent":
        return f"{codec.format_float(v)}%"
    if scalar_type == "coInt":
        return int(v)
    if scalar_type == "coBool":
        return bool(v)
    return v


def evaluate_cpp_default(opt: OptionDef, cpp: CppOption, enums: dict[str, dict[str, str]]) -> str:
    """Serialised INI form of an option's C++ default value."""
    t = opt.scalar_type
    if not cpp.has_block:
        raise ValueError("defined in a loop; default not evaluated")
    if cpp.default is None:  # create_empty_option(): zero / empty
        return codec.serialise_value(opt, [] if opt.is_vector else {"coString": "", "coBool": False}.get(t, 0))
    enum = enums.get(cpp.enum) if cpp.enum else None
    head = re.match(r"ConfigOption[A-Za-z]*(<\w+>)?", cpp.default).end()
    braced = cpp.default[head] == "{"
    inner = cpp.default[head + 1:-1].strip()
    if not braced and inner.startswith("{") and inner.endswith("}"):
        inner, braced = inner[1:-1].strip(), True
    if t == "coPoint":
        pts = re.findall(r"Vec2d\(\s*([^,]+),\s*([^)]+)\)", inner)
        items = ["x".join(codec.format_float(_cpp_scalar(c, None)) for c in p) for p in pts]
    elif t == "coFloatOrPercent" and opt.is_vector:
        items = [_element(t, [_cpp_scalar(a, None) for a in p.split(",")]) for p in re.findall(r"\{([^}]*)\}", inner)]
    else:
        args = [_cpp_scalar(a, enum) for a in re.findall(_STRING + r"(?:\s*" + _STRING + r")*|[^,]+", inner) if a.strip()]
        if not opt.is_vector:
            items = [_element(t, args)] if args else []
        elif not braced and len(args) == 2:  # (count, value) constructor
            items = [_element(t, [args[1]])] * int(args[0])
        else:
            items = [_element(t, [a]) for a in args]
    if opt.is_vector:
        return codec.serialise_value(opt, items)
    return codec.serialise_value(opt, items[0] if items else {"coString": ""}.get(t, 0))


def cli_defaults() -> tuple[str, dict[str, str]]:
    """(PrusaSlicer version, {key: serialised default}) from the real CLI."""
    text = slicer_cli.load_and_save(["inherits = \n"])
    header = ini.first_comment(text) or ""
    m = re.match(r"generated by PrusaSlicer (\S+)", header)
    if not m:
        raise ValueError(f"unexpected header from the CLI: {header!r}")
    return m.group(1), ini.read_ini(text)[""]


def harvest(source: Path, tag: str = DEFAULT_TAG, repo: Path = slicer_cli.REPO_ROOT) -> Harvest:
    preset_cpp = strip_cpp_comments(git_show(source, tag, "src/libslic3r/Preset.cpp"))
    config_cpp = strip_cpp_comments(git_show(source, tag, "src/libslic3r/PrintConfig.cpp"))

    extruder_keys = string_list(config_cpp, "m_extruder_option_keys")
    kind_keys = {
        "print": string_list(preset_cpp, "s_Preset_print_options"),
        "filament": string_list(preset_cpp, "s_Preset_filament_options"),
        "printer": string_list(preset_cpp, "s_Preset_printer_options")
        + string_list(preset_cpp, "s_Preset_machine_limits_options")
        + extruder_keys,
    }
    for kind in KINDS:
        kind_keys[kind] = sorted(set(kind_keys[kind]) | set(EXTRA_KIND_KEYS[kind]))

    defs = cpp_options(config_cpp)
    enums = enum_maps(config_cpp)
    version, dumped = cli_defaults()
    h = Harvest({})
    h.report.append(f"PrusaSlicer CLI {version}; source {source} @ {tag}")
    if tag.removeprefix("version_") != version:
        h.problems.append(f"source tag {tag} does not match the CLI version {version}")

    options: dict[str, dict] = {}
    agree, unevaluated = 0, []
    for key in sorted(set().union(*kind_keys.values())):
        cpp = defs.get(key)
        if cpp is None:
            h.problems.append(f"{key}: listed for a preset kind but not defined in PrintConfig.cpp")
            continue
        o = options[key] = {"type": cpp.type, "nullable": cpp.nullable, "kinds": [k for k in KINDS if key in kind_keys[k]]}
        if cpp.type in ("coEnum", "coEnums"):
            if cpp.enum not in enums:
                h.problems.append(f"{key}: enum type {cpp.enum} has no s_keys_map_ table")
            else:
                o["enum"] = list(enums[cpp.enum].values())
        opt = OptionDef(key, cpp.type, cpp.nullable, tuple(o["kinds"]), "")
        if opt.nullable:
            # PresetBundle nulls the nullables of the default filament preset only.
            if o["kinds"] != ["filament"]:
                h.problems.append(f"{key}: nullable outside filament presets; its preset default is unknown")
            o["default"] = "nil"
            if dumped.get(key, "nil") != "nil":
                h.report.append(f"{key}: CLI default {dumped[key]!r}, but filament presets start from nil")
            continue
        try:
            from_cpp, cpp_error = evaluate_cpp_default(opt, cpp, enums), ""
        except (ValueError, codec.CodecError) as e:
            from_cpp, cpp_error = None, str(e)
        if key in dumped:
            o["default"] = dumped[key]
            if from_cpp is None:
                unevaluated.append(key)
            elif from_cpp == dumped[key]:
                agree += 1
            else:
                h.problems.append(f"{key}: CLI default {dumped[key]!r} but C++ evaluates to {from_cpp!r} (CLI used)")
        elif from_cpp is not None:
            o["default"] = from_cpp
            h.report.append(f"{key}: preset-only, default {from_cpp!r} from C++ {cpp.default or '(none: empty)'}")
        else:
            h.problems.append(f"{key}: preset-only and the C++ default did not evaluate: {cpp_error}")
    h.report.append(
        f"C++ defaults vs CLI dump: {agree} agree; not evaluated (CLI value used): {', '.join(unevaluated) or 'none'}"
    )

    h.data = {
        "prusaslicer_version": version,
        "source_tag": tag,
        "extruder_keys": sorted(extruder_keys),
        "options": options,
    }
    _check_references(h, repo, version)
    return h


def to_json_text(data: dict) -> str:
    """The schema JSON with one line per option, so an upgrade diffs key by key."""
    head = {k: v for k, v in data.items() if k != "options"}
    lines = [json.dumps(head, indent=1, sort_keys=True)[:-2] + ","]
    lines.append(' "options": {')
    opts = sorted(data["options"].items())
    for i, (key, o) in enumerate(opts):
        comma = "," if i < len(opts) - 1 else ""
        lines.append(f"  {json.dumps(key)}: {json.dumps(o, sort_keys=True)}{comma}")
    lines += [" }", "}"]
    return "\n".join(lines) + "\n"


def _check_references(h: Harvest, repo: Path, version: str) -> None:
    schema = schema_from_json(h.data)
    for kind, rel in REFERENCE_FILES.items():
        path = repo / rel
        if not path.exists():
            h.problems.append(f"reference file missing: {rel}")
            continue
        text = path.read_text()
        have = set(ini.read_ini(text, str(path))[""])
        want = set(schema.keys(kind))
        saved_by = ini.first_comment(text) or ""
        if have == want:
            h.report.append(f"{kind}: {len(want)} keys, equal to {rel} ({saved_by})")
            continue
        msg = (f"{kind}: key set differs from {rel} ({saved_by}): "
               f"missing from file {sorted(want - have)}, extra in file {sorted(have - want)}")
        # A file saved by an older PrusaSlicer may lack keys added since; anything else is a schema bug.
        same_version = saved_by.startswith(f"generated by PrusaSlicer {version} ")
        (h.problems if same_version or have - want else h.report).append(msg)
