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


def change_node(request, project, model):
    import System
    from telecontrol_storage import append_node, edit_node, parse_path, replace_description, revision

    action = request.get("action", "create")
    path = request.get("createPath") or request["path"]
    parts = parse_path(path)
    controller_path = request["controllerPath"]
    _, device = configurator(project, controller_path)
    parent = walk(model.ConfigurationNode, parts[:-1])
    kind, index = parts[-1]
    count = sum(1 for child in parent.Subnodes if child.GetType().Name == kind)
    if action == "create":
        options = [item for item in (parent.SupportedSubmodules or [])
                   if item.Type is not None and item.Type.Name == kind]
        if len(options) != 1:
            raise ValueError("This parent does not support " + kind)
        option = options[0]
        if index != count or (option.Maximum > 0 and index >= option.Maximum):
            raise ValueError("Path must be the next available child of this type: " + path)
        target = System.Activator.CreateInstance(option.Type)
        if not model.CanAddToProject(target, parent):
            raise ValueError("WAGO does not allow this node under the selected parent.")
    else:
        target = walk(parent, [parts[-1]])
        if action == "delete":
            if target.Subnodes.Count and not request.get("includeChildren"):
                raise ValueError("This node has children; specify includeChildren to delete the subtree.")
            if not model.CanRemove(target):
                raise ValueError("WAGO does not allow removal of this node.")
    values = request.get("properties") or {}
    if action == "update" and not values:
        raise ValueError("At least one property is required.")
    fields = properties_of(target)
    for key, value in values.items():
        if key not in fields or value is None:
            raise ValueError("Unknown or unsettable property: " + key)
        error = fields[key].CheckValue(value)
        if error:
            raise ValueError(key + ": " + error)

    object_id = target.ObjectID

    def apply(original):
        if action == "create":
            return append_node(original, parts, values, str(object_id))
        if revision(original) != request["revision"]:
            raise ValueError("Stale revision; inspect the configuration again.")
        return edit_node(original, parts, str(object_id), values, action == "delete")

    original, updated = replace_description(project, device, apply)
    project.Save()
    project.Object.close()
    project = Application().OpenProject(request["projectPath"])
    try:
        root = configuration(project, controller_path).ConfigurationNode
        if action == "delete":
            siblings = [c for c in walk(root, parts[:-1]).Subnodes if c.GetType().Name == kind]
            if len(siblings) != count - 1 or any(c.ObjectID == object_id for c in siblings):
                raise ValueError("WAGO did not retain the deletion.")
            return {"path": path, "deleted": True, "saved": True}
        verified = walk(root, parts)
        saved = properties_of(verified)
        if (action == "create" and verified.ObjectID != object_id) or any(saved[key].Value != value for key, value in values.items()):
            raise ValueError("WAGO did not retain the requested node at this path with these properties.")
        result = dict(describe(verified, path), saved=True)
        result["created" if action == "create" else "updated"] = True
        return result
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
    if "createPath" in request or request.get("action") in ("update", "delete"):
        return change_node(request, project, model)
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
    result["canDelete"] = bool(path and model.CanRemove(node))
    from telecontrol_storage import current_revision
    _, device = configurator(project, request["controllerPath"])
    result["revision"] = current_revision(project, device)
    result["children"] = [describe(child, p) for child, p in children_of(node, path)]
    allowed = [item for item in (node.SupportedSubmodules or []) if item.Type is not None]
    result["allowedTypes"] = sorted(set(item.Type.Name for item in allowed))
    result["properties"] = sorted(properties_of(node))
    result["propertyValues"] = dict((k, v.Value) for k, v in properties_of(node).items())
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
