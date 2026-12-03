# -*- coding: utf-8 -*-
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application, object_name


# Standard CODESYS device repository type and ID; the caller pins the version.
DEVICES = {
    u"ethernet": (110, u"0000 0002"),
    u"serial-com": (92, u"0000 0001"),
    u"tcp-client": (88, u"0000 0003"),
    u"tcp-remote-server": (89, u"0000 0005"),
    u"tcp-local-server": (115, u"0000 0002"),
    u"serial-client": (90, u"0000 0002"),
    u"serial-remote-server": (91, u"0000 0001"),
    u"serial-local-server": (94, u"0000 0001"),
}


def protocol_devices(project):
    kinds = dict((ident, kind) for kind, ident in DEVICES.items())
    kinds[(33002, u"108F 0003")] = u"wago-telecontrol"
    found = []

    def visit(parent, prefix):
        for node in parent.get_children(False):
            if not getattr(node, "is_device", False):
                continue
            path = prefix + object_name(node)
            ident = node.get_device_identification()
            kind = kinds.get((ident.type, ident.id))
            if kind:
                found.append({"path": path, "id": str(node.guid), "kind": kind,
                              "hasChildren": bool(list(node.get_children(False)))})
            visit(node, path + u"/")

    visit(project.Object, u"")
    return found


def handler(request):
    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    if request.get("action") in ("list", "delete"):
        devices = protocol_devices(project)
        if request["action"] == "list":
            return {"devices": devices}
        path = mcp_io.require(request, "path")
        matches = [d for d in devices if d["path"] == path and d["id"] == request["deviceId"]]
        if len(matches) != 1:
            raise ValueError("No matching protocol device at this path and GUID.")
        device = matches[0]
        if (device["hasChildren"] or device["kind"] == "wago-telecontrol") and not request.get("includeChildren"):
            raise ValueError("Specify includeChildren to delete the device and its contents.")
        target = project.ResolveParent(path)
        if str(target.guid) != device["id"]:
            raise ValueError("Ambiguous device path.")
        target.remove()
        if any(d["id"] == device["id"] for d in protocol_devices(project)):
            raise RuntimeError("CODESYS did not remove the device.")
        project.Save()
        return dict(device, deleted=True, saved=True)
    kind = mcp_io.require(request, "kind")
    device_type, device_id = DEVICES[kind]
    name = mcp_io.require(request, "name")
    version = mcp_io.require(request, "version")
    parent_path = mcp_io.require(request, "parentPath")
    parent = project.ResolveParent(parent_path)
    if not getattr(parent, "is_device", False):
        raise ValueError("Parent must be a device: " + parent_path)
    if any(object_name(child).lower() == name.lower() for child in parent.get_children(False)):
        raise ValueError("Name already exists under " + parent_path + ": " + name)

    parent.add(name, device_type, device_id, version)
    child = project.ResolveParent(parent_path + u"/" + name)
    ident = child.get_device_identification()
    if (ident.type, ident.id, str(ident.version)) != (device_type, device_id, version):
        raise ValueError("CODESYS did not add the requested device identification.")
    project.Save()
    return {"path": parent_path + u"/" + name, "kind": kind, "version": version,
            "created": True, "saved": True}


mcp_io.run(handler)
