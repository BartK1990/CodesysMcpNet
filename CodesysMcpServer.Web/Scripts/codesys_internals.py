# -*- coding: utf-8 -*-
"""
CODESYS internals (.NET) that the Scripting Engine does not expose.

- The language model: type signatures of every referenced library, compiled ones included
  (library_types), and the compiled code of an application, which maps a code address
  (area / offset, as an exception reports it) to a POU and a source line (code_position).
- The device logger: the PLC log the IDE shows on the device's Log page (read_device_log).

Everything here goes through the plug-in environments (APEnvironment) of the loaded CODESYS
plug-ins by reflection, so it only works inside CODESYS. The pure helpers at the end
(parse_code_position, parse_position_text, library_matches, wildcard) also run under CPython
for selftest.py. Engine internals differ between versions: every entry point raises a
RuntimeError that says what is missing instead of failing obscurely.
"""

from __future__ import print_function

import fnmatch
import re

try:
    import mcp_io
    from mcp_io import log
except ImportError:  # selftest imports the pure helpers without the script runtime
    mcp_io = None

    def log(message):
        pass


# ---------------------------------------------------------------------------
# Plug-in environments
# ---------------------------------------------------------------------------

_ENVIRONMENTS = (
    ("LibManObject.plugin", "_3S.CoDeSys.LibManObject.APEnvironment"),
    ("Engine.plugin", "_3S.CoDeSys.Engine.APEnvironment"),
)


def _environment_property(name, environments=_ENVIRONMENTS):
    import System
    from System.Reflection import BindingFlags
    flags = BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic
    wanted = dict(environments)
    for assembly in System.AppDomain.CurrentDomain.GetAssemblies():
        type_name = wanted.get(assembly.GetName().Name)
        if not type_name:
            continue
        env = assembly.GetType(type_name)
        prop = env.GetProperty(name, flags) if env is not None else None
        if prop is None:
            continue
        value = prop.GetValue(None, None)
        if value is not None:
            return value
    raise RuntimeError(
        "This CODESYS version does not offer its internal %s to scripts; the operation is not "
        "available." % name)


def language_model():
    return _environment_property("LanguageModelMgr")


def object_manager():
    return _environment_property("ObjectMgr", (("Engine.plugin", "_3S.CoDeSys.Engine.APEnvironment"),))


def online_manager():
    return _environment_property("OnlineMgr", (("Engine.plugin", "_3S.CoDeSys.Engine.APEnvironment"),))


def _text(value):
    return u"" if value is None else u"%s" % value


# ---------------------------------------------------------------------------
# Library types
# ---------------------------------------------------------------------------

# Member lists of a signature, in the order the IDE shows them.
_SECTIONS = (
    ("Inputs", "VAR_INPUT"), ("Outputs", "VAR_OUTPUT"), ("InOuts", "VAR_IN_OUT"),
    ("Constant", "VAR CONSTANT"), ("Statics", "VAR_STAT"), ("Externals", "VAR_EXTERNAL"),
    ("Temps", "VAR_TEMP"), ("Locals", "VAR"),
)


def library_signatures(application=None):
    """Precompiled signatures of all referenced libraries (compiled and source). Builds the
    application once when the precompile information is not there yet."""
    lmm = language_model()
    signatures = [s for s in list(lmm.AllPrecompiledSignatures(True, False)) if _text(s.LibraryPath)]
    if not signatures and application is not None:
        log("No library signatures yet: building '%s' first" % application.get_name())
        application.build()
        signatures = [s for s in list(lmm.AllPrecompiledSignatures(True, False)) if _text(s.LibraryPath)]
    return signatures


def _kind(signature):
    kind = _text(signature.POUType)
    return kind.split(".")[-1] if kind else None


def _type_name(signature):
    return _text(signature.OrgName) or _text(signature.Name)


def _summary(signature):
    return {"name": _type_name(signature), "kind": _kind(signature), "library": _text(signature.LibraryPath)}


def _members(signature):
    sections = {}
    for attribute, section in _SECTIONS:
        try:
            for variable in list(getattr(signature, attribute) or []):
                sections.setdefault(_text(variable.Name).lower(), section)
        except Exception:
            pass
    members = []
    for variable in list(signature.All or []):
        name = _text(variable.OrgName) or _text(variable.Name)
        member = {"name": name, "section": sections.get(_text(variable.Name).lower()), "type": _text(variable.Type)}
        initial = variable.Initial
        if initial is not None:
            member["initial"] = _text(initial)
        comment = _text(variable.Comment).strip()
        if comment:
            member["comment"] = comment
        address = variable.Address
        if address is not None:
            member["address"] = _text(address)
        attributes = _visible_attributes(variable.Attributes)
        if u"property" in [a.lower() for a in attributes]:
            member["section"] = u"PROPERTY"
            attributes = [a for a in attributes if a.lower() not in (u"property", u"get", u"set")]
        if attributes:
            member["attributes"] = attributes
        members.append(member)
    return members


def _visible_attributes(attributes):
    """Attributes worth showing: CODESYS's internal ones ('NORMAL__COMMENT, message_guid, ...)
    are dropped."""
    shown = []
    for attribute in list(attributes or []):
        text = _text(attribute).strip()
        if not text or text.startswith(u"'") or text.lower() in (u"message_guid",):
            continue
        shown.append(text)
    return shown


def _describe_type(signature):
    info = _summary(signature)
    base = signature.BaseSignature
    if base is not None:
        info["extends"] = _text(base)
    interfaces = [i for i in list(signature.Interfaces or []) if i is not None]
    if interfaces:
        info["implements"] = [_text(i) for i in interfaces]
    attributes = _visible_attributes(signature.Attributes)
    if attributes:
        info["attributes"] = attributes
    info["members"] = _members(signature)
    subs = []
    for sub in list(signature.SubSignatures or []):
        if sub is None:
            continue
        entry = {"name": _type_name(sub), "kind": _kind(sub)}
        try:
            entry["members"] = _members(sub)
        except Exception:
            pass
        subs.append(entry)
    if subs:
        info["methodsAndProperties"] = subs
    return info


def _add_inherited(result, signature, signatures):
    """Members of the base types (EXTENDS chain), each marked with inheritedFrom."""
    by_name = {}
    for candidate in signatures:
        by_name.setdefault(_text(candidate.Name).lower(), []).append(candidate)
    seen = set([_text(signature.Name).lower()])
    current = signature
    for _ in range(16):
        base = current.BaseSignature
        if base is None:
            return
        name = _text(base).rpartition(u".")[2].lower()
        if name in seen:
            return
        seen.add(name)
        candidates = by_name.get(name) or []
        same = [c for c in candidates if _text(c.LibraryPath) == _text(current.LibraryPath)]
        current = (same or candidates or [None])[0]
        if current is None:
            result.setdefault("notes", []).append("Base type '%s' is not in a referenced library." % _text(base))
            return
        known = set(m["name"].lower() for m in result["members"])
        for member in _members(current):
            if member["name"].lower() not in known:
                member["inheritedFrom"] = _type_name(current)
                result["members"].append(member)


def library_types(application, library=None, type_name=None, pattern=None, offset=0, max_types=200):
    """
    Types of the referenced libraries (compiled libraries included), from the precompiled
    signatures. Without type_name: a page of {name, kind, library}. With it: that type's members
    (name, section, type, initial value, comment), base type, interfaces and methods.
    """
    signatures = library_signatures(application)
    if library:
        signatures = [s for s in signatures if library_matches(_text(s.LibraryPath), library)]
        if not signatures:
            raise LookupError("No referenced library matches '%s'. Call libraries for the list." % library)

    # One entry per (library, type): several applications share the same signatures.
    unique = {}
    for signature in signatures:
        key = (_text(signature.LibraryPath).lower(), _text(signature.Name).lower())
        unique.setdefault(key, signature)
    signatures = sorted(unique.values(), key=lambda s: (_text(s.LibraryPath).lower(), _type_name(s).lower()))

    if type_name:
        qualifier, _, short = type_name.strip().rpartition(u".")
        matches = [s for s in signatures if _text(s.Name).lower() == short.lower()]
        if qualifier and len(matches) > 1:
            narrowed = [s for s in matches if library_matches(_text(s.LibraryPath), qualifier)]
            matches = narrowed or matches
        if not matches:
            raise LookupError("No library type '%s'%s." % (type_name, (" in '%s'" % library) if library else ""))
        result = _describe_type(matches[0])
        _add_inherited(result, matches[0], signatures)
        if len(matches) > 1:
            result["alsoIn"] = sorted(set(_text(s.LibraryPath) for s in matches[1:]))
        return result

    if pattern:
        signatures = [s for s in signatures if wildcard(_type_name(s), pattern)]
    total = len(signatures)
    offset = max(0, int(offset or 0))
    max_types = max(1, min(int(max_types or 200), 2000))
    page = signatures[offset:offset + max_types]
    result = {"total": total, "offset": offset, "types": [_summary(s) for s in page]}
    if offset + len(page) < total:
        result["nextOffset"] = offset + len(page)
    return result


# ---------------------------------------------------------------------------
# Code position (exception area / offset -> POU and line)
# ---------------------------------------------------------------------------

_NO_POSITION = 0xFFFFFFFFFFFF


def _compile_context(application):
    """The compile information of the code on the PLC when CODESYS has it (after a download
    or login), else freshly generated code."""
    lmm = language_model()
    guid = application.guid
    try:
        context = lmm.GetReferenceContextIfAvailable(guid)
        if context is not None:
            return context, "downloaded"
    except Exception as ex:
        log("No reference context: " + _text(ex))
    log("Generating code for '%s' to map the address" % application.get_name())
    application.generate_code()
    return lmm.GetCompileContext(guid), "generated"


def _object_info(project, guid):
    """(script object, path) of the object with that guid, or (None, None)."""
    wanted = _text(guid).lower()

    def walk(parent, path):
        for child in list(parent.get_children()):
            child_path = path + u"/" + child.get_name() if path else child.get_name()
            try:
                if _text(child.guid).lower() == wanted:
                    return child, child_path
            except Exception:
                pass
            found = walk(child, child_path)
            if found[0] is not None:
                return found
        return None, None

    return walk(project, u"")


def code_position(project, application, area, offset):
    """
    The POU and source line at a code address, as the PLC reports it for an exception (area
    and offset). The address is looked up in the compile information of the code on the PLC
    (or in newly generated code, which only matches when the project is unchanged since the
    download).
    """
    context, source = _compile_context(application)
    if context is None:
        raise RuntimeError("CODESYS has no compiled code for '%s'." % application.get_name())
    pou = context.GetPOUByCodePosition(int(area), int(offset))
    if pou is None:
        raise LookupError(
            "No code at area %d, offset %d (0x%X) in the %s code of '%s'. The address may belong "
            "to a library or the runtime, or the project changed since the download."
            % (int(area), int(offset), int(offset), source, application.get_name()))

    result = {"area": int(area), "offset": int(offset), "offsetHex": u"0x%X" % int(offset),
              "codeSource": source, "pou": _text(pou.Name)}
    location = pou.CompiledCode.Location
    relative = int(offset) - int(location.Offset)
    result["offsetInPou"] = relative
    if result["pou"].startswith(u"__"):
        result["note"] = ("Compiler-generated code (%s), not a POU of the project: the exception happened in "
                          "code CODESYS generates around your POUs (initialisation, task calls, implicit checks)."
                          % result["pou"])
        return result

    best = None
    for breakpoint in list(pou.BreakpointList or []):
        position = breakpoint.Position
        if position is None or int(position.Position) == _NO_POSITION:
            continue
        if int(breakpoint.Offset) <= relative and (best is None or int(breakpoint.Offset) > int(best.Offset)):
            best = breakpoint
    if best is None:
        result["note"] = "The address is in the POU's entry code, before its first statement."
        return result

    position = best.Position
    obj, path = _object_info(project, pou.ObjectGuid)
    if path:
        result["object"] = path
    text = None
    try:
        meta = object_manager().GetObjectToRead(project.handle, pou.ObjectGuid)
        text = _text(meta.Object.GetPositionText(position.Position))
    except Exception as ex:
        log("No position text: " + _text(ex))
    parsed = parse_position_text(text) if text else None
    if parsed:
        result["line"] = parsed["line"]
        result["column"] = parsed["column"] + int(position.PositionOffset or 0)
        if parsed.get("section"):
            result["section"] = parsed["section"]
        result["positionText"] = text
        if obj is not None:
            source_text = None
            try:
                if parsed.get("section") == "declaration":
                    source_text = obj.textual_declaration.text
                else:
                    source_text = obj.textual_implementation.text
            except Exception:
                pass
            if source_text:
                lines = source_text.splitlines()
                if 0 < parsed["line"] <= len(lines):
                    result["statement"] = lines[parsed["line"] - 1].strip()
    else:
        result["position"] = int(position.Position)
        result["note"] = "CODESYS gave no line for this position (graphical language or generated code)."
    return result


# ---------------------------------------------------------------------------
# Device log
# ---------------------------------------------------------------------------

def _pump():
    """Let CODESYS process queued work: online-service replies may be delivered on this thread."""
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import Application as FormsApplication
        FormsApplication.DoEvents()
    except Exception:
        pass


def _wait(async_result, seconds):
    import time
    deadline = time.time() + seconds
    while not async_result.IsCompleted:
        if async_result.AsyncWaitHandle.WaitOne(50):
            break
        _pump()
        if time.time() > deadline:
            raise RuntimeError("The PLC did not answer within %d seconds." % seconds)


def _entry_fields(entry):
    """The readable properties of a logger entry, by reflection (names differ between versions)."""
    fields = {}
    entry_type = entry.GetType()
    for owner in [entry_type] + list(entry_type.GetInterfaces()):
        for prop in owner.GetProperties():
            if prop.Name in fields or prop.GetIndexParameters().Length:
                continue
            try:
                fields[prop.Name] = prop.GetValue(entry, None)
            except Exception:
                pass
    if "Severity" not in fields:
        # CODESYS 3.5 SP22 keeps the log class only in a private field (_severity, e.g. "Errors").
        import System
        flags = System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic
        field = entry_type.GetField("_severity", flags)
        if field is not None:
            try:
                fields["Severity"] = _text(field.GetValue(entry))
            except Exception:
                pass
    return fields


def read_device_log(device_guid, logger=None, timeout_seconds=30):
    """
    Entries of a PLC logger (default: the PLC log, "<default>" / the first logger) through the
    device's logger service, as on the device's Log page. The device must be connected.
    Returns (logger names, chosen logger, raw entries as dicts of property name -> value).
    """
    device = online_manager().GetOnlineDevice(device_guid)
    if device is None:
        raise RuntimeError("CODESYS has no online device for this project's PLC.")
    handler = device.CreateLoggerServiceHandler()
    if handler is None:
        raise RuntimeError("The PLC does not offer its log.")
    pending = handler.BeginGetLoggerNames(None, None)
    _wait(pending, timeout_seconds)
    names = [_text(n) for n in list(handler.EndGetLoggerNames(pending) or [])]
    chosen = logger
    if not chosen:
        chosen = next((n for n in names if n.lower() in (u"<default>", u"plclog", u"default")), None) \
            or (names[0] if names else None)
    elif names and chosen not in names:
        match = [n for n in names if n.lower() == chosen.lower()]
        if not match:
            raise LookupError("The PLC has no logger '%s'. Loggers: %s" % (chosen, u", ".join(names)))
        chosen = match[0]
    if not chosen:
        raise RuntimeError("The PLC reports no loggers.")
    import System
    raw, seen, handle = [], set(), 0
    for _ in range(200):
        pending = handler.BeginGetLoggerEntries(None, None, System.UInt32(handle), System.DateTime.MinValue, chosen)
        _wait(pending, timeout_seconds)
        page = [_entry_fields(e) for e in list(handler.EndGetLoggerEntries(pending) or [])]
        fresh = [f for f in page if f.get("EntryHandle") not in seen]
        for fields in fresh:
            seen.add(fields.get("EntryHandle"))
        raw.extend(fresh)
        if not fresh or _end_reached(handler):
            break
        handles = [int(f["EntryHandle"]) for f in fresh if f.get("EntryHandle") is not None]
        if not handles:
            break
        handle = max(handles) + 1
    _add_component_names(handler, raw, timeout_seconds)
    return names, chosen, raw


def _end_reached(handler):
    try:
        return bool(handler.EndIsReached)
    except Exception:
        return True


def _add_component_names(handler, raw, timeout_seconds):
    """CmpID -> ComponentName, asked from the PLC once for all ids."""
    ids = sorted(set(int(f["CmpID"]) for f in raw if f.get("CmpID") is not None and not f.get("ComponentName")))
    if not ids:
        return
    try:
        import System
        pending = handler.BeginGetComponentName(None, None, System.Array[System.UInt32]([System.UInt32(i) for i in ids]))
        _wait(pending, timeout_seconds)
        answer = handler.EndGetComponentName(pending)
    except Exception as ex:
        log("No component names: " + _text(ex))
        return
    by_id = {}
    if answer is not None and hasattr(answer, "Keys"):
        for key in list(answer.Keys):
            try:
                by_id[int(key)] = _text(answer[key])
            except Exception:
                pass
    else:
        by_id = dict((i, _text(n)) for i, n in zip(ids, list(answer or [])) if n)
    for fields in raw:
        name = by_id.get(int(fields["CmpID"])) if fields.get("CmpID") is not None else None
        if name:
            fields["ComponentName"] = name


# ---------------------------------------------------------------------------
# Pure helpers (also used by selftest.py)
# ---------------------------------------------------------------------------

# Property names of the engine's logger entries differ between versions; take the first present.
_FIELDS = (
    ("id", ("ID", "Id", "EntryHandle", "Handle")),
    ("timestamp", ("TimeStamp", "Timestamp", "Time", "DateTime")),
    ("severity", ("Severity", "Class", "ClassId", "LogClass")),
    ("component", ("ComponentName", "Component", "CmpName")),
    ("infoId", ("InfoID", "InfoId", "Info_ID")),
    ("text", ("Info", "Description", "Text", "Message", "InfoText")),
)


LOG_SEVERITIES = ("info", "warning", "error", "exception")


def normalize_log_entry(fields):
    """A logger entry's properties -> {id, timestamp, severity, component, infoId, text}."""
    entry = {}
    for key, candidates in _FIELDS:
        for name in candidates:
            if name in fields and fields[name] is not None:
                entry[key] = fields[name]
                break
    if "timestamp" in entry:
        value = entry["timestamp"]
        try:
            entry["timestamp"] = value.ToString("yyyy-MM-ddTHH:mm:ss.fff")
        except Exception:
            entry["timestamp"] = u"%s" % value
    for key in ("id", "infoId"):
        if key in entry:
            try:
                entry[key] = int(entry[key])
            except Exception:
                entry[key] = u"%s" % entry[key]
    entry["severity"] = severity_name(entry.get("severity"))
    for key in ("component", "text"):
        if key in entry:
            entry[key] = (u"%s" % entry[key]).strip()
    return entry


def severity_name(value):
    """The logger class (LOG_INFO = 1, LOG_WARNING = 2, LOG_ERROR = 4, LOG_EXCEPTION = 8 ...)
    or its name -> info / warning / error / exception."""
    if value is None:
        return u"info"
    text = (u"%s" % value).strip().lower()
    try:
        number = int(value)
    except Exception:
        number = None
    if number is not None:
        if number & 8:
            return u"exception"
        if number & 4:
            return u"error"
        if number & 2:
            return u"warning"
        return u"info"
    for name in ("exception", "error", "warning"):
        if name in text:
            return name
    return u"info"



_NUMBER = r"(16#[0-9A-Fa-f_]+|0[xX][0-9A-Fa-f]+|[0-9A-Fa-f]+[hH]\b|\d+)"
_AREA_RE = re.compile(r"\barea\b\s*[:=#]?\s*" + _NUMBER, re.IGNORECASE)
_OFFSET_RE = re.compile(r"\boffset\b\s*[:=#]?\s*" + _NUMBER, re.IGNORECASE)


def parse_number(text):
    """16#1F, 0x1F, 1Fh, decimal 31 -> int; a bare value with hex letters counts as hex."""
    if text is None:
        return None
    if isinstance(text, int):
        return text
    value = u"%s" % text
    value = value.strip().replace(u"_", u"")
    if not value:
        return None
    lowered = value.lower()
    if lowered.startswith(u"16#"):
        return int(value[3:], 16)
    if lowered.startswith(u"0x"):
        return int(value[2:], 16)
    if lowered.endswith(u"h") and re.match(r"^[0-9a-f]+h$", lowered):
        return int(value[:-1], 16)
    if re.match(r"^\d+$", value):
        return int(value)
    if re.match(r"^[0-9a-f]+$", lowered):
        return int(value, 16)
    raise ValueError("'%s' is not a number (use decimal, 0x.. or 16#..)." % text)


def parse_code_position(text):
    """(area, offset) from a text such as a PLC log line ("... Area: 3, Offset: 0x4D60C ..."),
    or None when it names no area and offset."""
    if not text:
        return None
    # The runtime tags values: "*SOURCEPOSITION* App=[<app>Application</app>] area=<area>3</area>, offset=<off>691967</off>"
    text = re.sub(r"<[^<>]*>", u"", text)
    area = _AREA_RE.search(text)
    offset = _OFFSET_RE.search(text)
    if not area or not offset:
        return None
    return parse_number(area.group(1)), parse_number(offset.group(1))


_POSITION_TEXT_RE = re.compile(r"line\s+(\d+)(?:\s*,\s*column\s+(\d+))?(?:\s*\(([^)]*)\))?", re.IGNORECASE)


def parse_position_text(text):
    """CODESYS's position text ("Line 4, Column 1 (Impl)") -> {line, column, section}."""
    match = _POSITION_TEXT_RE.search(text or u"")
    if not match:
        return None
    where = (match.group(3) or u"").strip().lower()
    section = u"implementation" if where.startswith(u"impl") else (u"declaration" if where.startswith(u"decl") else (where or None))
    return {"line": int(match.group(1)), "column": int(match.group(2) or 1), "section": section}


def library_matches(library_path, wanted):
    """Whether a signature's library ("dnp3, 2.0.0.0 (codesys)") is the one the caller named:
    its title, title and version, or the whole text, case-insensitive."""
    path = (library_path or u"").strip().lower()
    want = (wanted or u"").strip().lower()
    if not want:
        return True
    if path == want:
        return True
    title = path.split(u",")[0].strip()
    if title == want:
        return True
    return path.startswith(want + u",") or path.startswith(want)


def wildcard(name, pattern):
    """Case-insensitive wildcard (*, ?) or, without wildcards, substring match."""
    if not pattern:
        return True
    name = (name or u"").lower()
    pattern = pattern.lower()
    if u"*" in pattern or u"?" in pattern:
        return fnmatch.fnmatchcase(name, pattern)
    return pattern in name
