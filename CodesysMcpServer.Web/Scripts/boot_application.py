# -*- coding: utf-8 -*-
"""
POST /boot-application

Builds the application and writes its boot application (<application>.app and .crc) to a
folder, offline: no PLC connection is needed. The server chooses and validates the folder
(it always lies inside the project's folder).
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

import online_api
from dialog_guard import DialogGuard


def handler(request):
    project_path = require(request, "projectPath")
    directory = require(request, "outputDirectory")

    project = Application().OpenProject(project_path)
    application = online_api.find_application(project, request.get("application"))
    name = application.get_name()
    if not os.path.isdir(directory):
        os.makedirs(directory)
    target = os.path.join(directory, name + ".app")

    log("Creating boot application of '%s' in %s" % (name, directory))
    with DialogGuard(decline=True) as guard:
        try:
            application.create_boot_application(target)
        except Exception as ex:
            raise RuntimeError("Creating the boot application failed (run compile to see the errors): %s%s" % (
                mcp_io._describe(ex), (" Dialogs: " + " | ".join(guard.messages)) if guard.messages else ""))

    files = []
    stem = os.path.splitext(target)[0]
    for extension in (".app", ".crc"):
        path = stem + extension
        if os.path.isfile(path):
            files.append({"path": path, "size": os.path.getsize(path)})
    if not files:
        raise RuntimeError("CODESYS reported no error but wrote no boot application to " + directory +
                           ". Run compile to check the application.")
    result = {"application": name, "outputDirectory": directory, "files": files}
    if guard.messages:
        result["dialogs"] = guard.messages
    return result


mcp_io.run(handler)
