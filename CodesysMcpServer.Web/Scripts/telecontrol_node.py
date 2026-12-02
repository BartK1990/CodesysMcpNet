# -*- coding: utf-8 -*-
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application


def configuration(project, controller_path):
    import System

    controller = project.ResolveParent(controller_path)
    if not any(getattr(child, "is_device", False) and
               child.get_device_identification().id == u"108F 0003"
               for child in controller.get_children(False)):
        raise ValueError("No WAGO Telecontrol Configurator under " + controller_path)
    for assembly in System.AppDomain.CurrentDomain.GetAssemblies():
        if assembly.GetName().Name == "Wago.Telecontrol.Core":
            manager = assembly.GetType("Wago.Telecontrol.Core.Data.CDataManager")
            projects = manager.GetProperty("ProjectList").GetValue(None, None)
            for model in projects.Projects:
                if model.DeviceID == controller.guid:
                    return model
    raise RuntimeError("The WAGO Telecontrol plug-in has not loaded this controller's configuration.")


def describe(node):
    return {"id": str(node.ID), "name": node.Name, "type": node.GetType().Name}


def handler(request):
    import System

    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    model = configuration(project, mcp_io.require(request, "controllerPath"))
    node_id = request.get("nodeId")
    node = model.GetElement(System.Guid(node_id)) if node_id else model.ConfigurationNode
    if node is None:
        raise LookupError("Unknown WAGO Telecontrol node: " + node_id)
    result = describe(node)
    result["children"] = [describe(child) for child in node.Subnodes]
    result["allowedTypes"] = sorted(set(item.Type.Name for item in (node.SupportedSubmodules or [])
                                        if item.Type is not None))
    return result


mcp_io.run(handler)
