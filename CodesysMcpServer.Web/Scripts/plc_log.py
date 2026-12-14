# -*- coding: utf-8 -*-
"""
POST /plc/log

Reads a PLC logger (default: the PLC log the IDE shows on the device's Log page) over the
online connection, newest entries last. Entries that report a code address (an exception's
area and offset) are mapped to the POU and source line, as code_position does.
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
    max_entries = max(1, min(int(request.get("maxEntries") or 100), 5000))
    contains = (request.get("contains") or u"").strip().lower()
    minimum = (request.get("minSeverity") or u"").strip().lower()
    if minimum and minimum not in codesys_internals.LOG_SEVERITIES:
        raise ValueError("minSeverity must be one of: " + ", ".join(codesys_internals.LOG_SEVERITIES))
    map_exceptions = request.get("mapExceptions", True)

    project = Application().OpenProject(project_path)
    with online_api.OnlineSession(project, request.get("application"),
                                  timeout_seconds=request.get("timeoutSeconds")) as session:
        session.connect_device()
        names, chosen, raw = codesys_internals.read_device_log(
            session.device.guid, request.get("logger"), int(request.get("timeoutSeconds") or 30))
        dialogs = session.dialogs()

    if raw:
        log("Logger entry fields: " + ", ".join(sorted(raw[0].keys())))
    entries = [codesys_internals.normalize_log_entry(e) for e in raw]
    entries.sort(key=lambda e: (e.get("timestamp") or u"", e.get("id") or 0))
    if minimum:
        floor = codesys_internals.LOG_SEVERITIES.index(minimum)
        entries = [e for e in entries if codesys_internals.LOG_SEVERITIES.index(e.get("severity") or "info") >= floor]
    if contains:
        entries = [e for e in entries if contains in (e.get("text") or u"").lower()
                   or contains in (e.get("component") or u"").lower()]
    total = len(entries)
    entries = entries[-max_entries:]

    if map_exceptions:
        application = None
        cache = {}
        for entry in entries:
            address = codesys_internals.parse_code_position(entry.get("text"))
            if address is None:
                continue
            if address not in cache:
                try:
                    if application is None:
                        application = online_api.find_application(project, request.get("application"))
                    cache[address] = codesys_internals.code_position(project.Object, application, *address)
                except Exception as ex:
                    cache[address] = {"error": mcp_io._describe(ex)}
            entry["codePosition"] = cache[address]

    result = {"logger": chosen, "loggers": names, "total": total, "returned": len(entries), "entries": entries}
    if dialogs:
        result["dialogs"] = dialogs
    return result


mcp_io.run(handler)
