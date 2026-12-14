# -*- coding: utf-8 -*-
"""
GET/POST /build-properties

Build properties of a project object (Properties > Build: compiler defines, exclude from
build, external, link always, enable system call) or, with target "project", the project
compiler defines (Project Settings > Compile options). Values that are passed are set and
the project saved.
"""

from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from mcp_io import log, require
from codesys_api import Application

from codesys_api import object_name, _children, _same_name

PROPERTIES = (
    ("compilerDefines", "compiler_defines"),
    ("excludeFromBuild", "exclude_from_build"),
    ("external", "external"),
    ("linkAlways", "link_always"),
    ("enableSystemCall", "enable_system_call"),
)


def _find(project, target):
    parts = [p for p in target.replace(u"\\", u"/").split(u"/") if p]
    matches = []

    def walk(parent, prefix):
        for child in _children(parent):
            name = object_name(child)
            path = name if not prefix else prefix + u"/" + name
            if _same_name(path, target) or (len(parts) == 1 and _same_name(name, target)):
                matches.append((child, path))
            walk(child, path)

    walk(project.Object, u"")
    if not matches:
        raise LookupError("No object '%s' in the project. Use a name or path from structure." % target)
    if len(matches) > 1:
        raise ValueError("'%s' is ambiguous: %s. Pass the full path." % (target, u", ".join(p for _, p in matches)))
    return matches[0]


def _read(properties):
    result = {}
    for key, name in PROPERTIES:
        try:
            valid = getattr(properties, name + "_is_valid")
        except Exception:
            valid = True
        if not valid:
            continue
        try:
            value = getattr(properties, name)
            result[key] = value if isinstance(value, bool) else (u"" if value is None else str(value))
        except Exception:
            pass
    return result


def handler(request):
    project_path = require(request, "projectPath")
    target = require(request, "target")
    changes = request.get("changes") or {}

    project = Application().OpenProject(project_path)

    if target.strip().lower() == u"project":
        settings = project.Object.project_settings
        before = {"compilerDefines": str(settings.project_defines or u"")}
        unknown = [k for k in changes if k != "compilerDefines"]
        if unknown:
            raise ValueError("The project level only has compilerDefines (got %s)." % u", ".join(unknown))
        if "compilerDefines" in changes:
            settings.project_defines = changes["compilerDefines"] or u""
            project.Save()
        after = {"compilerDefines": str(settings.project_defines or u"")}
        return {"target": u"project", "path": None, "previous": before, "properties": after,
                "saved": bool(changes)}

    obj, path = _find(project, target)
    try:
        properties = obj.build_properties
    except Exception as ex:
        raise ValueError("'%s' has no build properties (%s)." % (path, mcp_io._describe(ex)))

    before = _read(properties)
    names = dict(PROPERTIES)
    for key, value in changes.items():
        if key not in names:
            raise ValueError("Unknown build property '%s'. Use: %s" % (key, u", ".join(names)))
        if key not in before:
            raise ValueError("'%s' does not support %s." % (path, key))
    for key, value in changes.items():
        log("Setting %s of '%s' to %r" % (key, path, value))
        setattr(properties, names[key], value)
    if changes:
        project.Save()
    return {"target": target, "path": path, "previous": before, "properties": _read(properties),
            "saved": bool(changes)}


mcp_io.run(handler)
