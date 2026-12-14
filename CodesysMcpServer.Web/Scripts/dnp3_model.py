# -*- coding: utf-8 -*-
"""
List and edit CODESYS DNP3 outstation points declared in Structured Text.

    list_points(text)                                              -> dict
    edit_points(text, variable, add=None, update=None, remove=None) -> (new_text, report)

With CODESYS DNP3 SL the points of an outstation are elements of arrays of DNP3 library types
(DNP3.AnalogInput, DNP3.BinaryInput, ...) initialised in a declaration:

    anlgIns : ARRAY[0..7] OF DNP3.AnalogInput := [ (Description := 'x', Number := 0), (...) ];
    grpAI   : DNP3.GroupAnalogInputs := (aPoints := ADR(anlgIns), numPoints := 8);

list_points reports every such array (with its points and their fields), the DNP3.Group*
variables that point at them, the DNP3.OutstationDataModel variables and the outstation
variables. Arrays declared without an initializer (filled by code at runtime) are listed but
are not editable.

edit_points adds, updates and removes elements of one such array as text edits: untouched
elements keep their exact text (comments and formatting included), the array's upper bound and
the numPoints of every group referring to the array are rewritten to match.

Pure text: runs under IronPython 2.7 and CPython 3 (selftest).
"""

from __future__ import print_function

import re

from codesys_api import StText, find_var_blocks, _split_statements, _VARIABLE_RE, _squash

POINT_TYPES = (u"AnalogInput", u"AnalogOutput", u"BinaryInput", u"BinaryOutput", u"BinaryCounter",
               u"DoubleBitInput", u"OctetString", u"FrozenCounter", u"FrozenAnalogInput",
               u"AnalogInputDeadband")

_POINT_LOOKUP = dict((name.lower(), name) for name in POINT_TYPES)

_INT_RE = re.compile(r"^[+-]?\d+$")
_NAME_RE = re.compile(r"^[A-Za-z_][\w.]*$")
_ARRAY_RE = re.compile(
    r"^ARRAY\s*\[\s*(?P<lo>[^\],]+?)\s*\.\.\s*(?P<hi>[^\],]+?)\s*\]\s*OF\s+(?P<elem>[A-Za-z_][\w.]*)\s*$",
    re.IGNORECASE)
_GROUP_TYPE_RE = re.compile(r"^DNP3\.Group\w*$", re.IGNORECASE)
_DNP3_TYPE_RE = re.compile(r"^DNP3\.\w+$", re.IGNORECASE)
_ADR_RE = re.compile(r"^ADR\(\s*([A-Za-z_]\w*)\s*(?:\[\s*0\s*\])?\s*\)$", re.IGNORECASE)

_QUOTES = u"'\""
_OPENERS = u"([{"
_CLOSERS = u")]}"


# ===========================================================================
# Low-level scanning (all on the comment-masked text; strings are kept verbatim)
# ===========================================================================

def _skip_string(text, index):
    """Index just after the string literal starting at `index` (ST escape character: $)."""
    quote = text[index]
    index += 1
    length = len(text)
    while index < length:
        if text[index] == u"$":
            index += 2
            continue
        if text[index] == quote:
            return index + 1
        index += 1
    return length


def _find_outside_strings(text, token):
    index = 0
    length = len(text)
    while index < length:
        if text[index] in _QUOTES:
            index = _skip_string(text, index)
            continue
        if text.startswith(token, index):
            return index
        index += 1
    return -1


def _match_close(masked, open_index):
    """Index of the bracket closing the one at `open_index`, or -1."""
    depth = 0
    index = open_index
    length = len(masked)
    while index < length:
        char = masked[index]
        if char in _QUOTES:
            index = _skip_string(masked, index)
            continue
        if char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def _trim(masked, start, end):
    while start < end and masked[start].isspace():
        start += 1
    while end > start and masked[end - 1].isspace():
        end -= 1
    return start, end


def _split_top(masked, start, end):
    """Spans (trimmed, non-empty) of the comma separated items in masked[start:end]."""
    spans = []
    depth = 0
    index = start
    item = start
    while index < end:
        char = masked[index]
        if char in _QUOTES:
            index = min(_skip_string(masked, index), end)
            continue
        if char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
        elif char == u"," and depth == 0:
            s, e = _trim(masked, item, index)
            if e > s:
                spans.append((s, e))
            item = index + 1
        index += 1
    s, e = _trim(masked, item, end)
    if e > s:
        spans.append((s, e))
    return spans


def _compact(text):
    """Trimmed expression; whitespace runs that contain a line break become one space."""
    text = text.strip()
    out = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char in _QUOTES:
            stop = _skip_string(text, index)
            out.append(text[index:stop])
            index = stop
            continue
        if char.isspace():
            stop = index
            while stop < length and text[stop].isspace():
                stop += 1
            run = text[index:stop]
            if u"\n" in run or u"\r" in run:
                previous = out[-1][-1:] if out else u""
                following = text[stop:stop + 1]
                if previous not in u"([" and following not in u")]":
                    out.append(u" ")
            else:
                out.append(run)
            index = stop
            continue
        out.append(char)
        index += 1
    return u"".join(out)


def _int(text):
    text = (text or u"").strip()
    return int(text) if _INT_RE.match(text) else None


def _unquote(expr):
    """The string value of a quoted ST literal, or None when it is not one."""
    if len(expr) >= 2 and expr[0] in _QUOTES and expr[-1] == expr[0]:
        body = expr[1:-1]
        out = []
        index = 0
        mapping = {u"N": u"\n", u"n": u"\n", u"R": u"\r", u"r": u"\r", u"T": u"\t", u"t": u"\t"}
        while index < len(body):
            if body[index] == u"$" and index + 1 < len(body):
                out.append(mapping.get(body[index + 1], body[index + 1]))
                index += 2
                continue
            out.append(body[index])
            index += 1
        return u"".join(out)
    return None


def _text(value):
    if value is None:
        raise ValueError("A field expression must not be null.")
    if value is True:
        return u"TRUE"
    if value is False:
        return u"FALSE"
    return u"%s" % (value,)


def _point_type(name):
    """Canonical DNP3 point type for 'DNP3.X' (any case) or a bare exact type name, else None."""
    name = name.strip()
    lowered = name.lower()
    if lowered.startswith(u"dnp3."):
        lowered = lowered[5:]
    return _POINT_LOOKUP.get(lowered)


# ===========================================================================
# Declarations
# ===========================================================================

def _declarations(st):
    """Every variable statement as dict(names, kind, type_text, type_start, init(span|None))."""
    masked = st.masked
    found = []
    for kind, _qualifiers, body_start, body_end in find_var_blocks(st):
        for chunk, span_start, span_end in _split_statements(st, body_start, body_end):
            match = _VARIABLE_RE.match(chunk)
            if not match:
                continue
            region = masked[span_start:span_end]
            base = span_start + (len(region) - len(region.lstrip()))
            rest = match.group("rest")
            rest_start = base + match.start("rest")
            assign = _find_outside_strings(rest, u":=")
            type_part = rest if assign < 0 else rest[:assign]
            init = None
            if assign >= 0:
                s, e = _trim(masked, rest_start + assign + 2, base + len(chunk))
                if e > s:
                    init = (s, e)
            found.append({
                "names": [n.strip() for n in match.group("names").split(u",") if n.strip()],
                "kind": kind,
                "type_text": type_part.rstrip(),
                "type_start": rest_start,
                "init": init,
            })
    return found


def _parse_element(masked, start, end):
    """A '(name := expr, ...)' initializer; fields is None when it is not one."""
    element = {"start": start, "end": end, "open": None, "close": None, "fields": None,
               "number": None, "description": None}
    if masked[start] != u"(" or _match_close(masked, start) != end - 1:
        return element
    fields = []
    for fs, fe in _split_top(masked, start + 1, end - 1):
        piece = masked[fs:fe]
        assign = _find_outside_strings(piece, u":=")
        name = piece[:assign].strip() if assign >= 0 else u""
        if not _NAME_RE.match(name):
            return element
        expr_start = fs + assign + 2
        while expr_start < fe and masked[expr_start].isspace():
            expr_start += 1
        fields.append({"name": name, "start": fs, "end": fe, "expr_start": expr_start, "expr_end": fe,
                       "expr": _compact(masked[expr_start:fe])})
    element["open"] = start
    element["close"] = end - 1
    element["fields"] = fields
    number = _field(element, u"number")
    if number is not None:
        element["number"] = _int(number["expr"])
    description = _field(element, u"description")
    if description is not None:
        element["description"] = _unquote(description["expr"])
    return element


def _field(element, name):
    wanted = name.lower()
    for field in element["fields"] or []:
        if field["name"].lower() == wanted:
            return field
    return None


def _array_info(decl, masked):
    """Describe a declaration that is a one-dimensional array of DNP3 points, else None."""
    match = _ARRAY_RE.match(decl["type_text"].strip())
    if not match:
        return None
    point_type = _point_type(match.group("elem"))
    if point_type is None:
        return None
    offset = decl["type_start"] + (len(decl["type_text"]) - len(decl["type_text"].lstrip()))
    info = {
        "decl": decl,
        "pointType": point_type,
        "lower": _int(match.group("lo")),
        "upper": _int(match.group("hi")),
        "hi_start": offset + match.start("hi"),
        "hi_end": offset + match.end("hi"),
        "open": None,
        "close": None,
        "elements": None,
    }
    init = decl["init"]
    if init is not None and masked[init[0]] == u"[" and _match_close(masked, init[0]) == init[1] - 1:
        info["open"] = init[0]
        info["close"] = init[1] - 1
        info["elements"] = [_parse_element(masked, s, e) for s, e in _split_top(masked, init[0] + 1, init[1] - 1)]
    return info


def _not_editable(info):
    """Why the array cannot be edited, or None."""
    if info["decl"]["init"] is None:
        return u"it has no initializer"
    if info["lower"] is None or info["upper"] is None:
        return u"its bounds are not integer literals"
    if info["elements"] is None:
        return u"its initializer is not an array literal"
    for element in info["elements"]:
        if element["fields"] is None:
            return u"an element is not a (field := value) initializer"
    return None


def _groups(masked, decls):
    """DNP3.Group* variables whose initializer has aPoints := ADR(<array>)."""
    found = []
    for decl in decls:
        if not _GROUP_TYPE_RE.match(_squash(decl["type_text"])) or decl["init"] is None:
            continue
        element = _parse_element(masked, decl["init"][0], decl["init"][1])
        if element["fields"] is None:
            continue
        points = _field(element, u"aPoints")
        adr = _ADR_RE.match(points["expr"]) if points is not None else None
        if adr is None:
            continue
        num = _field(element, u"numPoints")
        for name in decl["names"]:
            found.append({"variable": name, "groupType": _squash(decl["type_text"]),
                          "pointsArray": adr.group(1),
                          "numPoints": _int(num["expr"]) if num is not None else None,
                          "num_field": num})
    return found


# ===========================================================================
# Listing
# ===========================================================================

def _array_entry(name, info):
    decl = info["decl"]
    lower, upper = info["lower"], info["upper"]
    elements = info["elements"] or []
    reason = _not_editable(info)
    points = []
    seen = {}
    for position, element in enumerate(elements):
        index = (lower if lower is not None else 0) + position
        points.append({
            "index": index,
            "number": element["number"],
            "description": element["description"],
            "fields": [[f["name"], f["expr"]] for f in element["fields"] or []],
        })
        if element["number"] is not None:
            seen.setdefault(element["number"], []).append(index)
    warnings = []
    for number in sorted(seen):
        if len(seen[number]) > 1:
            warnings.append(u"Number %d is used by several points (indexes %s)." % (
                number, u", ".join(str(i) for i in seen[number])))
    return {
        "variable": name,
        "pointType": info["pointType"],
        "block": decl["kind"],
        "lower": lower,
        "upper": upper,
        "size": upper - lower + 1 if lower is not None and upper is not None else None,
        "initialized": len(elements),
        "editable": reason is None,
        "reason": reason,
        "points": points,
        "warnings": warnings,
    }


def list_points(text):
    """Point arrays, groups, data models and outstations declared in `text`."""
    st = StText(text or u"")
    masked = st.masked
    decls = _declarations(st)
    arrays, models, outstations = [], [], []
    for decl in decls:
        info = _array_info(decl, masked)
        type_name = _squash(decl["type_text"])
        for name in decl["names"]:
            if info is not None:
                arrays.append(_array_entry(name, info))
            elif type_name.lower() == u"dnp3.outstationdatamodel":
                fields = []
                if decl["init"] is not None:
                    element = _parse_element(masked, decl["init"][0], decl["init"][1])
                    fields = [[f["name"], f["expr"]] for f in element["fields"] or []]
                models.append({"variable": name, "type": type_name, "fields": fields})
            elif _DNP3_TYPE_RE.match(type_name) and u"outstation" in type_name.lower() \
                    and not _GROUP_TYPE_RE.match(type_name):
                outstations.append({"variable": name, "type": type_name})

    sizes = dict((a["variable"].lower(), a["size"]) for a in arrays)
    groups, warnings = [], []
    for group in _groups(masked, decls):
        groups.append({"variable": group["variable"], "groupType": group["groupType"],
                       "pointsArray": group["pointsArray"], "numPoints": group["numPoints"]})
        size = sizes.get(group["pointsArray"].lower())
        if group["numPoints"] is not None and size is not None and group["numPoints"] != size:
            warnings.append(u"Group '%s' has numPoints %d but array '%s' has %d elements." % (
                group["variable"], group["numPoints"], group["pointsArray"], size))
    return {"arrays": arrays, "groups": groups, "dataModels": models, "outstations": outstations,
            "warnings": warnings}


# ===========================================================================
# Editing
# ===========================================================================

def _apply(text, edits):
    """Apply (start, end, new_text) edits; they must not overlap."""
    ordered = sorted(edits, key=lambda e: (e[0], e[1]), reverse=True)
    limit = len(text)
    for start, end, new in ordered:
        if end > limit:
            raise ValueError("Internal error: overlapping edits.")
        text = text[:start] + new + text[end:]
        limit = start
    return text


def _load(text, variable):
    """(StText, info) of the editable point array `variable`; ValueError otherwise."""
    st = StText(text)
    wanted = (variable or u"").strip().lower()
    found = None
    for decl in _declarations(st):
        if any(n.lower() == wanted for n in decl["names"]):
            found = decl
            break
    if found is None:
        raise ValueError("Variable '%s' is not declared." % variable)
    info = _array_info(found, st.masked)
    if info is None:
        raise ValueError("Variable '%s' is not an array of DNP3 point types (%s)." % (
            variable, u", ".join(POINT_TYPES)))
    if len(found["names"]) > 1:
        raise ValueError("'%s' is declared together with other variables (%s); declare it on its own first." % (
            variable, u", ".join(found["names"])))
    reason = _not_editable(info)
    if reason:
        raise ValueError("Array '%s' cannot be edited: %s. Its points are set in code; "
                         "edit the code with pou_update." % (variable, reason))
    return st, info


def _line_indent(text, position):
    """The whitespace before `position` on its line, or None when other text precedes it."""
    prefix = text[text.rfind(u"\n", 0, position) + 1:position]
    return prefix if not prefix.strip() else None


def _line_end(text, position):
    """Index of the line break ending the line containing `position` (before any \\r)."""
    end = text.find(u"\n", position)
    if end < 0:
        return len(text)
    if end > 0 and text[end - 1] == u"\r":
        end -= 1
    return end


def _delete_item(text, masked, spans, k, open_index, close_index):
    """Edit removing item k of a comma list (with its separator) from text."""
    start, end = spans[k]
    if len(spans) == 1:
        return (open_index + 1, close_index, u"")
    if k == len(spans) - 1:
        return (spans[k - 1][1], end, u"")
    comma = masked.find(u",", end)
    stop = comma + 1
    eol = text.find(u"\n", stop)
    eol = len(text) if eol < 0 else eol
    if not masked[stop:eol].strip() and eol < len(text):
        stop = eol + 1
    while stop < len(text) and text[stop] in u" \t":
        stop += 1
    return (start, stop, u"")


def _insert_after(text, masked, end, indent, new_text, nl):
    """Edits appending ', <new_text>' after the item ending at `end`, on a new line."""
    eol = _line_end(text, end)
    block = nl + indent + new_text
    if eol > end and not masked[end:eol].strip():
        return [(end, end, u","), (eol, eol, block)]
    return [(end, end, u"," + block)]


def _to_int(value, what):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("%s must be an integer, got %r." % (what, value))


def _resolve(info, selector):
    """Positions (in the initializer) matched by {"number": n} or {"index": i}."""
    if not isinstance(selector, dict):
        raise ValueError('A point selector must be an object like {"number": 3} or {"index": 0}.')
    elements = info["elements"]
    if selector.get("number") is not None:
        number = _to_int(selector["number"], "number")
        found = [i for i, e in enumerate(elements) if e["number"] == number]
        if not found:
            raise ValueError("No point with Number %d." % number)
        return found
    if selector.get("index") is not None:
        position = _to_int(selector["index"], "index") - info["lower"]
        if position < 0 or position >= len(elements):
            raise ValueError("No initialized point at index %s." % selector["index"])
        return [position]
    raise ValueError('A point selector needs "number" or "index".')


def _label(info, position):
    element = info["elements"][position]
    return element["number"] if element["number"] is not None else info["lower"] + position


def _items(mapping):
    if mapping is None:
        return []
    if not isinstance(mapping, dict):
        raise ValueError('"fields" must be an object of field name to expression.')
    return [(u"%s" % k, _text(v)) for k, v in mapping.items()]


def _append_fields(text, masked, element, new_fields, nl):
    """Edits adding (name, expr) fields at the end of an element."""
    rendered = [u"%s := %s" % pair for pair in new_fields]
    fields = element["fields"]
    if not fields:
        return [(element["open"] + 1, element["open"] + 1, u", ".join(rendered))]
    last = fields[-1]
    indent = _line_indent(text, last["start"])
    if indent is None or not indent:
        return [(last["end"], last["end"], u"".join(u", " + r for r in rendered))]
    return _insert_after(text, masked, last["end"], indent, (u"," + nl + indent).join(rendered), nl)


def _update_element(text, variable, position, op, nl):
    fields = _items(op.get("fields"))
    removals = op.get("removeFields") or []
    if not fields and not removals:
        raise ValueError('Every entry of update needs "fields" or "removeFields".')

    st, info = _load(text, variable)
    element = info["elements"][position]
    edits, new = [], []
    for name, expr in fields:
        field = _field(element, name)
        if field is not None:
            edits.append((field["expr_start"], field["expr_end"], expr))
        else:
            new.append((name, expr))
    text = _apply(text, edits)

    for name in removals:
        st, info = _load(text, variable)
        element = info["elements"][position]
        field = _field(element, name)
        if field is None:
            raise ValueError("The point has no field '%s'." % name)
        spans = [(f["start"], f["end"]) for f in element["fields"]]
        text = _apply(text, [_delete_item(text, st.masked, spans, element["fields"].index(field),
                                          element["open"], element["close"])])

    if new:
        st, info = _load(text, variable)
        element = info["elements"][position]
        text = _apply(text, _append_fields(text, st.masked, element, new, nl))
    return text


def _render_element(text, info, fields, nl):
    """(indent, element_text) for a new element, styled like the last existing one."""
    elements = info["elements"]
    rendered = [u"%s := %s" % pair for pair in fields]
    if not elements:
        indent = _line_indent(text, info["decl"]["type_start"]) or u""
        inner = indent + u"\t\t"
        indent += u"\t"
        return indent, u"(" + nl + inner + (u"," + nl + inner).join(rendered) + nl + indent + u")"
    last = elements[-1]
    indent = _line_indent(text, last["start"]) or u""
    if u"\n" not in text[last["start"]:last["end"]]:
        return indent, u"(" + u", ".join(rendered) + u")"
    inner = indent + u"\t"
    if last["fields"]:
        inner = _line_indent(text, last["fields"][0]["start"]) or inner
    return indent, u"(" + nl + inner + (u"," + nl + inner).join(rendered) + nl + indent + u")"


def _add_element(text, variable, fields, nl):
    st, info = _load(text, variable)
    indent, element_text = _render_element(text, info, fields, nl)
    elements = info["elements"]
    if not elements:
        return _apply(text, [(info["open"] + 1, info["close"], nl + indent + element_text + nl)])
    return _apply(text, _insert_after(text, st.masked, elements[-1]["end"], indent, element_text, nl))


def edit_points(text, variable, add=None, update=None, remove=None):
    """
    Edit the points of the array `variable`. Order: remove, update, add.

    remove: [{"number": n} | {"index": i}], resolved against the array as it is before the edit.
    update: [{"number"|"index": ..., "fields": {name: expr}, "removeFields": [names]}], resolved
            after the removals.
    add:    [{"fields": {name: expr}}], appended at the end; a missing Number is assigned.

    Returns (new_text, report).
    """
    text = text or u""
    nl = u"\r\n" if u"\r\n" in text else u"\n"
    _st, info = _load(text, variable)
    name = info["decl"]["names"][0]
    lower = info["lower"]
    old_size = info["upper"] - lower + 1
    old_count = len(info["elements"])
    spare = max(0, old_size - old_count)
    report = {"variable": name, "pointType": info["pointType"], "added": [], "updated": [], "removed": [],
              "size": None, "groupsUpdated": [], "notes": []}

    positions = set()
    for selector in remove or []:
        positions.update(_resolve(info, selector))
    for position in sorted(positions):
        report["removed"].append(_label(info, position))
    for position in sorted(positions, reverse=True):
        st, info = _load(text, variable)
        spans = [(e["start"], e["end"]) for e in info["elements"]]
        text = _apply(text, [_delete_item(text, st.masked, spans, position, info["open"], info["close"])])

    for operation in update or []:
        if not isinstance(operation, dict):
            raise ValueError("Every entry of update must be an object.")
        _st, info = _load(text, variable)
        found = _resolve(info, operation)
        if len(found) > 1:
            raise ValueError("The selector matches %d points; use \"index\" to pick one." % len(found))
        report["updated"].append(_label(info, found[0]))
        text = _update_element(text, variable, found[0], operation, nl)

    for item in add or []:
        fields = _items(item.get("fields") if isinstance(item, dict) else None)
        if not fields:
            raise ValueError('Every entry of add needs "fields".')
        _st, info = _load(text, variable)
        numbers = [f for f in fields if f[0].lower() == u"number"]
        if numbers:
            label = _int(numbers[0][1])
            if label is None:
                label = numbers[0][1]
        else:
            existing = [e["number"] for e in info["elements"] if e["number"] is not None]
            label = max(existing) + 1 if existing else 0
            fields.insert(0, (u"Number", u"%d" % label))
            report["notes"].append(u"The added point got Number %d (highest existing Number + 1)." % label)
        text = _add_element(text, variable, fields, nl)
        report["added"].append(label)

    st, info = _load(text, variable)
    count = len(info["elements"])
    if count == 0:
        raise ValueError("The edit would leave '%s' without any point." % name)
    seen = {}
    for position, element in enumerate(info["elements"]):
        if element["number"] is not None:
            seen.setdefault(element["number"], []).append(lower + position)
    duplicates = [u"%d (indexes %s)" % (n, u", ".join(str(i) for i in seen[n]))
                  for n in sorted(seen) if len(seen[n]) > 1]
    if duplicates:
        raise ValueError("Number values must be unique in '%s'; duplicates: %s." % (name, u"; ".join(duplicates)))

    size = count + spare
    if spare:
        report["notes"].append(u"The array declares %d elements but only %d were initialized; the %d "
                               "uninitialized elements were kept." % (old_size, old_count, spare))
    text = _apply(text, [(info["hi_start"], info["hi_end"], u"%d" % (lower + size - 1))])
    report["size"] = size

    st = StText(text)
    edits = []
    for group in _groups(st.masked, _declarations(st)):
        if group["pointsArray"].lower() != name.lower():
            continue
        field = group["num_field"]
        if field is not None and group["numPoints"] is None:
            edit, note = _count_constant(st, text[field["expr_start"]:field["expr_end"]].strip(), name, size,
                                         group["variable"])
            report["notes"].append(note)
            if edit is not None:
                edits.append(edit)
                report["groupsUpdated"].append(group["variable"])
        elif field is None:
            report["notes"].append(u"Group '%s' has no numPoints; left unchanged." % group["variable"])
        elif group["numPoints"] != size:
            edits.append((field["expr_start"], field["expr_end"], u"%d" % size))
            report["groupsUpdated"].append(group["variable"])
    return _apply(text, edits), report


_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _count_constant(st, expression, array, size, group):
    """numPoints given by a name (numBinIns): a variable of this declaration whose initializer
    uses SIZEOF(<array>) follows the array by itself; one initialized with an integer literal is
    rewritten to the new size. Returns (edit or None, note)."""
    if not _IDENTIFIER_RE.match(expression or u""):
        return None, (u"Group '%s' sets numPoints to '%s'; left unchanged - check that it equals %d."
                      % (group, expression, size))
    declaration = re.compile(r"\b" + re.escape(expression) + r"\s*:\s*[^;:=]+:=\s*([^;]+);", re.IGNORECASE)
    match = declaration.search(st.masked)
    if match is None:
        return None, (u"Group '%s' sets numPoints to '%s', declared elsewhere; check that it equals %d."
                      % (group, expression, size))
    initializer = st.raw[match.start(1):match.end(1)].strip()
    squashed = re.sub(r"\s+", u"", initializer).lower()
    if u"sizeof(" + array.lower() + u")" in squashed:
        return None, (u"Group '%s' takes numPoints from '%s' (%s), which follows the array size."
                      % (group, expression, initializer))
    if re.match(r"^\d+$", initializer):
        if int(initializer) == size:
            return None, u"'%s' (numPoints of group '%s') is already %d." % (expression, group, size)
        start = match.start(1) + (len(st.raw[match.start(1):match.end(1)]) - len(st.raw[match.start(1):match.end(1)].lstrip()))
        return (start, start + len(initializer), u"%d" % size), (
            u"'%s' (numPoints of group '%s') was %s and is now %d." % (expression, group, initializer, size))
    return None, (u"Group '%s' takes numPoints from '%s' := %s; left unchanged - check that it equals %d."
                  % (group, expression, initializer, size))


# ---------------------------------------------------------------------------
# Project objects (codesys_api Project wrapper)
# ---------------------------------------------------------------------------

def find_objects(project, name=None):
    """(kind, object) of every POU, GVL and DUT whose declaration mentions DNP3, or the named one."""
    groups = (("pou", project.Pous), ("gvl", project.GVLs), ("dut", project.DUTs))
    if name:
        for kind, collection in groups:
            found = project.Find(collection, name)
            if found is not None:
                return [(kind, found)]
        raise LookupError("No POU, GVL or DUT '%s' in the project." % name)
    found = []
    for kind, collection in groups:
        for item in collection:
            try:
                text = item.GetDeclaration() or u""
            except Exception:
                continue
            if u"dnp3" in text.lower():
                found.append((kind, item))
    return found
