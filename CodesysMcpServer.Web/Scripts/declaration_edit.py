# -*- coding: utf-8 -*-
"""
Edit single variables in a POU or GVL declaration without resending all of it.

    edit_declaration(text, add=[...], update=[...], remove=[...], default_block="VAR")
        -> (new_text, report)

* remove: names. A variable declared on its own is removed with its line (and the comment
  on that line); one declared together with others ("a, b : INT;") is taken out of the list.
* update: {name, type?, initialValue?, comment?}. Rewrites the variable's statement; omitted
  parts are kept ("" clears the initial value or comment).
* add: {name, type, initialValue?, comment?, block?, qualifiers?}. Appended at the end of the
  first block of that kind (VAR, VAR_INPUT, VAR_GLOBAL, ...) whose qualifiers (CONSTANT,
  RETAIN, PERSISTENT) match; a new block is added after the last one when there is none.

Everything else - comments, pragmas, formatting - is left as it was. Pure text: runs under
IronPython 2.7 and CPython 3 (selftest).
"""

from __future__ import print_function

import re

from codesys_api import StText, find_var_blocks, _split_statements, _VARIABLE_RE, _variable_line, _squash

_NAME_RE = re.compile(r"^[A-Za-z_]\w*$")


def _norm_qualifiers(text):
    return u" ".join(sorted(w.upper() for w in (text or u"").split()))


def _statements(text):
    """Every variable statement: dict(name list, kind, qualifiers, start, end, raw)."""
    st = StText(text)
    found = []
    for kind, qualifiers, body_start, body_end in find_var_blocks(st):
        for chunk, span_start, span_end in _split_statements(st, body_start, body_end):
            match = _VARIABLE_RE.match(chunk)
            if not match:
                continue
            offset = span_start + (len(st.masked[span_start:span_end]) - len(st.masked[span_start:span_end].lstrip()))
            names = [n.strip() for n in match.group("names").split(u",") if n.strip()]
            found.append({
                "names": names, "kind": kind, "qualifiers": _norm_qualifiers(qualifiers),
                "start": offset, "end": span_end, "block_end": body_end,
            })
    return st, found


def _find(found, name):
    lowered = name.lower()
    for statement in found:
        for existing in statement["names"]:
            if existing.lower() == lowered:
                return statement, existing
    return None, None


def _line_bounds(text, masked, start, end):
    """Extend [start, end] (end = index of ';') to whole lines when nothing else is on them."""
    line_start = text.rfind(u"\n", 0, start) + 1
    alone_before = not text[line_start:start].strip()
    stop = end + 1 if end < len(text) and text[end:end + 1] == u";" else end
    newline = text.find(u"\n", stop)
    line_end = len(text) if newline < 0 else newline + 1
    if masked[stop:line_end].strip():
        # Another statement follows on the line: drop the blanks between the two as well.
        while stop < len(text) and text[stop] in u" \t":
            stop += 1
        return start, stop
    # Only comments / whitespace after the ';': they go with the variable.
    if alone_before:
        return line_start, line_end
    return start, (len(text) if newline < 0 else newline)


def _remove(text, name):
    st, found = _statements(text)
    statement, existing = _find(found, name)
    if statement is None:
        raise LookupError("Variable '%s' is not declared." % name)
    if len(statement["names"]) > 1:
        # "a, b : INT;" -> drop one name from the list.
        masked = st.masked
        head_end = masked.find(u":", statement["start"])
        names_text = text[statement["start"]:head_end]
        kept = [n for n in statement["names"] if n.lower() != name.lower()]
        trailing = names_text[len(names_text.rstrip()):]
        return text[:statement["start"]] + u", ".join(kept) + trailing + text[head_end:]
    start, end = _line_bounds(text, st.masked, statement["start"], statement["end"])
    return text[:start] + text[end:]


def _update(text, change):
    name = change["name"]
    st, found = _statements(text)
    statement, existing = _find(found, name)
    if statement is None:
        raise LookupError("Variable '%s' is not declared." % name)
    if len(statement["names"]) > 1:
        raise ValueError("'%s' is declared together with %s; remove it and add it again instead." % (
            existing, u", ".join(n for n in statement["names"] if n != existing)))
    chunk = st.masked[statement["start"]:statement["end"]]
    match = _VARIABLE_RE.match(chunk)
    rest = match.group("rest").strip()
    initial = None
    assign = rest.find(u":=")
    if assign >= 0:
        initial = rest[assign + 2:].strip() or None
        rest = rest[:assign].strip()
    comment = st.comment_near(statement["start"], statement["end"])

    new_type = change.get("type") or rest
    new_initial = change.get("initialValue") if change.get("initialValue") is not None else initial
    line = existing
    if match.group("address"):
        line += u" AT " + match.group("address")
    line += u" : " + _squash(new_type)
    if new_initial:
        line += u" := " + str(new_initial).strip()
    line += u";"

    start, end = statement["start"], statement["end"] + 1
    if change.get("comment") is not None:
        # Replace the comment on the same line, if any, with the new one.
        newline = text.find(u"\n", end)
        line_end = len(text) if newline < 0 else newline
        if not st.masked[end:line_end].strip():
            end = line_end
        if change["comment"]:
            line += u" // " + _squash(change["comment"])
    return text[:start] + line + text[end:]


def _indent_of(text, start):
    line_start = text.rfind(u"\n", 0, start) + 1
    prefix = text[line_start:start]
    return prefix if not prefix.strip() else u"\t"


def _add(text, variable, default_block):
    name = (variable.get("name") or u"").strip()
    if not _NAME_RE.match(name):
        raise ValueError("'%s' is not a valid variable name." % name)
    st, found = _statements(text)
    if _find(found, name)[0] is not None:
        raise ValueError("Variable '%s' is already declared." % name)

    kind = (variable.get("block") or default_block).strip().upper()
    qualifiers = _norm_qualifiers(variable.get("qualifiers"))
    line = _variable_line({"name": name, "type": variable.get("type"),
                           "initialValue": variable.get("initialValue"), "comment": variable.get("comment")})

    blocks = [b for b in find_var_blocks(st) if b[0] == kind and _norm_qualifiers(b[1]) == qualifiers]
    if blocks:
        _kind, _q, body_start, body_end = blocks[0]
        in_block = [s for s in found if s["block_end"] == body_end]
        indent = _indent_of(text, in_block[-1]["start"]) if in_block else u"\t"
        # Insert at the start of the END_VAR line.
        line_start = text.rfind(u"\n", 0, body_end) + 1
        if text[line_start:body_end].strip():
            return text[:body_end] + u"\n" + indent + line + u"\n" + text[body_end:]
        return text[:line_start] + indent + line + u"\n" + text[line_start:]

    header = kind + (u" " + qualifiers if qualifiers else u"")
    block = header + u"\n\t" + line + u"\nEND_VAR\n"
    all_blocks = find_var_blocks(st)
    if all_blocks:
        last_end = all_blocks[-1][3]
        end_var = text.find(u"END_VAR", last_end)
        insert = end_var + len(u"END_VAR")
        newline = text.find(u"\n", insert)
        insert = len(text) if newline < 0 else newline + 1
        if insert == len(text) and not text.endswith(u"\n"):
            return text + u"\n" + block
        return text[:insert] + block + text[insert:]
    if text and not text.endswith(u"\n"):
        text += u"\n"
    return text + block


def edit_declaration(text, add=None, update=None, remove=None, default_block=u"VAR"):
    text = text or u""
    report = {"added": [], "updated": [], "removed": []}
    for name in remove or []:
        text = _remove(text, name.strip())
        report["removed"].append(name.strip())
    for change in update or []:
        if not change.get("name"):
            raise ValueError("Every entry of update needs a name.")
        text = _update(text, change)
        report["updated"].append(change["name"])
    for variable in add or []:
        text = _add(text, variable, default_block)
        report["added"].append(variable.get("name"))
    return text, report
