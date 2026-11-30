# -*- coding: utf-8 -*-
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application


def handler(request):
    path = mcp_io.require(request, "path")
    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    project.DeleteObject(path)
    project.Save()
    return {"path": path, "deleted": True, "saved": True}


mcp_io.run(handler)
