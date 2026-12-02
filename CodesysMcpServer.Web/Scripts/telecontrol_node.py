# -*- coding: utf-8 -*-
from __future__ import print_function

import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application


def configurator(project, controller_path):
    controller = project.ResolveParent(controller_path)
    devices = [child for child in controller.get_children(False)
               if getattr(child, "is_device", False) and
               child.get_device_identification().id == u"108F 0003" and
               child.get_device_identification().type == 33002]
    if len(devices) != 1:
        raise ValueError("Expected one WAGO Telecontrol Configurator under " + controller_path)
    return controller, devices[0]


def configuration(project, controller_path):
    import System

    controller, _ = configurator(project, controller_path)
    for assembly in System.AppDomain.CurrentDomain.GetAssemblies():
        if assembly.GetName().Name == "Wago.Telecontrol.Core":
            manager = assembly.GetType("Wago.Telecontrol.Core.Data.CDataManager")
            projects = manager.GetProperty("ProjectList").GetValue(None, None)
            for model in projects.Projects:
                if model.DeviceID == controller.guid:
                    return model
    raise RuntimeError("The WAGO Telecontrol plug-in has not loaded this controller's configuration.")


def describe(node, path):
    return {"id": str(node.ID), "name": node.Name, "type": node.GetType().Name, "path": path}


def segment(kind, index):
    return u"%s[%d]" % (kind, index)


def children_of(node, path):
    counts = {}
    for child in node.Subnodes:
        kind = child.GetType().Name
        index = counts.get(kind, 0)
        yield child, (path + u"/" if path else u"") + segment(kind, index)
        counts[kind] = index + 1


def node_path(node, root):
    if node.ID == root.ID:
        return u""
    parent = node.Parent
    for child, path in children_of(parent, node_path(parent, root)):
        if child.ID == node.ID:
            return path
    raise LookupError("Node is not under Configuration.")


def properties_of(node):
    return dict((p.Name, p.Value) for p in node.Properties if p.Name != "ObjectID"
                and p.Value is not None and p.Value.Save)


def walk(node, parts):
    for kind, index in parts:
        children = [child for child in node.Subnodes if child.GetType().Name == kind]
        if index >= len(children):
            raise LookupError("Missing WAGO node: " + segment(kind, index))
        node = children[index]
    return node


def create(request, project, model):
    import System
    from telecontrol_storage import append_node, parse_path, replace_description

    path = request["createPath"]
    parts = parse_path(path)
    controller_path = request["controllerPath"]
    _, device = configurator(project, controller_path)
    parent = walk(model.ConfigurationNode, parts[:-1])
    kind, index = parts[-1]
    options = [item for item in (parent.SupportedSubmodules or [])
               if item.Type is not None and item.Type.Name == kind]
    if len(options) != 1:
        raise ValueError("This parent does not support " + kind)
    option = options[0]
    count = sum(1 for child in parent.Subnodes if child.GetType() == option.Type)
    if index != count or (option.Maximum > 0 and index >= option.Maximum):
        raise ValueError("Path must be the next available child of this type: " + path)
    prototype = System.Activator.CreateInstance(option.Type)
    if not model.CanAddToProject(prototype, parent):
        raise ValueError("WAGO does not allow this node under the selected parent.")
    values = request.get("properties") or {}
    fields = properties_of(prototype)
    for key, value in values.items():
        if key not in fields or value is None:
            raise ValueError("Unknown or unsettable property: " + key)
        error = fields[key].CheckValue(value)
        if error:
            raise ValueError(key + ": " + error)

    object_id = prototype.ObjectID

    def append(original):
        return append_node(original, parts, values, str(object_id))

    original, updated = replace_description(project, device, append)
    project.Save()
    project.Object.close()
    project = Application().OpenProject(request["projectPath"])
    try:
        verified = walk(configuration(project, controller_path).ConfigurationNode, parts)
        saved = properties_of(verified)
        if verified.ObjectID != object_id or any(saved[key].Value != value for key, value in values.items()):
            raise ValueError("WAGO did not retain the requested node at this path with these properties.")
        return dict(describe(verified, path), created=True, saved=True)
    except Exception:
        # Restore just the value we wrote, never a different editor's version.
        _, device = configurator(project, controller_path)

        def restore(current):
            if current != updated:
                raise RuntimeError("Configuration changed after save; rollback was not applied.")
            return original

        replace_description(project, device, restore)
        project.Save()
        project.Object.close()
        raise


def handler(request):
    import System

    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    model = configuration(project, mcp_io.require(request, "controllerPath"))
    if "createPath" in request:
        return create(request, project, model)
    node_id = request.get("nodeId")
    path = request.get("path")
    if path and node_id:
        raise ValueError("Specify path or nodeId, not both.")
    if path:
        from telecontrol_storage import parse_path
        node = walk(model.ConfigurationNode, parse_path(path))
    else:
        node = model.GetElement(System.Guid(node_id)) if node_id else model.ConfigurationNode
    if node is None:
        raise LookupError("Unknown WAGO Telecontrol node: " + node_id)
    path = node_path(node, model.ConfigurationNode)
    result = describe(node, path)
    result["children"] = [describe(child, p) for child, p in children_of(node, path)]
    allowed = [item for item in (node.SupportedSubmodules or []) if item.Type is not None]
    result["allowedTypes"] = sorted(set(item.Type.Name for item in allowed))
    result["properties"] = sorted(properties_of(node))
    child_type = request.get("childType")
    if child_type:
        types = [item.Type for item in allowed if item.Type.Name == child_type]
        if len(types) != 1:
            raise ValueError("This parent does not support " + child_type)
        fields = properties_of(System.Activator.CreateInstance(types[0]))
        result["childDefaults"] = dict((name, field.Value) for name, field in fields.items())
    result["nextPaths"] = []
    for item in allowed:
        count = sum(1 for child in node.Subnodes if child.GetType() == item.Type)
        if item.Maximum <= 0 or count < item.Maximum:
            result["nextPaths"].append((path + u"/" if path else u"") + segment(item.Type.Name, count))
    return result


mcp_io.run(handler)
