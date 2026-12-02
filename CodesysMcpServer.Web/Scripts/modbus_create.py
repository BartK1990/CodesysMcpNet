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


def handler(request):
    kind = mcp_io.require(request, "kind")
    device_type, device_id = DEVICES[kind]
    name = mcp_io.require(request, "name")
    version = mcp_io.require(request, "version")
    parent_path = mcp_io.require(request, "parentPath")
    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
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
