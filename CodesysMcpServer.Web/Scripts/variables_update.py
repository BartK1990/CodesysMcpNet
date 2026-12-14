# -*- coding: utf-8 -*-
"""
POST /variables/update

Adds, changes or removes single variables in the declaration of a POU (or one of its
methods / actions / properties) or a GVL, leaving the rest of the declaration untouched,
then saves the project.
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
from declaration_edit import edit_declaration


def handler(request):
    project_path = require(request, "projectPath")
    name = require(request, "name")

    project = Application().OpenProject(project_path)
    target = project.Find(project.GVLs, name)
    kind = "gvl"
    if target is None:
        target = project.FindPou(name)
        kind = "pou"

    before = target.GetDeclaration() or u""
    after, report = edit_declaration(
        before, add=request.get("add"), update=request.get("update"), remove=request.get("remove"),
        default_block=u"VAR_GLOBAL" if kind == "gvl" else u"VAR")

    log("Updating the declaration of '%s': %s" % (target.Path, report))
    target.SetText(declaration=after)
    project.Save()

    result = {"name": target.Name, "path": target.Path, "kind": kind, "saved": True,
              "declaration": target.GetDeclaration()}
    result.update(report)
    return result


mcp_io.run(handler)
