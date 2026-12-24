# -*- coding: utf-8 -*-
"""
Self-test for the Structured Text parsing and generation layer of codesys_api.

This does NOT need CODESYS: it only exercises the pure text handling, which is the
part most likely to need tweaking for a particular coding style. Run it with any
Python 2.7 / 3.x interpreter, or with the IronPython shipped with CODESYS:

    python selftest.py

Exit code 0 means every check passed.
"""

from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import codesys_api as api


FAILURES = []


def check(label, actual, expected):
    if actual == expected:
        print("  ok   %s" % label)
    else:
        print("  FAIL %s\n         expected: %r\n         actual:   %r" % (label, expected, actual))
        FAILURES.append(label)


def gvl_variables(declaration):
    st = api.StText(declaration)
    variables = []
    for _kind, _qualifiers, start, end in api.find_var_blocks(st):
        variables.extend(api.parse_variables(st, start, end))
    return variables


def test_gvl():
    print("GVL declaration")
    declaration = u"""{attribute 'qualified_only'}
VAR_GLOBAL
    gMotorOn : BOOL := FALSE; // drive enable
    gSpeed, gSetpoint : REAL := 1.5;
    gCounter AT %MW10 : WORD;
    (* END_VAR inside a comment must not close the block *)
    gLabel : STRING(80) := 'a;b';
END_VAR
VAR_GLOBAL CONSTANT
    cMax : INT := 100;
END_VAR"""

    variables = gvl_variables(declaration)

    check("variable count", len(variables), 6)
    check("names", [v["name"] for v in variables],
          [u"gMotorOn", u"gSpeed", u"gSetpoint", u"gCounter", u"gLabel", u"cMax"])
    check("first type", variables[0]["type"], u"BOOL")
    check("first initial", variables[0]["initialValue"], u"FALSE")
    check("first comment", variables[0]["comment"], u"drive enable")
    check("shared initial value", variables[2]["initialValue"], u"1.5")
    check("address", variables[3]["address"], u"%MW10")
    check("string initial with semicolon", variables[4]["initialValue"], u"'a;b'")
    check("constant block qualifier", variables[5]["type"], u"INT")


def test_struct():
    print("STRUCT declaration")
    declaration = u"""TYPE ST_Axis EXTENDS ST_Base :
STRUCT
    Position : LREAL := 0.0; // mm
    Velocity : LREAL;
    Limits : ARRAY[1..3] OF INT := [1, 2, 3];
END_STRUCT
END_TYPE"""

    parsed = api.parse_type_declaration(declaration)

    check("kind", parsed["kind"], "struct")
    check("name", parsed["name"], u"ST_Axis")
    check("base type", parsed["baseType"], u"ST_Base")
    check("field names", [f["name"] for f in parsed["elements"]],
          [u"Position", u"Velocity", u"Limits"])
    check("array type", parsed["elements"][2]["type"], u"ARRAY[1..3] OF INT")
    check("array initial", parsed["elements"][2]["initialValue"], u"[1, 2, 3]")
    check("field comment", parsed["elements"][0]["comment"], u"mm")


def test_enum():
    print("ENUM declaration")
    declaration = u"""{attribute 'qualified_only'}
TYPE E_State :
(
    Idle := 10, // waiting
    Running,
    Faulted := 99
) DINT;
END_TYPE"""

    parsed = api.parse_type_declaration(declaration)

    check("kind", parsed["kind"], "enum")
    check("name", parsed["name"], u"E_State")
    check("base type", parsed["baseType"], u"DINT")
    check("value names", [v["name"] for v in parsed["values"]],
          [u"Idle", u"Running", u"Faulted"])
    check("explicit values", [v["value"] for v in parsed["values"]],
          [u"10", None, u"99"])
    check("resolved ordinals", [v["ordinal"] for v in parsed["values"]], [10, 11, 99])
    check("value comment", parsed["values"][0]["comment"], u"waiting")


def test_alias():
    print("ALIAS declaration")
    check("simple alias",
          api.parse_type_declaration(u"TYPE T_Speed : REAL; END_TYPE")["kind"], "alias")

    parenthesised = api.parse_type_declaration(u"TYPE T_Name : STRING(80); END_TYPE")
    check("STRING(80) is not an enum", parenthesised["kind"], "alias")
    check("STRING(80) base type", parenthesised["baseType"], u"STRING(80)")


def test_pou_kind():
    print("POU kind detection")
    check("program", api.detect_pou_kind(u"PROGRAM Main\nVAR\nEND_VAR"), "PRG")
    check("function block", api.detect_pou_kind(u"FUNCTION_BLOCK FB_Motor\nVAR\nEND_VAR"), "FB")
    check("function", api.detect_pou_kind(u"FUNCTION Add : INT\nVAR_INPUT\nEND_VAR"), "FUN")
    check("comment is ignored",
          api.detect_pou_kind(u"(* FUNCTION_BLOCK in a comment *)\nPROGRAM Main"), "PRG")


def test_round_trips():
    print("Generation round-trips")

    struct = api.build_struct_declaration(u"ST_New", [
        {"name": u"A", "type": u"INT", "initialValue": u"5", "comment": u"first"},
        {"name": u"B", "type": u"STRING(20)"},
    ], base_type=u"ST_Base")
    parsed = api.parse_type_declaration(struct)
    check("struct round-trip kind", parsed["kind"], "struct")
    check("struct round-trip base", parsed["baseType"], u"ST_Base")
    check("struct round-trip fields",
          [(f["name"], f["type"], f["initialValue"]) for f in parsed["elements"]],
          [(u"A", u"INT", u"5"), (u"B", u"STRING(20)", None)])

    enumeration = api.build_enum_declaration(u"E_New", [u"Idle := 3", u"Busy"], base_type=u"INT")
    parsed = api.parse_type_declaration(enumeration)
    check("enum round-trip kind", parsed["kind"], "enum")
    check("enum round-trip values",
          [(v["name"], v["ordinal"]) for v in parsed["values"]],
          [(u"Idle", 3), (u"Busy", 4)])
    check("enum round-trip base", parsed["baseType"], u"INT")

    gvl = api.build_gvl_declaration([
        {"name": u"gA", "type": u"BOOL", "initialValue": u"TRUE", "comment": u"c"},
    ])
    variables = gvl_variables(gvl)
    check("gvl round-trip",
          [(v["name"], v["type"], v["initialValue"], v["comment"]) for v in variables],
          [(u"gA", u"BOOL", u"TRUE", u"c")])


def test_name_filter():
    print("GVL name filter")
    names = [u"xFault", u"_Fault", u"RedundancyStateError", u"xRun"]
    check("substring", [n for n in names if api.name_matcher(u"fault")(n)], [u"xFault", u"_Fault"])
    check("wildcard", [n for n in names if api.name_matcher(u"x*")(n)], [u"xFault", u"xRun"])
    check("single char", [n for n in names if api.name_matcher(u"x?un")(n)], [u"xRun"])


def test_search():
    print("Text search")
    import re
    text = u"a := 1;\n_Fault := TRUE; // _Fault set\n(* _Fault := FALSE; *)\nb := _Fault;"
    where = {"pou": u"P"}

    matches = []
    api._search_section(re.compile(u"_Fault\\s*:=", re.I | re.M), text, False, 100, matches, where)
    check("one hit per line, raw", [(m["line"], m["text"]) for m in matches],
          [(2, u"_Fault := TRUE; // _Fault set"), (3, u"(* _Fault := FALSE; *)")])

    matches = []
    api._search_section(re.compile(u"_Fault\\s*:=", re.I | re.M), text, True, 100, matches, where)
    check("ignore comments", [m["line"] for m in matches], [2])

    matches = []
    complete = api._search_section(re.compile(u"_Fault", re.M), text, False, 2, matches, where)
    check("truncation", (complete, len(matches)), (False, 2))


def test_interval():
    print("Task interval")
    check("plain ms", api._interval_ms(u"1000", u"ms"), 1000)
    check("plain us", api._interval_ms(u"500", u"us"), 0.5)
    check("time literal", api._interval_ms(u"t#30ms", u"ms"), 30)
    check("compound literal", api._interval_ms(u"T#1s500ms", u"ms"), 1500)
    check("garbage", api._interval_ms(u"t#abc", u"ms"), None)
    check("empty", api._interval_ms(None, u"ms"), None)


def test_duplicates():
    print("Duplicate task calls")
    check("none", api._duplicates([u"A", u"B"]), [])
    check("twice", api._duplicates([u"A", u"B", u"a", u"A"]), [u"A"])


def test_libraries():
    import shutil
    import tempfile

    print("Library resolution and source lookup")
    check("resolution", api.parse_library_resolution(u"Standard, 3.5.18.0 (System)"),
          {"title": u"Standard", "version": u"3.5.18.0", "company": u"System"})
    check("resolution wildcard", api.parse_library_resolution(u"Standard, * (System)"),
          {"title": u"Standard", "version": u"*", "company": u"System"})
    check("resolution title with comma",
          api.parse_library_resolution(u"Util, Extra, 1.0 (ACME)")["title"], u"Util, Extra")
    check("not a resolution", api.parse_library_resolution(u"#Standard"), None)
    check("library file", api.is_library_path(u"C:/Libs/EasyModbusLib 1.0.11.LIBRARY"), True)
    check("project file is no library", api.is_library_path(u"C:/Plc.project"), False)
    check("compiled library is no source", api.is_library_path(u"Lib.compiled-library-v3"), False)
    check("no path", api.is_library_path(None), False)

    root = tempfile.mkdtemp()
    try:
        def touch(*parts):
            path = os.path.join(root, *parts)
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            open(path, "w").close()
            return path

        repo = os.path.join(root, "repo")
        project_dir = os.path.join(root, "project")
        compiled = touch("repo", "ACME", "Lib", "1.0.0.0", "Lib.compiled-library-v3")
        newest = touch("repo", "ACME", "Lib", "1.10.0.0", "Lib.library")
        touch("repo", "ACME", "Lib", "1.2.0.0", "Lib.library")
        local = touch("project", "HCU_Core_3.0.2.library")
        touch("project", "HCU_Core_3.0.1.library")
        touch("project", "Unrelated.library")

        found = api.find_library_source(u"Lib", u"1.0.0.0", u"ACME", project_dir, [repo])
        check("exact version, compiled only", (found["file"], found["kind"], found["location"]),
              (compiled, "compiled", "repository"))
        found = api.find_library_source(u"Lib", u"*", u"ACME", project_dir, [repo])
        check("wildcard picks newest version", found["file"], newest)
        found = api.find_library_source(u"HCU_Core", u"3.0.2", u"Opoura", project_dir, [repo])
        check("project folder, version match", (found["file"], found["location"]), (local, "projectFolder"))
        found = api.find_library_source(u"HCU Core", u"9.9.9", u"Opoura", project_dir, [repo])
        check("project folder, spaced title, other version", found["location"], "projectFolder")
        check("prefix of another title", api.find_library_source(u"Unrel", None, u"X", project_dir, [repo]), None)
        check("nothing found", api.find_library_source(u"Missing", u"1.0", u"ACME", project_dir, [repo]), None)
        check("no title", api.find_library_source(None, None, None, project_dir, [repo]), None)

        info = {"name": u"#Standard", "placeholderName": u"Standard", "namespace": u"Standard",
                "title": u"Standard", "effectiveResolution": u"Standard, 3.5.18.0 (System)"}
        aliases = api._library_aliases(info)
        check("alias by hash name", u"standard" in aliases and u"#standard" in aliases, True)
        check("alias by resolution", u"standard, 3.5.18.0 (system)" in aliases, True)
    finally:
        shutil.rmtree(root)


def test_recipes():
    print("Recipes")
    check("enum name", api._enum_name(u"_3S.CoDeSys.ScriptEngine.BasicFunctionality.LoadRecipeMode.load_by_variablename"),
          u"load_by_variablename")
    check("enum name plain", api._enum_name(u"textual"), u"textual")
    check("enum name none", api._enum_name(None), None)
    check("empty text is none", api._text_or_none(u""), None)
    check("within limits", api.recipe_limit_warning(u"G.r", u"50", u"0", u"100"), None)
    check("above max", api.recipe_limit_warning(u"G.r", u"150", u"0", u"100"),
          u"G.r = 150 is above its maximum 100.")
    check("below min", api.recipe_limit_warning(u"G.r", u"-1.5", u"0", None),
          u"G.r = -1.5 is below its minimum 0.")
    check("no limits", api.recipe_limit_warning(u"G.r", u"5", u"", u""), None)
    check("non-numeric value", api.recipe_limit_warning(u"G.x", u"TRUE", u"0", u"1"), None)
    check("non-numeric limit", api.recipe_limit_warning(u"G.t", u"5", u"T#1s", u"T#2s"), None)


def test_message_position():
    print("Compiler message positions")
    check("implementation", api.parse_message_position(u"Line 2, Column 1 (Impl)", u"2"),
          {"line": 2, "column": 3, "section": u"implementation"})
    check("declaration", api.parse_message_position(u"Line 7, Column 5 (Decl)", u"0"),
          {"line": 7, "column": 5, "section": u"declaration"})
    check("declaration without column", api.parse_message_position(u"Line 8 (Decl)", u"1"),
          {"line": 8, "column": 2, "section": u"declaration"})
    check("no section, no offset", api.parse_message_position(u"Line 12, Column 4", None),
          {"line": 12, "column": 4, "section": None})
    check("unparseable", api.parse_message_position(u"Object 'FB_X'", u"0"), None)
    check("missing", api.parse_message_position(None), None)


def test_telecontrol_append():
    import base64
    import gzip
    import io
    import xml.etree.ElementTree as ET
    from telecontrol_storage import append_node, edit_node, parse_path

    print("WAGO Telecontrol append")
    xml = (u'<WAGOTLC_ProjectDescription Version="1.6.9.0"><CConfiguration>'
           u'<CServerDNP3><CApplLayer/></CServerDNP3></CConfiguration>'
           u'<MappingList><Link Ref="existing"/></MappingList></WAGOTLC_ProjectDescription>')
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb") as target:
        target.write(xml.encode("utf-8"))
    wrapper = (u'<WAGOTLC_ProjectDescription><Compressed>' +
               base64.b64encode(buffer.getvalue()).decode("ascii") +
               u'</Compressed></WAGOTLC_ProjectDescription>')
    path = parse_path(u"CServerDNP3[0]/CLinkLayer[0]")
    changed = append_node(wrapper, path, {u"Description": u"Meter A&B"}, u"test-id")
    compressed = ET.fromstring(changed).findtext("Compressed")
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(compressed))) as source:
        result = ET.fromstring(source.read())
    check("existing mapping", result.find("MappingList/Link").get("Ref"), u"existing")
    server = result.find("CConfiguration/CServerDNP3")
    check("existing child retained", [c.tag for c in server], [u"CApplLayer", u"CLinkLayer"])
    check("new properties", [(p.get("Name"), p.get("Val")) for p in server.find("CLinkLayer")],
          [(u"ObjectID", u"test-id"), (u"Description", u"Meter A&B")])
    try:
        append_node(changed, path, {}, u"retry")
    except ValueError:
        duplicate_rejected = True
    else:
        duplicate_rejected = False
    check("same path cannot be appended twice", duplicate_rejected, True)
    edited = edit_node(changed, path, u"test-id", {u"Description": u"Edited"}, False)
    deleted = edit_node(edited, path, u"test-id", {}, True)
    compressed = ET.fromstring(deleted).findtext("Compressed")
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(compressed))) as source:
        restored = ET.fromstring(source.read())
    check("only the chosen node was deleted", ET.tostring(restored), ET.tostring(ET.fromstring(xml)))
    # A reference in another node must prevent removing the referenced subtree.
    linked = append_node(edited, parse_path(u"CServerDNP3[1]"), {u"Reference": u"test-id"}, u"other-id")
    try:
        edit_node(linked, parse_path(u"CServerDNP3[0]"), u"server", {}, True)
    except ValueError:
        referenced_rejected = True
    else:
        referenced_rejected = False
    check("reference outside deleted subtree rejected", referenced_rejected, True)


def test_codesys_telecontrol():
    import xml.etree.ElementTree as ET
    from telecontrol_storage import (append_tree, edit_node, empty_codesys_description, mapping_variables,
                                     parse_path, _same_xml)

    print("CODESYS Telecontrol (IEC 60870-5-104) storage")
    ids = iter([u"11111111-1111-1111-1111-111111111111", u"22222222-2222-2222-2222-222222222222",
                u"33333333-3333-3333-3333-333333333333"])
    new_id = lambda: next(ids)
    xml = (u'<TLC_ProjectDescription Version="1.1.4.0" Guid="g"><MappingList>'
           u'<CMappingItem ID="aaaa" Variable="iec_counter" DataType="REAL" IsGVLVariable="True" /></MappingList>'
           u'<CIEC60870S_Configuration Text="Configuration"><CIEC60870S_Server Text="S">'
           u'<CIEC60870S_ASDULayer Text="A"><CIEC60870S_Grp_M_SP Text="G" />'
           u'<CIEC60870S_Grp_M_ME Text="M"><CIEC60870S_Obj_M_ME Text="P" IEC754="aaaa" InfoObjAdr="1" />'
           u'</CIEC60870S_Grp_M_ME></CIEC60870S_ASDULayer></CIEC60870S_Server></CIEC60870S_Configuration>'
           u'<EnumList /><ExtendetData /></TLC_ProjectDescription>')
    point = parse_path(u"CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0]/CIEC60870S_Grp_M_SP[0]/CIEC60870S_Obj_M_SP[0]")
    tree = (u"CIEC60870S_Obj_M_SP", [(u"Text", u"SP"), (u"InfoObjAdr", u"100"), (u"SPI", u"0"), (u"IV", u"")], [])
    changed = append_tree(xml, point, tree, {u"SPI": (u"PLC_PRG.xBreaker", u"BOOL", u"0")}, new_id)
    root = ET.fromstring(changed)
    sp = root.find("CIEC60870S_Configuration/CIEC60870S_Server/CIEC60870S_ASDULayer/CIEC60870S_Grp_M_SP/CIEC60870S_Obj_M_SP")
    check("point appended with attributes", (sp.get("InfoObjAdr"), sp.get("IV")), (u"100", u""))
    check("variable mapped by new ID", sp.get("SPI"), u"11111111-1111-1111-1111-111111111111")
    check("mapping item added", mapping_variables(changed),
          {u"aaaa": u"iec_counter", u"11111111-1111-1111-1111-111111111111": u"PLC_PRG.xBreaker"})
    item = [i for i in root.find("MappingList") if i.get("ID").startswith(u"1111")][0]
    check("mapping item fields", (item.get("DataType"), item.get("IsGVLVariable")), (u"BOOL", u"False"))
    try:
        append_tree(changed, point, tree, {}, new_id)
    except ValueError:
        duplicate_rejected = True
    else:
        duplicate_rejected = False
    check("same path cannot be appended twice", duplicate_rejected, True)
    remapped = edit_node(changed, point, None, {u"InfoObjAdr": u"101"}, False, "codesys",
                         {u"SPI": (u"PLC_PRG.xOther", u"BOOL", u"0"), u"IV": (u"", u"BOOL", u"")}, new_id)
    check("remap replaces the old mapping item", sorted(mapping_variables(remapped).values()),
          [u"PLC_PRG.xOther", u"iec_counter"])
    unmapped = edit_node(remapped, point, None, {}, False, "codesys", {u"SPI": (u"", u"BOOL", u"0")}, new_id)
    check("unmapped property reset and item dropped",
          (ET.fromstring(unmapped).find(".//CIEC60870S_Obj_M_SP").get("SPI"), sorted(mapping_variables(unmapped).values())),
          (u"0", [u"iec_counter"]))
    deleted = edit_node(remapped, point, None, {}, True, "codesys")
    check("delete removes the point and its mapping", (ET.fromstring(deleted).find(".//CIEC60870S_Obj_M_SP"),
                                                       sorted(mapping_variables(deleted).values())), (None, [u"iec_counter"]))
    group = parse_path(u"CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0]/CIEC60870S_Grp_M_ME[0]")
    kept = edit_node(xml, group, None, {}, True, "codesys")
    check("deleting a subtree drops its mappings", mapping_variables(kept), {})
    check("CODESYS re-serialization is equivalent",
          _same_xml(xml.replace(u'" />', u'"/>'), xml, "codesys"), True)
    check("WAGO comparison stays exact", _same_xml(xml.replace(u'" />', u'"/>'), xml, "wago"), False)
    empty = empty_codesys_description()
    check("empty configuration", [c.tag for c in ET.fromstring(empty)],
          [u"MappingList", u"CIEC60870S_Configuration", u"EnumList", u"ExtendetData"])


def test_declaration_edit():
    from declaration_edit import edit_declaration

    print("Declaration edit")
    gvl = (u"{attribute 'qualified_only'}\nVAR_GLOBAL\n\txA : BOOL; // first\n\tiB : INT := 5;\n"
           u"\tc1, c2 : REAL;\nEND_VAR\nVAR_GLOBAL CONSTANT\n\tMAX : INT := 10;\nEND_VAR\n")
    text, report = edit_declaration(
        gvl, remove=[u"xA", u"c1"], update=[{"name": u"iB", "initialValue": u"7", "comment": u"bee"}],
        add=[{"name": u"xNew", "type": u"BOOL"}, {"name": u"MIN", "type": u"INT", "initialValue": u"0",
                                                  "qualifiers": u"constant"},
             {"name": u"rRet", "type": u"REAL", "qualifiers": u"RETAIN"}],
        default_block=u"VAR_GLOBAL")
    check("gvl edited", text, u"{attribute 'qualified_only'}\nVAR_GLOBAL\n\tiB : INT := 7; // bee\n\tc2 : REAL;\n"
                              u"\txNew : BOOL;\nEND_VAR\nVAR_GLOBAL CONSTANT\n\tMAX : INT := 10;\n\tMIN : INT := 0;\n"
                              u"END_VAR\nVAR_GLOBAL RETAIN\n\trRet : REAL;\nEND_VAR\n")
    check("report", report, {"added": [u"xNew", u"MIN", u"rRet"], "updated": [u"iB"], "removed": [u"xA", u"c1"]})
    check("parsed after edit", [v["name"] for v in gvl_variables(text)], [u"iB", u"c2", u"xNew", u"MAX", u"MIN", u"rRet"])

    pou = u"FUNCTION_BLOCK FB\nVAR_INPUT\n    xIn : BOOL;\nEND_VAR\nVAR\nEND_VAR\n"
    text, _ = edit_declaration(pou, add=[{"name": u"x", "type": u"INT"},
                                         {"name": u"y", "type": u"INT", "block": u"VAR_INPUT"},
                                         {"name": u"o", "type": u"BOOL", "block": u"VAR_OUTPUT"}])
    check("pou blocks", text, u"FUNCTION_BLOCK FB\nVAR_INPUT\n    xIn : BOOL;\n    y : INT;\nEND_VAR\nVAR\n\tx : INT;\n"
                              u"END_VAR\nVAR_OUTPUT\n\to : BOOL;\nEND_VAR\n")
    text, _ = edit_declaration(u"VAR_GLOBAL\n\ta : INT; b : INT; (* keep *)\nEND_VAR", remove=[u"a"],
                               update=[{"name": u"b", "type": u"DINT", "initialValue": u""}])
    check("same-line statements", text, u"VAR_GLOBAL\n\tb : DINT; (* keep *)\nEND_VAR")
    text, _ = edit_declaration(u"VAR_GLOBAL\n\tx AT %IX0.0 : BOOL := TRUE; // in\nEND_VAR",
                               update=[{"name": u"x", "comment": u""}])
    check("address kept, comment cleared", text, u"VAR_GLOBAL\n\tx AT %IX0.0 : BOOL := TRUE;\nEND_VAR")
    for label, call in (("duplicate add", lambda: edit_declaration(gvl, add=[{"name": u"iB", "type": u"INT"}])),
                        ("unknown remove", lambda: edit_declaration(gvl, remove=[u"nope"])),
                        ("update in list", lambda: edit_declaration(gvl, update=[{"name": u"c1", "type": u"INT"}]))):
        try:
            call()
            check(label + " raises", False, True)
        except (ValueError, LookupError):
            check(label + " raises", True, True)
    check("gvl without qualified_only", api.build_gvl_declaration([{"name": u"a", "type": u"INT"}], False),
          u"VAR_GLOBAL\n\ta : INT;\nEND_VAR")


_DNP3_EXAMPLE = u"""FUNCTION_BLOCK OutstationDataModelExample
VAR
	anlgInData1 : LREAL := 1.0;
	binInData : ARRAY[0..3] OF BOOL := [FALSE, TRUE, FALSE, TRUE];
END_VAR
VAR_INPUT
	/// All my AnalogInput
	anlgIns  : ARRAY[0..7] OF DNP3.AnalogInput := [
		(
    Description := 'MyAnlgIn_1',
    Number := 0,                                    // index 0, set explicitly
    EventClass := DNP3.Constants.TMWDEFS_CLASS_MASK_ONE,
    EnableFreeze := FALSE,                          // was TRUE: no more g31v8
    // udiLogOptions := DNP3.OutstationLoggingOptions.Freeze,  // commented out
    value := (
        baseType := DNP3.AnyNumberType.TYPE_LREAL,
        isPtr := TRUE,
        u := (p := (pLREAL := ADR(anlgInData1)))),
    enableWriteDeadband := TRUE
),
		(
			Description := 'MyAnlgIn_2',
			number:= 2, // choose number
			EventClass := DNP3.Constants.TMWDEFS_CLASS_MASK_TWO
		)
	];
	grpAI : DNP3.GroupAnalogInputs := (aPoints := ADR(anlgIns), numPoints := 8);
	dataModel : DNP3.OutstationDataModel := (groupAnalogInputs := grpAI);
END_VAR
""".replace(u"\r", u"")


def test_dnp3_model():
    from dnp3_model import list_points, edit_points

    print("DNP3 model")
    listing = list_points(_DNP3_EXAMPLE)
    check("one point array", [a["variable"] for a in listing["arrays"]], [u"anlgIns"])
    array = listing["arrays"][0]
    check("array header", (array["pointType"], array["block"], array["lower"], array["upper"], array["size"],
                           array["initialized"], array["editable"], array["reason"]),
          (u"AnalogInput", u"VAR_INPUT", 0, 7, 8, 2, True, None))
    first, second = array["points"]
    check("point numbers", (first["index"], first["number"], second["index"], second["number"]), (0, 0, 1, 2))
    check("point descriptions", (first["description"], second["description"]), (u"MyAnlgIn_1", u"MyAnlgIn_2"))
    check("field names", [f[0] for f in first["fields"]],
          [u"Description", u"Number", u"EventClass", u"EnableFreeze", u"value", u"enableWriteDeadband"])
    check("comments stripped", first["fields"][3], [u"EnableFreeze", u"FALSE"])
    check("nested expression intact", first["fields"][4][1],
          u"(baseType := DNP3.AnyNumberType.TYPE_LREAL, isPtr := TRUE, u := (p := (pLREAL := ADR(anlgInData1))))")
    check("lower-case field name", [f[0] for f in second["fields"]], [u"Description", u"number", u"EventClass"])
    check("group", listing["groups"], [{"variable": u"grpAI", "groupType": u"DNP3.GroupAnalogInputs",
                                         "pointsArray": u"anlgIns", "numPoints": 8}])
    check("data model", listing["dataModels"],
          [{"variable": u"dataModel", "type": u"DNP3.OutstationDataModel",
            "fields": [[u"groupAnalogInputs", u"grpAI"]]}])
    check("no warnings", listing["warnings"], [])
    mismatch = list_points(_DNP3_EXAMPLE.replace(u"numPoints := 8", u"numPoints := 6"))
    check("numPoints warning", len(mismatch["warnings"]), 1)
    outstation = list_points(u"VAR\n\tos : DNP3.Outstation;\nEND_VAR\n")
    check("outstation", outstation["outstations"], [{"variable": u"os", "type": u"DNP3.Outstation"}])

    code = u"VAR\n\tbi : ARRAY[0..199] OF DNP3.BinaryInput;\n\tbo : ARRAY[0..1] OF binaryoutput;\nEND_VAR\n"
    coded = list_points(code)["arrays"]
    check("code-filled array", [(a["pointType"], a["initialized"], a["editable"], a["size"]) for a in coded],
          [(u"BinaryInput", 0, False, 200), (u"BinaryOutput", 0, False, 2)])
    try:
        edit_points(code, u"bi", add=[{"fields": {"Number": 1}}])
        check("code-filled edit raises", False, True)
    except ValueError as error:
        check("code-filled edit raises", u"pou_update" in str(error), True)
    try:
        edit_points(_DNP3_EXAMPLE, u"nope", remove=[{"number": 0}])
        check("unknown variable raises", False, True)
    except ValueError:
        check("unknown variable raises", True, True)

    # add without Number
    text, report = edit_points(_DNP3_EXAMPLE, u"ANLGINS", add=[{"fields": {"Description": u"'MyAnlgIn_3'"}}])
    check("add report", (report["added"], report["size"], report["groupsUpdated"], len(report["notes"])),
          ([3], 9, [u"grpAI"], 2))
    last_end = _DNP3_EXAMPLE.index(u"\t\t)\n\t];") + 3
    body = _DNP3_EXAMPLE.index(u"MyAnlgIn_1")
    check("add keeps old text", text[body:].startswith(_DNP3_EXAMPLE[body:last_end] + u","), True)
    check("add bounds and numPoints", (u"ARRAY[0..8] OF DNP3.AnalogInput" in text, u"numPoints := 9" in text),
          (True, True))
    added = list_points(text)["arrays"][0]["points"][2]
    check("added point", (added["index"], added["number"], added["description"]), (2, 3, u"MyAnlgIn_3"))

    # update by number
    text, report = edit_points(_DNP3_EXAMPLE, u"anlgIns", update=[
        {"number": 2, "fields": {"eventclass": u"DNP3.Constants.TMWDEFS_CLASS_MASK_ONE", "Priority": u"3"}}])
    point = list_points(text)["arrays"][0]["points"][1]
    check("update fields", point["fields"],
          [[u"Description", u"'MyAnlgIn_2'"], [u"number", u"2"],
           [u"EventClass", u"DNP3.Constants.TMWDEFS_CLASS_MASK_ONE"], [u"Priority", u"3"]])
    check("update report", (report["updated"], report["size"], report["groupsUpdated"]), ([2], 8, []))
    split = _DNP3_EXAMPLE.index(u"\t\t(\n\t\t\tDescription := 'MyAnlgIn_2'")
    check("untouched element identical", text[:split], _DNP3_EXAMPLE[:split])

    # removeFields
    text, _ = edit_points(_DNP3_EXAMPLE, u"anlgIns", update=[
        {"number": 0, "removeFields": [u"enableWriteDeadband", u"ENABLEFREEZE"]}])
    point = list_points(text)["arrays"][0]["points"][0]
    check("removeFields", [f[0] for f in point["fields"]], [u"Description", u"Number", u"EventClass", u"value"])
    check("removeFields keeps other comments", u"commented out" in text and u"was TRUE" not in text, True)

    # remove by index
    text, report = edit_points(_DNP3_EXAMPLE, u"anlgIns", remove=[{"index": 0}])
    after = list_points(text)
    check("remove by index", ([p["number"] for p in after["arrays"][0]["points"]], report["removed"]), ([2], [0]))
    check("remove rewrites bounds and numPoints",
          (after["arrays"][0]["upper"], after["groups"][0]["numPoints"], report["size"]), (6, 7, 7))
    check("remove keeps comment", u"// choose number" in text, True)
    check("remove changes only the array", text.replace(text[text.index(u"anlgIns"):text.index(u"grpAI")], u"")
          == _DNP3_EXAMPLE.replace(_DNP3_EXAMPLE[_DNP3_EXAMPLE.index(u"anlgIns"):_DNP3_EXAMPLE.index(u"grpAI")],
                                   u"").replace(u"numPoints := 8", u"numPoints := 7"), True)

    # errors
    for label, kwargs in (("duplicate on add", {"add": [{"fields": {"Number": 2}}]}),
                          ("duplicate on update", {"update": [{"number": 0, "fields": {"Number": u"2"}}]}),
                          ("unknown selector", {"remove": [{"number": 99}]}),
                          ("remove all", {"remove": [{"number": 0}, {"number": 2}]})):
        try:
            edit_points(_DNP3_EXAMPLE, u"anlgIns", **kwargs)
            check(label + " raises", False, True)
        except ValueError:
            check(label + " raises", True, True)

    # comments and strings that look like syntax, CRLF
    tricky = (u"VAR\n\tbi : ARRAY[0..3] OF dnp3.binaryinput := [\n"
              u"\t\t(Description := 'a,(b', Number := 5), // oops ), and , here\n"
              u"\t\t(* block ), [ comment *)\n"
              u"\t\t(Description := \"x]y\", Number := 6)\n\t];\nEND_VAR\n")
    points = list_points(tricky)["arrays"][0]
    check("tricky parse", (points["pointType"], [(p["number"], p["description"]) for p in points["points"]]),
          (u"BinaryInput", [(5, u"a,(b"), (6, u"x]y")]))
    crlf = tricky.replace(u"\n", u"\r\n")
    text, report = edit_points(crlf, u"bi", add=[{"fields": {"Description": u"'c'"}}], remove=[{"number": 5}])
    check("crlf preserved", (u"\n" in text.replace(u"\r\n", u""), report["added"], report["size"]), (False, [7], 4))
    check("crlf result", [p["number"] for p in list_points(text)["arrays"][0]["points"]], [6, 7])
    check("bare dnp3 name only when exact", list_points(u"VAR\n\tx : ARRAY[0..1] OF AnalogInputs;\nEND_VAR\n")["arrays"], [])


def test_online_helpers():
    import online_api

    print("Online helpers")
    check("ip from address", online_api._ip_of(u"0C47.1000.2DDC.7F00.0001"), u"127.0.0.1:11740")
    check("ip from LAN address", online_api._ip_of(u"3001.1000.2DDC.C0A8.0037"), u"192.168.0.55:11740")
    check("no ip", online_api._ip_of(u"0001"), None)
    # The device keeps the values of earlier settings; the tracking mode says which one is used.
    address = u"0301.1000.2DDC.C0A8.000A"
    stored = {"scanned_ip_address_and_port": u"127.0.0.1:11742", "device_name": u"plc"}

    def target(mode, address, settings):
        found = online_api.connection_target(mode, address, settings)
        return found["connectBy"], found["address"], found["ipAddress"], found["deviceName"]

    check("connects by ip", target(u"IPAddressTcp", address, stored), ("ipAddress", None, u"127.0.0.1:11742", None))
    check("default port is added", target(u"IPAddressTcp", address, {"scanned_ip_address_and_port": u"127.0.0.1"}),
          ("ipAddress", None, u"127.0.0.1:11740", None))
    check("connects by address", target(u"Dummy", address, stored), ("address", address, u"192.168.0.10:11740", None))
    check("connects by name", target(u"Name", address, stored), ("deviceName", None, None, u"plc"))
    check("engine without tracking mode", target(None, address, stored), (None, address, u"192.168.0.10:11740", None))
    check("no connection set", target(u"Dummy", None, {}), (None, None, None, None))
    check("operating flags", online_api.operation_flags(u"program_loaded, bootproject_valid"),
          [u"program_loaded", u"bootproject_valid"])
    check("numeric operating flags", online_api.operation_flags(4097),
          [u"program_loaded", u"bootproject_valid"])
    c = online_api.classify_login_failure
    check("login: no user on plc", c([u"Add Device User - The device has no user yet"], u"", True), online_api.USER_MISSING)
    check("login: asked, nothing stored", c([u"Device user logon: enter user name and password"], u"", False), online_api.LOGIN_REQUIRED)
    check("login: asked, stored rejected", c([u"Login to device"], u"", True), online_api.LOGIN_INVALID)
    check("login: refused without dialog", c([], u"Authentication failed", True), online_api.LOGIN_INVALID)
    check("login: other failure", c([], u"Timeout while connecting", True), None)
    # As CODESYS 3.5 SP22 reports it when the PLC refuses a weak first-user password.
    check("login: password policy", c([], u"Exception: Login failed: Unable to connect to the device for item "
          u"'Device.Application' due to the following reason: Password does not fulfill the password policy "
          u"requirements.Do you want to continue with the items?", True), online_api.PASSWORD_POLICY)
    check("login: policy label in dialog is not a refusal",
          c([u"Add Device User: Password policy Default group Confirm password"], u"", True), online_api.USER_MISSING)
    check("app prefix dropped", online_api.strip_application(u"Application.PLC_PRG.x", u"Application"), u"PLC_PRG.x")
    check("app prefix case", online_api.strip_application(u" application.GVL.x ", u"Application"), u"GVL.x")
    check("no app prefix", online_api.strip_application(u"PLC_PRG.x", u"Application"), u"PLC_PRG.x")
    check("numeric operating flags as text", online_api.operation_flags(u"4097"),
          [u"program_loaded", u"bootproject_valid"])


def test_dialog_guard():
    import dialog_guard

    print("Dialog guard")
    with dialog_guard.DialogGuard() as guard:
        pass
    check("no-op outside CODESYS", (guard.messages, guard._thread), ([], None))
    check("no window to post to", dialog_guard._post(0, dialog_guard.WM_CLOSE), False)


def test_codesys_internals():
    print("[codesys internals]")
    import codesys_internals as ci
    check("number dec", ci.parse_number(u"316960"), 316960)
    check("number 0x", ci.parse_number(u"0x4D60C"), 0x4D60C)
    check("number 16#", ci.parse_number(u"16#4D_60C"), 0x4D60C)
    check("number h", ci.parse_number(u"4D60Ch"), 0x4D60C)
    check("number bare hex", ci.parse_number(u"4D60C"), 0x4D60C)
    check("log line", ci.parse_code_position(u"Exception: AccessViolation, Area: 3, Offset: 0x4D60C (PLC_PRG)"), (3, 0x4D60C))
    check("log line upper", ci.parse_code_position(u"AREA=3 OFFSET=16#10"), (3, 16))
    check("no address", ci.parse_code_position(u"Application started"), None)
    check("runtime source position", ci.parse_code_position(
        u"*SOURCEPOSITION* App=[<app>Application</app>] area=<area>3</area>, offset=<off>691967</off>"), (3, 691967))
    check("position text", ci.parse_position_text(u"Line 12, Column 1 (Impl)"),
          {"line": 12, "column": 1, "section": u"implementation"})
    check("position text decl", ci.parse_position_text(u"Line 3 (Decl)")["section"], u"declaration")
    check("library by title", ci.library_matches(u"dnp3, 2.0.0.0 (codesys)", u"DNP3"), True)
    check("library other", ci.library_matches(u"cmpdnp3 implementation, 2.0.0.0 (codesys gmbh)", u"DNP3"), False)
    check("wildcard", ci.wildcard(u"AnalogInput", u"*input"), True)
    check("substring", ci.wildcard(u"AnalogInput", u"log"), True)
    entry = ci.normalize_log_entry({"ID": 7, "Severity": 8, "ComponentName": u" CmpApp ",
                                    "Info": u" Exception: AccessViolation "})
    check("log entry", (entry["id"], entry["severity"], entry["component"], entry["text"]),
          (7, u"exception", u"CmpApp", u"Exception: AccessViolation"))
    check("severity warning", ci.severity_name(2), u"warning")
    check("severity by name", ci.severity_name(u"LOG_ERROR"), u"error")

    import dnp3_model
    base = (u"FUNCTION_BLOCK X\nVAR_INPUT\n\tbinIns : ARRAY[0..1] OF DNP3.BinaryInput := "
            u"[(Description := 'a', Number := 0), (Description := 'b', Number := 1)];\n"
            u"\tnumBinIns : UINT := %s;\n"
            u"\tgrpBinIns : DNP3.GroupBinaryInputs := (aPoints:=ADR(binIns), numPoints:=numBinIns);\nEND_VAR\n")
    text, report = dnp3_model.edit_points(base % u"2", u"binIns", add=[{"fields": {"Description": u"'c'"}}])
    check("count constant rewritten", u"numBinIns : UINT := 3;" in text and report["groupsUpdated"] == [u"grpBinIns"], True)
    text, report = dnp3_model.edit_points(base % u"SIZEOF(binIns) / SIZEOF(binIns[0])", u"binIns",
                                          add=[{"fields": {"Description": u"'c'"}}])
    check("count constant follows sizeof", any(u"follows the array size" in n for n in report["notes"]), True)


def test_session_host():
    """Runs the real host as a process, without CODESYS: only the queue protocol is checked."""
    import json
    import shutil
    import subprocess
    import tempfile
    import time

    print("[session host]")
    root = tempfile.mkdtemp()
    path = lambda name: os.path.join(root, name)

    def submit(name, request):
        with open(path(name + ".tmp"), "w") as handle:
            handle.write(request if isinstance(request, str) else json.dumps(request))
        os.rename(path(name + ".tmp"), path(name + ".req.json"))

    def wait_for(name):
        deadline = time.time() + 20
        while time.time() < deadline:
            if os.path.exists(path(name)):
                return True
            time.sleep(0.05)
        return False

    with open(path("config.json"), "w") as handle:
        json.dump({"queueDirectory": root, "readyPath": path("host.ready"), "pollIntervalMs": 20}, handle)
    with open(os.devnull, "w") as quiet:
        host = subprocess.Popen([sys.executable, os.path.join(_HERE, "session_host.py"), path("config.json")],
                                stdout=quiet, stderr=quiet)
    try:
        check("reports ready", wait_for("host.ready"), True)

        submit("a", {"script": "no_such_script.py", "resultPath": path("a.res.json")})
        check("answers a request", wait_for("a.res.json"), True)
        check("answered request is not flagged", os.path.exists(path("a.req.json.unanswered")), False)

        submit("b", {"script": "no_such_script.py", "resultPath": os.path.join(root, "missing", "b.res.json")})
        check("undeliverable result is flagged", wait_for("b.req.json.unanswered"), True)

        submit("c", "not json")
        check("unreadable request is flagged", wait_for("c.req.json.unanswered"), True)

        submit("d", {"script": "__shutdown__", "resultPath": path("d.res.json")})
        check("still serves and stops", (wait_for("d.res.json"), host.wait()), (True, 0))
    finally:
        if host.poll() is None:
            host.kill()
        shutil.rmtree(root, ignore_errors=True)


def main():
    for test in (test_gvl, test_struct, test_enum, test_alias, test_pou_kind, test_round_trips,
                 test_name_filter, test_search, test_interval, test_duplicates, test_libraries, test_recipes,
                 test_message_position, test_telecontrol_append, test_codesys_telecontrol,
                 test_dialog_guard, test_declaration_edit, test_dnp3_model, test_online_helpers,
                 test_codesys_internals, test_session_host):
        test()

    print("")
    if FAILURES:
        print("%d check(s) FAILED: %s" % (len(FAILURES), ", ".join(FAILURES)))
        return 1

    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
