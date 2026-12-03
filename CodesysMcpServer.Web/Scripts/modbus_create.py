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
    # CODESYS DNP3 SL: the Ethernet helper below an Ethernet adapter. Outstations and points
    # are configured in ST through the DNP3 library.
    u"dnp3-eth-helper": (114, u"0000 0001"),
    # CODESYS Telecontrol Configurator: IEC 60870-5-104 server below a controller.
    u"codesys-telecontrol": (33001, u"108F 0002"),
}
TELECONTROL = ((33001, u"108F 0002"), (33002, u"108F 0003"))
ETHERNET = (110, u"0000 0002")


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


def identity(node):
    ident = node.get_device_identification()
    return ident.type, ident.id


def check_parent(project, parent, kind):
    if kind == u"dnp3-eth-helper" and identity(parent) != ETHERNET:
        raise ValueError("A DNP3 ETH device helper belongs below an Ethernet adapter (kind ethernet).")
    if kind == u"codesys-telecontrol":
        if not any(object_name(c) == u"Plc Logic" for c in parent.get_children(False)):
            raise ValueError("A Telecontrol Configurator belongs directly below the controller.")
        if any(getattr(c, "is_device", False) and identity(c) in TELECONTROL for c in parent.get_children(False)):
            raise ValueError("This controller already has a Telecontrol Configurator.")


def initialize(project, child, kind):
    if kind != u"codesys-telecontrol":
        return
    import System
    from telecontrol_storage import empty_codesys_description, initialize_codesys_description
    core = next((a for a in System.AppDomain.CurrentDomain.GetAssemblies()
                 if a.GetName().Name == "TelecontrolStore.Core"), None)
    if core is None:
        raise RuntimeError("The CODESYS Telecontrol plug-in is not loaded in this profile.")
    manager = core.GetType("Telecontrol.Core.Data.CDataManager")
    version = manager.GetField("C_PRG_VERSION").GetValue(None)
    program = manager.GetField("C_PRG_GUID").GetValue(None)
    initialize_codesys_description(project, child, empty_codesys_description(version, program))


def verify_configurator(request, controller_path):
    """Reopen so the plug-in replaces any model it still holds for this controller."""
    from telecontrol_model import configuration
    Application().OpenProject(request["projectPath"]).Object.close()
    project = Application().OpenProject(request["projectPath"])
    model, _ = configuration(project, controller_path)
    if model.ConfigurationNode is None:
        raise RuntimeError("The CODESYS Telecontrol plug-in did not load the new configuration.")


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
        configurator = device["kind"] in ("wago-telecontrol", "codesys-telecontrol")
        if (device["hasChildren"] or configurator) and not request.get("includeChildren"):
            raise ValueError("Specify includeChildren to delete the device and its contents.")
        target = project.ResolveParent(path)
        if str(target.guid) != device["id"]:
            raise ValueError("Ambiguous device path.")
        target.remove()
        if any(d["id"] == device["id"] for d in protocol_devices(project)):
            raise RuntimeError("CODESYS did not remove the device.")
        project.Save()
        if configurator:
            # The Telecontrol plug-ins keep the model per controller in memory; reload it.
            project.Object.close()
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
    check_parent(project, parent, kind)

    parent.add(name, device_type, device_id, version)
    child = project.ResolveParent(parent_path + u"/" + name)
    ident = child.get_device_identification()
    if (ident.type, ident.id, str(ident.version)) != (device_type, device_id, version):
        raise ValueError("CODESYS did not add the requested device identification.")
    initialize(project, child, kind)
    project.Save()
    if kind == u"codesys-telecontrol":
        verify_configurator(request, parent_path)
    return {"path": parent_path + u"/" + name, "kind": kind, "version": version,
            "created": True, "saved": True}


mcp_io.run(handler)
