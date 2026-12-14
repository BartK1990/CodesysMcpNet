# -*- coding: utf-8 -*-
"""
POST /plc/variables

Read, write, force or unforce variables of the running PLC application. Logs in without
downloading anything (the application on the PLC must match the project), runs the
command, reads the values back and logs out.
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

ACTIONS = ("read", "write", "force", "unforce")


def handler(request):
    project_path = require(request, "projectPath")
    action = (request.get("action") or "read").lower()
    if action not in ACTIONS:
        raise ValueError("Unknown action '%s'. Use one of: %s" % (action, ", ".join(ACTIONS)))

    expressions = [e for e in (request.get("expressions") or []) if e and e.strip()]
    values = request.get("values") or {}
    pairs = [(k.strip(), u"" if v is None else str(v)) for k, v in values.items()]
    if action in ("write", "force") and not pairs:
        raise ValueError("Pass values: an object of expression -> value.")
    if action == "read" and not expressions:
        raise ValueError("Pass expressions to read.")

    project = Application().OpenProject(project_path)
    with online_api.OnlineSession(project, request.get("application")) as session:
        session.login("keep")
        if action == "write":
            session.prepare(pairs)
            session.write_prepared()
        elif action == "force":
            session.prepare(pairs)
            session.force_prepared()
        elif action == "unforce":
            session.unforce(expressions, request.get("restore"))

        shown = expressions or [k for k, _ in pairs]
        result = {
            "action": action,
            "values": session.read(shown) if shown else [],
        }
        state = session.state()
        result["applicationState"] = state.get("applicationState")
        result["forcedExpressions"] = state.get("forcedExpressions")
        dialogs = session.dialogs()
        if dialogs:
            result["dialogs"] = dialogs
    return result


mcp_io.run(handler)
