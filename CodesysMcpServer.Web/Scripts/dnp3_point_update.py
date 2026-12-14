# -*- coding: utf-8 -*-
"""
POST /dnp3/points/update

Adds, changes or removes DNP3 points: elements of one point array (ARRAY[..] OF
DNP3.<PointType> := [...]) in a POU, GVL or DUT declaration. Keeps the array bounds and the
numPoints of the DNP3 groups that point at the array in step, checks that point numbers stay
unique, and saves the project. Untouched points keep their exact text.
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

import dnp3_model


def handler(request):
    project_path = require(request, "projectPath")
    variable = require(request, "variable")
    add = request.get("add") or None
    update = request.get("update") or None
    remove = request.get("remove") or None
    if not (add or update or remove):
        raise ValueError("Pass add, update or remove.")

    project = Application().OpenProject(project_path)
    owners = []
    for kind, item in dnp3_model.find_objects(project, request.get("object")):
        listing = dnp3_model.list_points(item.GetDeclaration() or u"")
        if any(a["variable"].lower() == variable.strip().lower() for a in listing["arrays"]):
            owners.append((kind, item))
    if not owners:
        raise LookupError("No DNP3 point array '%s'%s. Call dnp3_points for the arrays." % (
            variable, (" in '%s'" % request.get("object")) if request.get("object") else ""))
    if len(owners) > 1:
        raise ValueError("'%s' is declared in several objects (%s): pass object." % (
            variable, u", ".join(item.Path for _, item in owners)))

    kind, item = owners[0]
    before = item.GetDeclaration() or u""
    after, report = dnp3_model.edit_points(before, variable, add=add, update=update, remove=remove)
    log("Updating DNP3 points of '%s' in '%s': %s" % (variable, item.Path, report))
    item.SetText(declaration=after)
    project.Save()

    array = [a for a in dnp3_model.list_points(item.GetDeclaration() or u"")["arrays"]
             if a["variable"].lower() == variable.strip().lower()]
    result = {"object": item.Name, "path": item.Path, "kind": kind, "saved": True}
    result.update(report)
    if array:
        result["array"] = array[0]
    return result


mcp_io.run(handler)
