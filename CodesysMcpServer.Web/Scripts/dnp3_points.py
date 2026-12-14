# -*- coding: utf-8 -*-
"""
POST /dnp3/points

Lists the DNP3 outstations and points of a CODESYS DNP3 SL project. The points are elements of
arrays of DNP3 point types (DNP3.AnalogInput, DNP3.BinaryInput, ...) declared in POUs, GVLs
and DUTs; groups (DNP3.Group*), data models (DNP3.OutstationDataModel) and outstation
instances are listed with them. Arrays that are filled in code (no initializer) are listed as
not editable.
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
    wanted_variable = (request.get("variable") or u"").strip().lower()
    include_points = request.get("includePoints", True)

    project = Application().OpenProject(project_path)
    objects = []
    totals = {"arrays": 0, "points": 0, "outstations": 0}
    for kind, item in dnp3_model.find_objects(project, request.get("object")):
        listing = dnp3_model.list_points(item.GetDeclaration() or u"")
        if wanted_variable:
            listing["arrays"] = [a for a in listing["arrays"] if a["variable"].lower() == wanted_variable]
            listing["groups"] = [g for g in listing["groups"] if (g.get("pointsArray") or u"").lower() == wanted_variable]
            listing["dataModels"] = []
            listing["outstations"] = []
        if not (listing["arrays"] or listing["groups"] or listing["dataModels"] or listing["outstations"]):
            continue
        for array in listing["arrays"]:
            totals["arrays"] += 1
            totals["points"] += array.get("initialized") or 0
            if not include_points:
                array.pop("points", None)
        totals["outstations"] += len(listing["outstations"])
        entry = {"object": item.Name, "path": item.Path, "kind": kind}
        entry.update(listing)
        objects.append(entry)

    if wanted_variable and not objects:
        raise LookupError("No DNP3 point array '%s' found." % request.get("variable"))
    log("%d object(s) with DNP3 declarations, %d point array(s)" % (len(objects), totals["arrays"]))
    result = {"objects": objects}
    result.update(totals)
    return result


mcp_io.run(handler)
