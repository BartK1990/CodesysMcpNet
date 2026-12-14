# -*- coding: utf-8 -*-
"""
POST /libraries/types

Types of the libraries the project references, compiled libraries included, read from
CODESYS's precompiled signatures (no library source needed). Without "type": a page of the
types (name, kind, library), filtered by "library" and "filter". With "type": that type's
members (name, section, type, initial value, comment), base type, interfaces, methods and
properties.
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

import codesys_internals
import online_api


def handler(request):
    project_path = require(request, "projectPath")
    project = Application().OpenProject(project_path)
    application = online_api.find_application(project, request.get("application"))
    result = codesys_internals.library_types(
        application,
        library=request.get("library"),
        type_name=request.get("type"),
        pattern=request.get("filter"),
        offset=request.get("offset") or 0,
        max_types=request.get("maxTypes") or 200)
    if request.get("type"):
        log("Type %s: %d member(s)" % (result.get("name"), len(result.get("members") or [])))
    else:
        log("%d library type(s)" % result["total"])
    return result


mcp_io.run(handler)
