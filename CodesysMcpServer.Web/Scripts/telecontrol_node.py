# -*- coding: utf-8 -*-
"""Inspect and edit a controller's Telecontrol configuration.

Two configurators are supported, detected from the device under the controller:

- WAGO Telecontrol Configurator 1.6.9.0 (device 33002 / 108F 0003): DNP3, IEC 60870-5 and
  IEC 61850 stations on WAGO controllers.
- CODESYS Telecontrol Configurator (device 33001 / 108F 0002, plug-in 1.1.4.0): the
  IEC 60870-5-104 server for CODESYS runtimes such as CODESYS Control Win.
"""
from __future__ import print_function

import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application
from telecontrol_model import LABELS, configuration, configurator


# A PLC variable expression: dotted identifiers with optional constant array indices.
VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[0-9]+(,[0-9]+)*\])?"
                      r"(\.[A-Za-z_][A-Za-z0-9_]*(\[[0-9]+(,[0-9]+)*\])?)*\Z")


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


def stored_properties(node):
    """{name: property value object} of the stored (saved) properties."""
    return dict((p.Name, p.Value) for p in node.Properties if p.Name != "ObjectID"
                and p.Value is not None and p.Value.Save)


def properties_of(node, flavor):
    """Scalar properties. CODESYS variable mappings are reported separately."""
    return dict((k, v) for k, v in stored_properties(node).items()
                if flavor != "codesys" or not v.IsVariable)


def variable_fields(node, flavor):
    if flavor != "codesys":
        return {}
    return dict((k, v) for k, v in stored_properties(node).items() if v.IsVariable)


def variables_of(node, flavor, model):
    import System

    result = {}
    for key, field in variable_fields(node, flavor).items():
        value = field.Value or u""
        variable = u""
        try:
            item = model.Mapping.GetElement(System.Guid(value.strip(u"{}")))
        except Exception:
            item = None
        if item is not None:
            variable = item.Variable or u""
        result[key] = {"variable": variable, "dataType": field.Type, "direction": field.TypeDir}
        if item is not None and item.IsGVLVariable:
            # Declared by the configurator in its own GVL (GVSysTC), so the name is unqualified.
            result[key]["configuratorGvl"] = True
    return result


def can_remove(model, node, flavor):
    return bool(model.CanRemove(node)) if flavor == "wago" else bool(node.CanDelete)


def walk(node, parts):
    for kind, index in parts:
        children = [child for child in node.Subnodes if child.GetType().Name == kind]
        if index >= len(children):
            raise LookupError("Missing Telecontrol node: " + segment(kind, index))
        node = children[index]
    return node


def requested_variables(request, target, flavor):
    values = request.get("variables") or {}
    if values and flavor != "codesys":
        raise ValueError("variables are supported for the CODESYS Telecontrol configurator only.")
    fields = variable_fields(target, flavor)
    result = {}
    for key, variable in values.items():
        if key not in fields or variable is None:
            raise ValueError("Unknown variable property: " + key + ". Valid: " + ", ".join(sorted(fields)))
        variable = variable.strip()
        if variable and not VARIABLE.match(variable):
            raise ValueError(key + ": expected a PLC variable such as GVL_Telecontrol.rValue, got " + variable)
        unmapped = fields[key].Default
        if unmapped is None or re.match(r"^[0-9a-fA-F-]{36}$", unmapped.strip(u"{}")):
            unmapped = u"0"
        result[key] = (variable, fields[key].Type or u"", unmapped)
    return result


ADDRESS_PARTS = ("InfoObjAdr1", "InfoObjAdr2", "InfoObjAdr3")


def split_address(node, address):
    """CODESYS: InfoObjAdr is derived from InfoObjAdr1..3 per the ASDU's address structure."""
    asdu = node
    while asdu is not None and asdu.GetType().Name != "CIEC60870S_ASDULayer":
        asdu = asdu.Parent
    structure = u"8-8-8"
    if asdu is not None and asdu.PropertyExits("ObjectAddrInput_Flexible"):
        structure = asdu.GetProperty("ObjectAddrInput_Flexible").Value.Value or structure
    try:
        widths = [int(w) for w in structure.split(u"-")]
        number = int(address)
    except ValueError:
        raise ValueError("InfoObjAdr must be a number; address structure is " + structure)
    result = dict((key, u"0") for key in ADDRESS_PARTS if node.PropertyExits(key))
    for position, width in enumerate(reversed(widths)):
        result[u"InfoObjAdr%d" % (position + 1)] = str(number & ((1 << width) - 1))
        number >>= width
    if number or any(key not in ADDRESS_PARTS for key in result):
        raise ValueError("InfoObjAdr does not fit the ASDU address structure " + structure)
    return result


def apply_model_values(node, values):
    """CODESYS: set values through the plug-in model so it derives dependent ones."""
    values = dict(values)
    address = values.pop("InfoObjAdr", None)
    if address is not None:
        if node.PropertyExits("InfoObjAdr1"):
            if not any(key in values for key in ADDRESS_PARTS):
                values.update(split_address(node, address))
        else:
            values["InfoObjAdr"] = address
    for key in sorted(values):
        if not node.SetProperty(key, values[key]):
            raise ValueError("CODESYS Telecontrol rejected " + key + " = " + values[key])
    if address is not None and node.GetProperty("InfoObjAdr").Value.Value != address:
        raise ValueError("InfoObjAdr follows from InfoObjAdr1..3; set those to the address bytes instead.")


def stored_attributes(node):
    attributes = [(u"Text", node.Text or u"")]
    for name, value in sorted(stored_properties(node).items()):
        if name != u"Text":
            attributes.append((name, value.Value or u""))
    return attributes


def subtree(node):
    return (node.GetType().Name, stored_attributes(node), [subtree(child) for child in node.Subnodes])


def change_node(request, project, model, flavor):
    try:
        return _change_node(request, project, model, flavor)
    except Exception:
        if flavor == "codesys":
            # Edits of the plug-in model do not mark the CODESYS project dirty. Close it so
            # the next request loads the configuration from the stored description again.
            try:
                project.Object.close()
            except Exception:
                pass
        raise


def _change_node(request, project, model, flavor):
    import System
    from telecontrol_storage import append_node, append_tree, edit_node, parse_path, replace_description, revision

    action = request.get("action", "create")
    path = request.get("createPath") or request["path"]
    parts = parse_path(path)
    controller_path = request["controllerPath"]
    _, device, _ = configurator(project, controller_path)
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
        if flavor == "wago" and not model.CanAddToProject(target, parent):
            raise ValueError("WAGO does not allow this node under the selected parent.")
    else:
        target = walk(parent, [parts[-1]])
        if action == "delete":
            if target.Subnodes.Count and not request.get("includeChildren"):
                raise ValueError("This node has children; specify includeChildren to delete the subtree.")
            if not can_remove(model, target, flavor):
                raise ValueError(LABELS[flavor] + " does not allow removal of this node.")
    values = request.get("properties") or {}
    variables = requested_variables(request, target, flavor) if action != "delete" else {}
    if action == "update" and not values and not variables:
        raise ValueError("At least one property or variable is required.")
    fields = properties_of(target, flavor)
    for key, value in values.items():
        if key in variable_fields(target, flavor):
            raise ValueError(key + " maps a PLC variable; set it through variables instead of properties.")
        if key not in fields or value is None:
            raise ValueError("Unknown or unsettable property: " + key)
        error = fields[key].CheckValue(value)
        if error:
            raise ValueError(key + ": " + error)

    object_id = target.ObjectID if flavor == "wago" else None
    tree = None
    written = values
    if flavor == "codesys" and action != "delete":
        # The plug-in fills defaults, mandatory children and the next free address on
        # insertion, and derives dependent values; store what its model then holds.
        if action == "create":
            target = model.AddObjectAndSubnodes(parent, target) or target
            siblings = [c for c in parent.Subnodes if c.GetType().Name == kind]
            if len(siblings) != count + 1 or siblings[-1].ID != target.ID:
                raise ValueError("CODESYS Telecontrol did not append the node at " + path)
        apply_model_values(target, values)
        if action == "create":
            tree = subtree(target)
        else:
            written = dict(stored_attributes(target))

    def apply(original):
        if action == "create":
            if tree is not None:
                return append_tree(original, parts, tree, variables)
            return append_node(original, parts, values, str(object_id), flavor, variables)
        if revision(original) != request["revision"]:
            raise ValueError("Stale revision; inspect the configuration again.")
        return edit_node(original, parts, str(object_id), written, action == "delete", flavor, variables)

    original, updated = replace_description(project, device, apply, flavor)
    project.Save()
    project.Object.close()
    project = Application().OpenProject(request["projectPath"])
    try:
        model, _ = configuration(project, controller_path)
        root = model.ConfigurationNode
        if action == "delete":
            siblings = [c for c in walk(root, parts[:-1]).Subnodes if c.GetType().Name == kind]
            if len(siblings) != count - 1 or (flavor == "wago" and any(c.ObjectID == object_id for c in siblings)):
                raise ValueError(LABELS[flavor] + " did not retain the deletion.")
            return {"path": path, "deleted": True, "saved": True}
        verified = walk(root, parts)
        saved = properties_of(verified, flavor)
        if (action == "create" and flavor == "wago" and verified.ObjectID != object_id) or \
                any(saved[key].Value != value for key, value in values.items()):
            raise ValueError(LABELS[flavor] + " did not retain the requested node at this path with these properties.")
        mapped = variables_of(verified, flavor, model)
        if any(mapped[key]["variable"] != variable for key, (variable, _, _) in variables.items()):
            raise ValueError(LABELS[flavor] + " did not retain the requested variable mappings.")
        result = dict(describe(verified, path), saved=True)
        if flavor == "codesys":
            result["text"] = verified.Text
            result["propertyValues"] = dict((k, v.Value) for k, v in saved.items())
            result["variables"] = dict((k, v["variable"]) for k, v in mapped.items() if v["variable"])
        result["created" if action == "create" else "updated"] = True
        return result
    except Exception:
        # Restore just the value we wrote, never a different editor's version.
        _, device, _ = configurator(project, controller_path)

        def restore(current):
            if current != updated:
                raise RuntimeError("Configuration changed after save; rollback was not applied.")
            return original

        replace_description(project, device, restore, flavor)
        project.Save()
        project.Object.close()
        raise


def handler(request):
    import System

    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    model, flavor = configuration(project, mcp_io.require(request, "controllerPath"))
    if "createPath" in request or request.get("action") in ("update", "delete"):
        return change_node(request, project, model, flavor)
    node_id = request.get("nodeId")
    path = request.get("path")
    if path and node_id:
        raise ValueError("Specify path or nodeId, not both.")
    if path:
        from telecontrol_storage import parse_path
        node = walk(model.ConfigurationNode, parse_path(path))
    elif node_id:
        if flavor == "wago":
            node = model.GetElement(System.Guid(node_id))
        else:
            wanted = System.Guid(node_id)
            stack = [model.ConfigurationNode]
            node = None
            while stack and node is None:
                current = stack.pop()
                if current.ID == wanted:
                    node = current
                stack.extend(current.Subnodes)
    else:
        node = model.ConfigurationNode
    if node is None:
        raise LookupError("Unknown Telecontrol node: " + node_id)
    path = node_path(node, model.ConfigurationNode)
    result = describe(node, path)
    result["configurator"] = flavor
    result["canDelete"] = bool(path and can_remove(model, node, flavor))
    from telecontrol_storage import current_revision
    _, device, _ = configurator(project, request["controllerPath"])
    result["revision"] = current_revision(project, device, flavor)
    result["children"] = [describe(child, p) for child, p in children_of(node, path)]
    allowed = [item for item in (node.SupportedSubmodules or []) if item.Type is not None]
    result["allowedTypes"] = sorted(set(item.Type.Name for item in allowed))
    fields = properties_of(node, flavor)
    result["properties"] = sorted(fields)
    result["propertyValues"] = dict((k, v.Value) for k, v in fields.items())
    if flavor == "codesys":
        result["variables"] = variables_of(node, flavor, model)
    child_type = request.get("childType")
    if child_type:
        types = [item.Type for item in allowed if item.Type.Name == child_type]
        if len(types) != 1:
            raise ValueError("This parent does not support " + child_type)
        child = System.Activator.CreateInstance(types[0])
        defaults = properties_of(child, flavor)
        result["childDefaults"] = dict((name, field.Value) for name, field in defaults.items())
        if flavor == "codesys":
            result["childVariables"] = dict((name, {"dataType": field.Type, "direction": field.TypeDir})
                                            for name, field in variable_fields(child, flavor).items())
    result["nextPaths"] = []
    for item in allowed:
        count = sum(1 for child in node.Subnodes if child.GetType() == item.Type)
        if item.Maximum <= 0 or count < item.Maximum:
            result["nextPaths"].append((path + u"/" if path else u"") + segment(item.Type.Name, count))
    return result


mcp_io.run(handler)
