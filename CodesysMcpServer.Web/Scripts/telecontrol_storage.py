# -*- coding: utf-8 -*-
"""WAGO 1.6.9 connector storage. Edit one custom item on the existing device."""
from __future__ import print_function

import base64
import gzip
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


def append_node(original, parts, values, object_id):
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
    if len(elements(parent, kind)) != index:
        raise ValueError("Stored child count has changed.")
    node = doc.createElement(kind)
    parent.appendChild(node)
    for key, value in [(u"ObjectID", object_id)] + sorted(values.items()):
        prop = doc.createElement("Property")
        prop.setAttribute("Name", key)
        prop.setAttribute("Val", value)
        node.appendChild(prop)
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


def replace_description(project, device, transform):
    import System
    from System.Reflection import BindingFlags

    assemblies = dict((a.GetName().Name, a) for a in System.AppDomain.CurrentDomain.GetAssemblies())
    env = assemblies["TaskConfigObject.plugin"].GetType("_3S.CoDeSys.TaskConfigObject.APEnvironment")
    flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static
    manager = env.GetProperty("ObjectMgr", flags).GetValue(None, None)
    meta = manager.GetObjectToModify(project.Object.handle, device.guid)
    stored = False
    try:
        items = meta.Object.Connectors.GetById(0).CustomItems
        matches = [(i, item) for i, item in enumerate(items) if item.Name == DESCRIPTION]
        if len(matches) != 1:
            raise ValueError("Save the WAGO configuration in the IDE first; expected one project description.")
        index, item = matches[0]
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
