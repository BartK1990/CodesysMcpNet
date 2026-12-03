# -*- coding: utf-8 -*-
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application


def mapping_entries(element, path):
    if element.is_mappable_io and element.io_mapping is not None:
        yield path, element.io_mapping
    if element.has_sub_elements:
        for child in element:
            for entry in mapping_entries(child, path + [child.identifier]):
                yield entry


def handler(request):
    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    device = project.ResolveParent(mcp_io.require(request, "path"))
    ident = device.get_device_identification()
    if (ident.type, ident.id) not in ((89, "0000 0005"), (91, "0000 0001"),
                                      (115, "0000 0002"), (94, "0000 0001")):
        raise ValueError("Select a local or remote Modbus server device.")

    sets = [(None, device.device_parameters)]
    sets.extend((int(c.connector_id), c.host_parameters) for c in device.connectors)
    if request.get("action") == "set":
        if str(device.guid) != request.get("deviceId"):
            raise ValueError("The device ID has changed.")
        for connector_id, parameters in sets:
            if connector_id != request.get("connectorId"):
                continue
            parameter = parameters.by_id(request["parameterId"])
            if parameter is None:
                raise ValueError("Parameter ID no longer exists; read the mappings again.")
            for path, mapping in mapping_entries(parameter, []):
                if path == (request.get("elements") or []):
                    if (mapping.variable or u"") != request.get("expectedVariable"):
                        raise ValueError("Mapping changed; read it again.")
                    variable = request["variable"]
                    mapping.variable = variable
                    if (mapping.variable or u"") != variable:
                        raise RuntimeError("CODESYS did not retain the requested mapping.")
                    project.Save()
                    return {"saved": True, "variable": variable}
        raise ValueError("No matching mappable register or I/O element.")

    offset = request.get("offset") or 0
    limit = request.get("limit") or 500
    result = []
    seen = 0
    for connector_id, parameters in sets:
        for parameter in parameters:
            for path, mapping in mapping_entries(parameter, []):
                seen += 1
                if seen <= offset:
                    continue
                if len(result) == limit:
                    return {"deviceId": str(device.guid), "mappings": result, "nextOffset": offset + limit}
                result.append({"connectorId": connector_id, "parameterId": int(parameter.id),
                               "parameterName": parameter.name, "elements": path,
                               "variable": mapping.variable or u""})
    return {"deviceId": str(device.guid), "mappings": result, "nextOffset": None}


mcp_io.run(handler)
