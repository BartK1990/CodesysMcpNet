# -*- coding: utf-8 -*-
"""WAGO 1.6.9 connector storage. Edit one custom item on the existing device."""
from __future__ import print_function

import base64
import gzip
import hashlib
import io
import re
from xml.dom import minidom


DESCRIPTION = u"WAGOTLC_ProjectDescription"
SEGMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[(0|[1-9][0-9]*)\]\Z")


def parse_path(path):
    result = []
    for part in path.split(u"/"):
        match = SEGMENT.match(part)
        if not match:
            raise ValueError("Expected a path such as CServerDNP3[0]/CApplLayer[0].")
        result.append((match.group(1), int(match.group(2))))
    return result


def elements(node, tag):
    return [child for child in node.childNodes if child.nodeName == tag]


def revision(original):
    return hashlib.sha256(original.encode("utf-8")).hexdigest()


def modify_node(original, parts, change):
    wrapper = minidom.parseString(original.encode("utf-8")).documentElement
    compressed = elements(wrapper, "Compressed")
    if wrapper.tagName != DESCRIPTION or len(compressed) != 1:
        raise ValueError("Unrecognized WAGO project description.")
    encoded = u"".join(n.data for n in compressed[0].childNodes if n.nodeType in (3, 4))
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded))) as source:
        text = source.read().decode("utf-8-sig")
    # WAGO compresses UTF-8 bytes but its XML declaration can say utf-16.
    text = re.sub(r"^\s*<\?xml[^?]*\?>", u"", text)
    doc = minidom.parseString(text.encode("utf-8"))
    root = doc.documentElement
    if root.tagName != DESCRIPTION or root.getAttribute("Version") != "1.6.9.0":
        raise ValueError("Writing requires WAGO Telecontrol project format 1.6.9.0.")
    configs = elements(root, "CConfiguration")
    if len(configs) != 1:
        raise ValueError("Expected one Configuration in the WAGO document.")
    parent = configs[0]
    for kind, index in parts[:-1]:
        siblings = elements(parent, kind)
        if index >= len(siblings):
            raise ValueError("Stored configuration and WAGO node hierarchy differ.")
        parent = siblings[index]
    kind, index = parts[-1]
    change(parent, kind, index)
    xml = doc.toxml(encoding="utf-8")
    # DOM accepts control characters in attributes; the WAGO XML reader does not.
    minidom.parseString(xml)
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb") as target:
        target.write(xml)
    payload = compressed[0]
    while payload.firstChild:
        payload.removeChild(payload.firstChild)
    payload.appendChild(wrapper.ownerDocument.createCDATASection(
        base64.b64encode(buffer.getvalue()).decode("ascii")))
    return wrapper.toxml()


def set_values(node, values):
    for key, value in values:
        props = [p for p in elements(node, "Property") if p.getAttribute("Name") == key]
        if len(props) > 1:
            raise ValueError("Ambiguous stored property: " + key)
        if props:
            prop = props[0]
        else:
            prop = node.ownerDocument.createElement("Property")
            prop.setAttribute("Name", key)
            node.appendChild(prop)
        prop.setAttribute("Val", value)


def append_node(original, parts, values, object_id):
    def append(parent, kind, index):
        if len(elements(parent, kind)) != index:
            raise ValueError("Stored child count has changed.")
        node = parent.ownerDocument.createElement(kind)
        parent.appendChild(node)
        set_values(node, [(u"ObjectID", object_id)] + sorted(values.items()))
    return modify_node(original, parts, append)


def edit_node(original, parts, object_id, values, delete):
    def edit(parent, kind, index):
        node = elements(parent, kind)[index]
        ids = [p.getAttribute("Val") for p in elements(node, "Property")
               if p.getAttribute("Name") == "ObjectID" and p.getAttribute("Val")]
        if ids and ids[0].strip("{}").lower() != object_id.lower():
            raise ValueError("Stored node identity differs from the selected WAGO node.")
        if delete:
            parent.removeChild(node)
            remaining = node.ownerDocument.documentElement.toxml().lower()
            for prop in node.getElementsByTagName("Property"):
                key = prop.getAttribute("Val").strip("{}").lower()
                if prop.getAttribute("Name") == "ObjectID" and key and key in remaining:
                    raise ValueError("The node or one of its children is referenced elsewhere in the configuration.")
        else:
            set_values(node, sorted(values.items()))
    return modify_node(original, parts, edit)


def description_item(meta):
    items = meta.Object.Connectors.GetById(0).CustomItems
    matches = [(i, item) for i, item in enumerate(items) if item.Name == DESCRIPTION]
    if len(matches) != 1:
        raise ValueError("Save the WAGO configuration in the IDE first; expected one project description.")
    return items, matches[0]


def current_revision(project, device):
    from codesys_api import object_manager
    meta = object_manager().GetObjectToRead(project.Object.handle, device.guid)
    items = meta.Object.Connectors.GetById(0).CustomItems
    for item in items:
        if item.Name == DESCRIPTION:
            return revision(item.Data)
    return None


def replace_description(project, device, transform):
    from codesys_api import object_manager
    manager = object_manager()
    meta = manager.GetObjectToModify(project.Object.handle, device.guid)
    stored = False
    try:
        items, (index, item) = description_item(meta)
        original = item.Data
        updated = transform(original)
        items.Remove(item)
        inserted = items.Add(updated, index)
        if inserted.Name != DESCRIPTION or inserted.Data != updated:
            raise ValueError("CODESYS did not accept the WAGO project description.")
        manager.SetObject(meta, True, None)
        stored = True
        return original, updated
    finally:
        if not stored:
            manager.SetObject(meta, False, None)
