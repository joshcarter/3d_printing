"""The C++ scraping helpers, on small snippets (the real source is not needed)."""

from presetgen.harvest import cpp_options, enum_maps, evaluate_cpp_default, string_list, strip_cpp_comments
from presetgen.schema import OptionDef

SNIPPET = r'''
static std::vector<std::string> s_Preset_print_options {
    "layer_height", /*"infill_only_where_needed",*/ "notes", // trailing "comment"
    "fill_density"
};
static const t_config_enum_values s_keys_map_GCodeFlavor {
    { "reprap",  gcfRepRapSprinter },
    { "klipper", gcfKlipper },
};
static const t_config_enum_values s_keys_map_LabelObjectsStyle = {
    { "disabled",  int(LabelObjectsStyle::Disabled)  },
};
void PrintConfigDef::init_fff_params()
{
    def = this->add("layer_height", coFloat);
    def->set_default_value(new ConfigOptionFloat(0.3));

    def = this->add("notes", coString);
    def->tooltip = L("a \"quoted\" (paren");
    def->set_default_value(new ConfigOptionString(""));

    def = this->add("fill_density", coPercent);
    def->set_default_value(new ConfigOptionPercent(20));

    def = this->add("gcode_flavor", coEnum);
    def->set_enum<GCodeFlavor>({ { "reprap", "RepRap" }, { "klipper", "Klipper" } });
    def->set_default_value(new ConfigOptionEnum<GCodeFlavor>(gcfRepRapSprinter));

    def = this->add("gcode_label_objects", coEnum);
    def->set_default_value(new ConfigOptionEnum<LabelObjectsStyle>(LabelObjectsStyle::Disabled));

    def = this->add("first_layer_height", coFloatOrPercent);
    def->set_default_value(new ConfigOptionFloatOrPercent(0.35, false));

    def = this->add("retract_length", coFloats);
    def->set_default_value(new ConfigOptionFloats { 2. });

    def = this->add("bed_shape", coPoints);
    def->set_default_value(new ConfigOptionPoints{ Vec2d(0, 0), Vec2d(200, 0) });

    def = this->add("compatible_printers", coStrings);
    def->set_default_value(new ConfigOptionStrings());

    def = this->add("filament_settings_id", coStrings);
    def->set_default_value(new ConfigOptionStrings { "" });

    def = this->add("filament_vendor", coString);
    def->set_default_value(new ConfigOptionString(L("(Unknown)")));

    def = this->add("printer_variant", coString);

    def = this->add_nullable("idle_temperature", coInts);
    def->set_default_value(new ConfigOptionIntsNullable { ConfigOptionIntsNullable::nil_value() });

    def = this->add("machine_max_feedrate_" + axis.name, coFloats);
    def = this->add("machine_max_acceleration_" + axis.name, coFloats);
    def = this->add("machine_max_jerk_" + axis.name, coFloats);

    for (const char *opt_key : { "retract_length", "wipe" }) {
        def = this->add_nullable(std::string("filament_") + opt_key, it_opt->second.type);
    }
    for (const char *opt_key : { "seam_gap_distance" }) {
        def = this->add_nullable(std::string("filament_") + opt_key, coFloatsOrPercents);
    }
}
'''


def test_string_list_ignores_comments():
    cpp = strip_cpp_comments(SNIPPET)
    assert string_list(cpp, "s_Preset_print_options") == ["layer_height", "notes", "fill_density"]


def test_enum_maps():
    maps = enum_maps(strip_cpp_comments(SNIPPET))
    assert maps["GCodeFlavor"] == {"gcfRepRapSprinter": "reprap", "gcfKlipper": "klipper"}
    assert maps["LabelObjectsStyle"] == {"Disabled": "disabled"}


def test_cpp_options_and_defaults():
    cpp = strip_cpp_comments(SNIPPET.replace('"wipe"', '"retract_length"'))  # "wipe" is not defined here
    opts, enums = cpp_options(cpp), enum_maps(cpp)
    assert (opts["filament_retract_length"].type, opts["filament_retract_length"].nullable) == ("coFloats", True)
    assert opts["filament_seam_gap_distance"].type == "coFloatsOrPercents"
    assert opts["machine_max_jerk_e"].type == "coFloats"
    expected = {
        "layer_height": "0.3", "notes": "", "fill_density": "20%", "gcode_flavor": "reprap",
        "gcode_label_objects": "disabled", "first_layer_height": "0.35", "retract_length": "2",
        "bed_shape": "0x0,200x0", "compatible_printers": "", "filament_settings_id": '""',
        "filament_vendor": "(Unknown)", "printer_variant": "",
    }
    for key, want in expected.items():
        o = opts[key]
        enum = tuple(enums[o.enum].values()) if o.enum else None
        assert evaluate_cpp_default(OptionDef(key, o.type, o.nullable, ("print",), "", enum), o, enums) == want, key
