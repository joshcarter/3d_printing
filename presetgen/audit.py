"""`presetgen audit`: what the source does not need, and how its presets relate.

Three parts, per block (a family, or one section of a printer file or defaults.yaml):

a. Redundant values: explicit values (and vars, and native Orca values) whose removal
   leaves every generated file unchanged, PrusaSlicer and Orca. Found by removing the
   value and resolving again every output its layer reaches (a family layer reaches
   the outputs of every family that is `like` it). Candidates are tried most specific
   layer first and the search repeats until nothing more can go, so a value that is
   only redundant while another copy stays is never listed together with that copy.
   A candidate is also kept only if its block's list stays safe on its own (with
   every other block as it is), so the lists can be applied block by block.
b. Spread: keys whose value differs between a block's outputs, and, for a family that
   is `like` another, keys where it differs from the parent's output for the same
   printer and variant.
c. Departures from Prusa: for an output with a `base:`, keys whose generated value
   differs from the system preset's; with history bundles, a departure equal to the
   value of an older version of the same system preset is marked with that version.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from presetgen import codec
from presetgen.orca import OrcaOutput, resolve_filament, resolve_machine, resolve_orca, resolve_process
from presetgen.presetfile import effective_config, same_value
from presetgen.resolve import (BUILTIN, Output, family_layers, printer_layers, resolve_all, resolve_family_output,
                               resolve_printer_output)
from presetgen.schema import KINDS, NOTES_KEY
from presetgen.source import FAMILY_DIRS, SOURCE_DIR, Layer, Source, SourceError, like_chain
from presetgen.vendor import (SystemPresets, UnknownPresetError, find_history_bundles, history_vendor_id, load_bundle,
                              version_key)

# Keys that differ by construction (between outputs, and from the base).
CONSTRUCTED = frozenset({"inherits", "compatible_printers_condition", *NOTES_KEY.values()})

ORCA_DEFAULT = "Orca default (the parent preset or Orca's built-in value)"
UNUSED_VAR = "nothing: no generated value uses the var"
ADJUSTED = "PrusaSlicer's adjustment on load (follows from other keys, e.g. gap_fill_speed 0)"


def constructed(key: str) -> bool:
    """Keys left out of spread and departures: different by construction, or print-host settings."""
    return key in CONSTRUCTED or key.endswith("_settings_id") or print_host(key)


def print_host(key: str) -> bool:
    """A print-host setting (address, API key, ...): never shown."""
    return key == "host_type" or key.startswith(("print_host", "printhost_"))


# --- sites: explicit values in the source -------------------------------------------

@dataclass(frozen=True)
class Group:
    """A block of the report: one family, or one section of a printer file / defaults.yaml."""

    file: str
    name: str  # family name, or the section: filament / print / printer / orca.filament / ...
    kind: str  # the preset kind its values belong to
    family: bool

    @property
    def title(self) -> str:
        return f"{self.file}: {self.name}"


@dataclass(eq=False)
class Site:
    """One explicit value (slot "values") or var (slot "vars") in one layer."""

    layer: Layer
    slot: str
    key: str
    value: object
    group: Group
    rank: int  # higher = more specific layer
    orca: bool = False  # a native Orca value (only reaches Orca outputs)

    @property
    def location(self) -> str:
        return f"{self.layer.where}.{self.slot}.{self.key}"


def collect_sites(source: Source) -> list[Site]:
    """Every explicit value in the source, in source order."""
    sites: list[Site] = []

    def add(layer: Layer | None, group: Group, rank: int, orca: bool = False) -> None:
        if layer is None:
            return
        sites.extend(Site(layer, "values", k, v, group, rank, orca) for k, v in layer.values.items())
        sites.extend(Site(layer, "vars", k, v, group, rank, orca) for k, v in layer.vars.items())

    for kind, layer in source.defaults.items():
        add(layer, Group(layer.where.split(": ")[0], kind, kind, False), 0)
    for p in source.printers.values():
        for kind in FAMILY_DIRS:
            g = Group(p.file, kind, kind, False)
            add(p.layers[kind], g, 1)
            for layer in p.slot_layers[kind].values():
                add(layer, g, 2)
        g = Group(p.file, "printer", "printer", False)
        add(p.printer_layer, g, 1)
        for preset in p.printer_presets.values():
            add(preset.layer, g, 2)
        if p.orca:
            add(p.orca.filament_layer, Group(p.file, "orca.filament", "filament", False), 1, True)
            g = Group(p.file, "orca.machine", "printer", False)
            add(p.orca.machine_layer, g, 1, True)
            for m in p.orca.machines.values():
                add(m.layer, g, 2, True)
            g = Group(p.file, "orca.process", "print", False)
            add(p.orca.process_layer, g, 1, True)
            for proc in p.orca.processes.values():
                add(proc.layer, g, 2, True)
    for kind, fams in source.families.items():
        for fam in fams.values():
            rank = 10 + 3 * (len(like_chain(fams, fam)) - 1)
            g = Group(fam.file, fam.name, kind, True)
            add(fam.layer, g, rank)
            add(fam.orca, g, rank, True)
            for block in fam.printers.values():
                add(block.layer, g, rank + 1)
                add(block.orca, g, rank + 1, True)
                for v in block.variants.values():
                    add(v.layer, g, rank + 2)
                    add(v.orca, g, rank + 2, True)
    return sites


# --- the model: outputs, what reaches them, removing values -----------------------

OutKey = tuple[str, int]  # ("ps", index into outputs) or ("orca", index into Orca outputs)


class Model:
    """The resolved source, which layer reaches which output, and value removal.

    Removal edits the loaded Source's layers in place; restore() puts everything back."""

    def __init__(self, source: Source, sites: list[Site]):
        self.source = source
        self.ps = resolve_all(source)
        self.orca = resolve_orca(source, self.ps)
        self.ps_index = {id(o): i for i, o in enumerate(self.ps)}
        self.reach: dict[int, set[OutKey]] = defaultdict(set)
        ps_layers = []
        for i, o in enumerate(self.ps):
            if o.kind == "printer":
                layers = printer_layers(source, o.printer, o.variant)[0]
            else:
                layers = family_layers(source, o.kind, source.families[o.kind][o.family], o.printer, o.variant)[0]
            ps_layers.append(layers)
            for layer in layers:
                self.reach[id(layer)].add(("ps", i))
        for j, oo in enumerate(self.orca):
            layers = self._orca_layers(oo)
            if oo.ps is not None:
                layers += ps_layers[self.ps_index[id(oo.ps)]]
            for layer in layers:
                self.reach[id(layer)].add(("orca", j))
        self._orig = {id(s.layer): (s.layer, dict(s.layer.values), dict(s.layer.vars)) for s in sites}
        self._state: dict[int, set[tuple[str, str]]] = {}

    def _orca_layers(self, oo: OrcaOutput) -> list[Layer]:
        p = self.source.printers[oo.printer]
        if oo.kind == "machine":
            return [p.orca.machine_layer, p.orca.machines[oo.variant].layer]
        if oo.kind == "process":
            return [p.orca.process_layer, p.orca.processes[oo.variant].layer]
        layers = [p.orca.filament_layer]
        fams = self.source.families["filament"]
        for fam in like_chain(fams, fams[oo.ps.family]):
            block = fam.printers.get(p.id)
            variant = block.variants.get(oo.variant) if block else None
            layers += [x.orca for x in (fam, block, variant) if x is not None and x.orca is not None]
        return layers

    def name(self, ok: OutKey) -> str:
        return (self.ps if ok[0] == "ps" else self.orca)[ok[1]].name

    # removing values

    def _rebuild(self, lid: int) -> None:
        layer, values, vars_ = self._orig[lid]
        gone = self._state.get(lid, set())
        layer.values = {k: v for k, v in values.items() if ("values", k) not in gone}
        layer.vars = {k: v for k, v in vars_.items() if ("vars", k) not in gone}

    def remove(self, site: Site) -> None:
        self._state.setdefault(id(site.layer), set()).add((site.slot, site.key))
        self._rebuild(id(site.layer))

    def put_back(self, site: Site) -> None:
        self._state.get(id(site.layer), set()).discard((site.slot, site.key))
        self._rebuild(id(site.layer))

    def apply(self, removed: list[Site]) -> None:
        """Make exactly these sites removed."""
        target: dict[int, set[tuple[str, str]]] = defaultdict(set)
        for s in removed:
            target[id(s.layer)].add((s.slot, s.key))
        for lid in set(self._state) | set(target):
            if self._state.get(lid, set()) != target.get(lid, set()):
                self._state[lid] = set(target.get(lid, set()))
                self._rebuild(lid)

    def restore(self) -> None:
        self.apply([])

    # checking

    def _resolve_ps(self, i: int) -> Output:
        o = self.ps[i]
        if o.kind == "printer":
            return resolve_printer_output(self.source, o.printer, o.variant)
        return resolve_family_output(self.source, o.kind, self.source.families[o.kind][o.family], o.printer, o.variant)

    def _resolve_orca(self, j: int, new_ps: dict[int, Output]) -> OrcaOutput:
        oo = self.orca[j]
        p = self.source.printers[oo.printer]
        ps = None if oo.ps is None else new_ps.get(self.ps_index[id(oo.ps)], oo.ps)
        if oo.kind == "filament":
            return resolve_filament(self.source, p, ps, oo.machine_variant)
        if oo.kind == "machine":
            return resolve_machine(self.source, p, oo.variant, {("printer", p.id, oo.variant): ps})
        return resolve_process(self.source, p, oo.variant)

    def unchanged(self, outs: set[OutKey]) -> bool:
        """Whether these outputs resolve to exactly what they were (a resolve error counts as a change)."""
        new_ps: dict[int, Output] = {}
        try:
            for t, i in outs:
                if t == "ps":
                    o = self._resolve_ps(i)
                    if o.values != self.ps[i].values:
                        return False
                    new_ps[i] = o
            for t, j in outs:
                if t == "orca" and self._resolve_orca(j, new_ps).values != self.orca[j].values:
                    return False
        except Exception:  # noqa: BLE001 -- e.g. an undefined var: removing the value breaks the build
            return False
        return True


# --- a. redundant values ---------------------------------------------------------------

@dataclass
class Redundant:
    site: Site
    suppliers: dict[str, list[str]]  # what supplies the value instead (after all deletions) -> output names
    overridden: bool  # the value never won in any output it reaches
    reaches: int  # number of outputs reached


def find_redundant(model: Model, candidates: list[Site]) -> list[Redundant]:
    """Candidates that can be deleted together, and per block on their own, leaving every output
    unchanged. At each step the most specific deletable value goes (layer order, then source
    order), until none is left: after a deletion, the more specific candidates it could have
    made deletable are tried again."""
    order = sorted(candidates, key=lambda s: -s.rank)  # stable: source order within a rank
    removed: list[Site] = []
    gone: set[int] = set()
    by_group: dict[Group, list[Site]] = defaultdict(list)
    touch: dict[OutKey, Counter] = defaultdict(Counter)  # output -> blocks with deletions reaching it
    try:
        k = 0
        while k < len(order):
            s = order[k]
            k += 1
            if id(s) in gone:
                continue
            aff = model.reach.get(id(s.layer), set())
            model.remove(s)
            ok = model.unchanged(aff)
            if ok and any(g != s.group for o in aff for g in touch[o]):
                # Other blocks' deletions reach these outputs: this block's list must be safe on its own too.
                model.apply(by_group[s.group] + [s])
                ok = model.unchanged(aff)
                model.apply(removed + [s])
            if not ok:
                model.put_back(s)
                continue
            removed.append(s)
            gone.add(id(s))
            by_group[s.group].append(s)
            for o in aff:
                touch[o][s.group] += 1
            # A candidate tried before this one gets another try if this deletion reaches its outputs.
            k = next((j for j in range(k - 1) if id(order[j]) not in gone
                      and model.reach.get(id(order[j].layer), set()) & aff), k)
        model.apply(removed)
        final_ps = resolve_all(model.source)
        final_orca = resolve_orca(model.source, final_ps)
    finally:
        model.restore()
    defaults = {kind: effective_config(kind, {}, model.source.schema) for kind in KINDS}
    result = []
    for s in removed:
        aff = model.reach.get(id(s.layer), set())
        suppliers: dict[str, list[str]] = defaultdict(list)
        won = False
        for t, i in sorted(aff):
            if (t == "orca") != s.orca:
                continue
            before, after = (model.orca[i], final_orca[i]) if t == "orca" else (model.ps[i], final_ps[i])
            prov_of = (lambda o: o.var_provenance) if s.slot == "vars" else (lambda o: o.provenance)
            prov = prov_of(before).get(s.key)
            won = won or bool(prov and prov[-1][0] == s.layer.where)
            prov = prov_of(after).get(s.key)
            if prov:
                supplier = prov[-1][0]
            elif s.orca:
                supplier = ORCA_DEFAULT
            elif s.slot == "vars":
                supplier = UNUSED_VAR
            elif same_value(after.kind, s.key, after.values[s.key], defaults[after.kind][s.key]):
                supplier = BUILTIN
            else:
                supplier = ADJUSTED
            suppliers[supplier].append(after.name)
        result.append(Redundant(s, dict(suppliers), not won, len(aff)))
    return result


# --- b. spread ------------------------------------------------------------------------

def spread(outputs: list[Output]) -> list[tuple[str, list]]:
    """(key, value per output) for keys whose value differs between the outputs."""
    if len(outputs) < 2:
        return []
    rows = []
    for key in sorted(outputs[0].values):
        if constructed(key):
            continue
        vals = [o.values.get(key) for o in outputs]
        if any(not same_value(outputs[0].kind, key, vals[0], v) for v in vals[1:]):
            rows.append((key, vals))
    return rows


def like_differences(outputs: list[Output], parents: list[Output]) -> tuple[list[str], list[tuple[str, list]]]:
    """(slots shared with the parent, [(key, [(parent value, own value) or None per slot])]) for
    keys that differ from the parent's output for the same printer and variant in some slot."""
    by_slot = {(o.printer, o.variant): o for o in parents}
    pairs = [(o, by_slot[(o.printer, o.variant)]) for o in outputs if (o.printer, o.variant) in by_slot]
    if not pairs:
        return [], []
    rows = []
    for key in sorted(pairs[0][0].values):
        if constructed(key):
            continue
        cells = [None if same_value(o.kind, key, o.values[key], p.values[key]) else (p.values[key], o.values[key])
                 for o, p in pairs]
        if any(c is not None for c in cells):
            rows.append((key, cells))
    return [f"{o.printer}/{o.variant}" for o, _ in pairs], rows


# --- c. departures from Prusa ------------------------------------------------------------

@dataclass
class Departure:
    key: str
    ours: object
    prusa: object
    where: str  # source location that sets our value
    old_version: str | None = None  # newest older Prusa version whose value equals ours


@dataclass
class History:
    """Values of the base system presets in older versions of their bundles."""

    read: int = 0
    unreadable: int = 0
    not_older: int = 0  # same version as installed (or newer), or a duplicate
    missing: int = 0  # (bundle, preset) lookups where the old bundle lacks the preset
    versions: dict[str, list[str]] = field(default_factory=dict)  # vendor id -> versions read
    # (kind, current name) -> [(version, {key: value set by the bundle})], newest first
    presets: dict[tuple[str, str], list[tuple[str, dict]]] = field(default_factory=dict)

    def match(self, kind: str, name: str, key: str, value: object) -> str | None:
        for version, values in self.presets.get((kind, name), []):
            if key in values and same_value(kind, key, value, values[key]):
                return version
        return None

    def summary(self) -> str:
        spans = ", ".join(f"{vid} {min(vs, key=version_key)} to {max(vs, key=version_key)}"
                          for vid, vs in sorted(self.versions.items()) if vs)
        return (f"history: {self.read} older bundles read ({spans or 'none'}); skipped: {self.unreadable} unreadable, "
                f"{self.not_older} not older than installed or duplicates; "
                f"{self.missing} lookups found the base preset absent from an old bundle")


def load_history(source: Source, paths: list[Path], bases: set[tuple[str, str]]) -> History:
    """Read older bundles under paths for the given (kind, base name) system presets.

    Old bundles are untrusted data: only parsed. One that fails to parse is skipped."""
    sp = source.system_presets()
    current = {b.vendor_id: b.version for b in sp.bundles}
    wanted: dict[str, list[tuple[str, str, list[str]]]] = defaultdict(list)  # vendor -> (kind, name, candidates)
    for kind, base in sorted(bases):
        r = sp.resolve(kind, base)
        names = [r.name, base, *sp.renamed_from(kind, r.name)]
        wanted[r.vendor_id].append((kind, r.name, list(dict.fromkeys(names))))
    h = History()
    seen: set[tuple[str, str]] = set()
    collected: dict[tuple[str, str], list[tuple[str, dict]]] = defaultdict(list)
    for path in find_history_bundles(paths, set(wanted)):
        vid = history_vendor_id(path)
        try:
            bundle = load_bundle(path, vid)
            old = SystemPresets([bundle], source.schema)
        except Exception:  # noqa: BLE001 -- malformed or unexpected old data
            h.unreadable += 1
            continue
        if not bundle.version or version_key(bundle.version) >= version_key(current[vid]) or \
                (vid, bundle.version) in seen:
            h.not_older += 1
            continue
        seen.add((vid, bundle.version))
        h.read += 1
        h.versions.setdefault(vid, []).append(bundle.version)
        for kind, name, candidates in wanted[vid]:
            found = None
            for c in candidates:
                try:
                    found = old.canonical_name(kind, c)
                    break
                except UnknownPresetError:
                    continue
            if found is None:
                h.missing += 1
                continue
            try:
                r = old.resolve(kind, found, tolerant=True)
            except Exception:  # noqa: BLE001
                h.missing += 1
                continue
            collected[(kind, name)].append((bundle.version, {k: r.values[k] for k in r.keys}))
    h.presets = {k: sorted(v, key=lambda x: version_key(x[0]), reverse=True) for k, v in collected.items()}
    return h


def departures(source: Source, out: Output, history: History | None = None) -> list[Departure]:
    """Keys where an output with a base differs from the base system preset."""
    sp = source.system_presets().resolve(out.kind, out.base)
    result = []
    for key, ours in out.values.items():
        if constructed(key) or same_value(out.kind, key, ours, sp.values.get(key)):
            continue
        prov = out.provenance.get(key)
        where = f"{prov[-1][0]}.values.{key}" if prov and prov[-1][0].startswith(f"{SOURCE_DIR}/") else \
            prov[-1][0] if prov else BUILTIN
        old = history.match(out.kind, sp.name, key, ours) if history else None
        result.append(Departure(key, ours, sp.values.get(key), where, old))
    return result


# --- the report ---------------------------------------------------------------------

@dataclass
class Block:
    group: Group
    sites: list[Site]
    outputs: list[Output]
    redundant: list[Redundant] = field(default_factory=list)
    spread: list[tuple[str, list]] = field(default_factory=list)
    parent: str | None = None
    parent_slots: list[str] = field(default_factory=list)
    parent_rows: list[tuple[str, list]] = field(default_factory=list)
    departures: dict[str, list[Departure]] = field(default_factory=dict)  # output name -> departures
    bases: dict[str, str] = field(default_factory=dict)  # output name -> base label


@dataclass
class Audit:
    blocks: list[Block]
    history: History | None


def _group_of_output(source: Source, o: Output) -> Group:
    if o.kind == "printer":
        return Group(o.source_file, "printer", "printer", False)
    return Group(o.source_file, o.family, o.kind, True)


def run_audit(source: Source, names: list[str] = (), families: list[str] = (), kinds: list[str] = (),
              history_paths: list[Path] = ()) -> Audit:
    sites = collect_sites(source)
    model = Model(source, sites)
    groups: dict[Group, list[Site]] = {}
    for s in sites:
        groups.setdefault(s.group, []).append(s)
    for o in model.ps:
        groups.setdefault(_group_of_output(source, o), [])

    selected = set(groups)
    if names or families:
        known_names = {o.name for o in model.ps} | {o.name for o in model.orca}
        unknown = set(names) - known_names
        if unknown:
            raise SourceError(f"not generated by the source: {', '.join(sorted(unknown))}")
        known_fams = {g.name for g in groups if g.family}
        unknown = set(families) - known_fams
        if unknown:
            raise SourceError(f"no family named {', '.join(sorted(unknown))}")
        by_name = set(names)
        selected = {g for g in groups if g.family and g.name in families}
        for o in model.ps:
            if o.name in by_name:
                selected.add(_group_of_output(source, o))
        for oo in model.orca:
            if oo.name in by_name:
                selected.add(_group_of_output(source, oo.ps) if oo.ps else
                             Group(oo.source_file, f"orca.{oo.kind}", "printer" if oo.kind == "machine" else "print",
                                   False))
    if kinds:
        selected = {g for g in selected if g.kind in kinds}

    candidates = [s for s in sites if s.group in selected]
    redundant = find_redundant(model, candidates)
    history = None
    if history_paths:
        bases = {(o.kind, o.base) for o in model.ps if o.base and _group_of_output(source, o) in selected}
        history = load_history(source, list(history_paths), bases)

    blocks = []
    for g in sorted(selected, key=lambda g: (g.file, list(groups).index(g))):
        outs = [o for o in model.ps if _group_of_output(source, o) == g]
        b = Block(g, groups[g], outs, [r for r in redundant if r.site.group == g], spread(outs))
        if g.family:
            fam = source.families[g.kind][g.name]
            if fam.like:
                b.parent = fam.like
                parents = [o for o in model.ps if o.kind == g.kind and o.family == fam.like]
                b.parent_slots, b.parent_rows = like_differences(outs, parents)
        for o in outs:
            if o.base:
                sp = source.system_presets().resolve(o.kind, o.base)
                b.bases[o.name] = f"{sp.name!r}, {sp.vendor_id} {sp.bundle_version}"
                b.departures[o.name] = departures(source, o, history)
        if b.sites or b.outputs:
            blocks.append(b)
    return Audit(blocks, history)


# --- text ---------------------------------------------------------------------------

def compact(value: object) -> str:
    """A value on one line: lists comma-joined, newlines as \\n."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return codec.format_float(value)
    if isinstance(value, list):
        return ",".join(compact(v) for v in value)
    if value == "":
        return "''"
    return str(value).replace("\\", "\\\\").replace("\n", "\\n")


def short(value: object, limit: int = 24) -> str:
    """compact(value), shortened past limit to a prefix, its length and a hash (equal values, equal text)."""
    text = compact(value)
    if len(text) <= limit:
        return text
    digest = hashlib.sha1(text.encode()).hexdigest()[:6]
    tail = f"..[{len(text)}ch #{digest}]"
    return text[: max(limit - len(tail), 4)] + tail


def table(rows: list[list[str]], indent: str = "    ") -> list[str]:
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return [indent + "  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]


def _suppliers(r: Redundant) -> list[str]:
    """The "instead:" lines of a redundant value."""
    if not r.suppliers:
        return ["instead: nothing (the value reaches no generated preset)"]
    if len(r.suppliers) == 1:
        return [f"instead: {next(iter(r.suppliers))}"]
    return ["instead:", *(f"  {sup}  (for {', '.join(names)})" for sup, names in r.suppliers.items())]


LEGEND = """\
presetgen audit. Per block (a family, or a section of a printer file):
  redundant   values that can be deleted without changing any generated preset (PrusaSlicer or
              Orca); "instead" is what supplies the value once everything listed is deleted.
              Everything listed is safe to delete together, and each block's list is also safe
              on its own. After deleting only some blocks, run audit again before deleting more.
  spread      keys whose value differs between the block's presets; long values are shortened
              to a prefix, length and hash.
  like        keys where a family differs from the family it is `like`, same printer and
              variant (cells: parent -> this family; "." where they agree).
  departures  keys where a preset with a `base:` differs from the Prusa system preset, and where
              the source sets them (the block's own file is left out). "= Prusa X" (with --history):
              equals the value Prusa's preset had in the older version X (the newest such), so it is
              probably a stale copy of Prusa's value, not a choice.
"""


def format_audit(audit: Audit) -> list[str]:
    lines = LEGEND.splitlines()
    if audit.history:
        lines.append(audit.history.summary())
    for b in audit.blocks:
        lines += ["", f"=== {b.group.title} ==="]
        if b.outputs:
            lines.append("presets: " + ", ".join(f"{o.name} ({o.printer}/{o.variant})" for o in b.outputs))
        if b.sites:
            lines.append(f"redundant: {len(b.redundant)} of {len(b.sites)} explicit values")
            for r in b.redundant:
                tag = " [overridden everywhere]" if r.overridden and r.suppliers else ""
                value = "(print-host setting, not shown)" if print_host(r.site.key) else short(r.site.value, 60)
                lines.append(f"  {r.site.location} = {value}{tag}")
                lines += [f"      {line}" for line in _suppliers(r)]
        if b.spread:
            lines.append(f"spread: {len(b.spread)} keys differ between the presets")
            head = ["key", *(f"{o.printer}/{o.variant}" for o in b.outputs)]
            lines += table([head, *([k, *(short(v) for v in vals)] for k, vals in b.spread)])
        if b.parent:
            if not b.parent_slots:
                lines.append(f"like {b.parent}: no printer/variant in common")
            else:
                lines.append(f"like {b.parent}: {len(b.parent_rows)} keys differ")
                if b.parent_rows:
                    rows = [["key", *b.parent_slots]]
                    rows += [[k, *("." if c is None else f"{short(c[0], 16)} -> {short(c[1], 16)}" for c in cells)]
                             for k, cells in b.parent_rows]
                    lines += table(rows)
        for name, deps in b.departures.items():
            lines.append(f"departures: {name} vs base {b.bases[name]}: {len(deps)} keys")
            if deps:
                rows = [["key", "ours", "Prusa", "set at", ""]]
                same_file = f"{b.group.file}: "
                rows += [[d.key, short(d.ours), short(d.prusa), d.where.removeprefix(same_file),
                          f"= Prusa {d.old_version}" if d.old_version else ""] for d in deps]
                lines += table(rows)
    return lines


def summary_rows(audit: Audit) -> list[list[str]]:
    """Per block: explicit, redundant, departures, departures equal to an older Prusa value; worst first."""
    rows = []
    for b in audit.blocks:
        deps = [d for ds in b.departures.values() for d in ds]
        old = sum(d.old_version is not None for d in deps)
        rows.append((len(b.redundant) + old, b.group.title, len(b.sites), len(b.redundant), len(deps),
                     old if audit.history else None))
    rows.sort(key=lambda r: (-r[0], r[1]))
    head = ["block", "explicit", "redundant", "departures", "= old Prusa"]  # departures: (preset, key) pairs
    return [head, *([t, str(n), str(r), str(d), "-" if o is None else str(o)] for _, t, n, r, d, o in rows)]


def format_summary(audit: Audit) -> list[str]:
    lines = []
    if audit.history:
        lines.append(audit.history.summary())
    rows = summary_rows(audit)
    lines += table(rows, indent="")
    total = [sum(int(r[i]) for r in rows[1:] if r[i] != "-") for i in (1, 2, 3, 4)]
    lines.append(f"total: {total[0]} explicit, {total[1]} redundant, {total[2]} departures"
                 + (f", {total[3]} equal to an older Prusa value" if audit.history else ""))
    return lines
