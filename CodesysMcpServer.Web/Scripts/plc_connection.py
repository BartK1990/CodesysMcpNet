# -*- coding: utf-8 -*-
"""
GET/POST /plc/connection

Communication settings of the PLC device (gateway and device address), the gateways
configured in CODESYS, and optionally a network scan. With ipAddress, address or
deviceName, the device's communication settings are changed and the project saved.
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


def handler(request):
    project_path = require(request, "projectPath")
    project = Application().OpenProject(project_path)
    device = online_api.find_device(project, request.get("device"), request.get("application"))

    changed = False
    if request.get("ipAddress") or request.get("address") or request.get("deviceName"):
        log("Changing the communication settings of '%s'" % device.get_name())
        online_api.set_communication(
            device, gateway=request.get("gateway"), ip_address=request.get("ipAddress"),
            port=request.get("port"), address=request.get("address"), device_name=request.get("deviceName"))
        project.Save()
        changed = True

    result = online_api.communication_settings(device)
    result["changed"] = changed
    result["saved"] = changed
    result["gateways"] = online_api.gateways()
    if request.get("scan"):
        result["scan"] = online_api.scan_network(request.get("gateway") or result.get("gatewayGuid"))
    return result


mcp_io.run(handler)
