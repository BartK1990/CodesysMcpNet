# -*- coding: utf-8 -*-
"""
POST /plc/online

Online commands on the PLC application: status, login (keep / download / online change),
start, stop, reset (warm / cold / origin) and create the boot application on the PLC.
Each call connects, runs the command, and logs out again.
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

ACTIONS = ("status", "download", "online_change", "start", "stop", "reset", "boot_application", "login")


def handler(request):
    project_path = require(request, "projectPath")
    action = (request.get("action") or "status").lower()
    if action not in ACTIONS:
        raise ValueError("Unknown action '%s'. Use one of: %s" % (action, ", ".join(ACTIONS)))

    project = Application().OpenProject(project_path)
    session = online_api.OnlineSession(
        project, request.get("application"), create_initial_user=bool(request.get("createInitialUser")),
        timeout_seconds=request.get("timeoutSeconds"))

    steps = []
    with session:
        before = None
        if action in ("download", "online_change"):
            mode = "online_change" if action == "online_change" else "download"
            if action == "online_change" and request.get("onlineChangeOnly"):
                mode = "online_change_only"
            session.login(mode, request.get("deleteForeignApplications"))
            steps.append(mode)
            if request.get("start", True):
                steps.append("start" if session.start() else "already_running")
            if request.get("bootApplication", True):
                session.create_boot_application()
                steps.append("boot_application")
        else:
            session.login("keep")
            before = session.state()
            if action == "start":
                steps.append("start" if session.start() else "already_running")
            elif action == "stop":
                session.stop()
                steps.append("stop")
            elif action == "reset":
                kind = request.get("resetKind") or "warm"
                session.reset(kind)
                steps.append("reset_" + kind)
                if request.get("start"):
                    steps.append("start" if session.start() else "already_running")
            elif action == "boot_application":
                session.create_boot_application()
                steps.append("boot_application")

        result = session.state()
        result["action"] = action
        result["steps"] = steps
        if before is not None and action != "status":
            result["before"] = {"applicationState": before.get("applicationState"),
                                "operatingState": before.get("operatingState")}
        dialogs = session.dialogs()
        if dialogs:
            result["dialogs"] = dialogs
        result["device"] = online_api.communication_settings(session.device)
    return result


mcp_io.run(handler)
