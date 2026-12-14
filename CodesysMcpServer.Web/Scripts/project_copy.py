# -*- coding: utf-8 -*-
"""
POST /project/copy

Saves the project and copies its .project file to a new file in the same folder. The open
project stays the configured one (unlike CODESYS's Save As, which would switch to the copy).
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

import shutil


def handler(request):
    project_path = require(request, "projectPath")
    target = require(request, "targetPath")
    overwrite = bool(request.get("overwrite"))

    project = Application().OpenProject(project_path)
    if os.path.exists(target) and not overwrite:
        raise ValueError("'%s' already exists. Pass overwrite to replace it." % target)
    saved = False
    try:
        if project.Object.dirty:
            project.Save()
            saved = True
    except Exception:
        project.Save()
        saved = True
    log("Copying the project to " + target)
    shutil.copyfile(project_path, target)
    return {"source": project_path, "copy": target, "size": os.path.getsize(target), "savedFirst": saved}


mcp_io.run(handler)
