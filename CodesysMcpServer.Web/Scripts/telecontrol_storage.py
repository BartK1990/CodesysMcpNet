# -*- coding: utf-8 -*-
"""Telecontrol connector storage. Edit one custom item on the existing configurator device.

Two formats share the same node hierarchy:

- ``wago``: WAGO Telecontrol 1.6.9.0. A gzip/base64 ``WAGOTLC_ProjectDescription`` whose
  nodes keep their values in ``<Property Name=".." Val=".."/>`` children.
- ``codesys``: CODESYS Telecontrol (IEC 60870-5-104 server) 1.1.4.0. A plain
  ``TLC_ProjectDescription`` whose nodes keep their values in XML attributes. PLC variable
  mappings are GUIDs that refer to ``MappingList/CMappingItem`` entries.
"""
from __future__ import print_function

import base64
import gzip
import hashlib
import io
import re
import uuid
from xml.dom import minidom


DESCRIPTION = u"WAGOTLC_ProjectDescription"
SEGMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[(0|[1-9][0-9]*)\]\Z")

FORMATS = {
    "wago": {"description": DESCRIPTION, "version": "1.6.9.0", "config": "CConfiguration",
             "label": "WAGO Telecontrol"},
    "codesys": {"description": u"TLC_ProjectDescription", "version": "1.1.4.0",
                "config": "CIEC60870S_Configuration", "label": "CODESYS Telecontrol"},
}
# The CODESYS Telecontrol plug-in writes this program GUID into every project description.
CODESYS_PROGRAM_GUID = u"61E7F5AD-D04A-4A0B-9BB9-93D5D6E3D17A"


def parse_path(path):
    result = []
    for part in path.split(u"/"):
        match = SEGMENT.match(part)
        if not match:
            raise ValueError("Expected a path such as CServerDNP3[0]/CApplLayer[0] "
                             "or CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0].")
        result.append((match.group(1), int(match.group(2))))
    return result


def elements(node, tag):
    return [child for child in node.childNodes if child.nodeName == tag]


def revision(original):
    return hashlib.sha256(original.encode("utf-8")).hexdigest()


def _walk_config(root, spec, parts):
    configs = elements(root, spec["config"])
    if len(configs) != 1:
        raise ValueError("Expected one Configuration in the %s document." % spec["label"])
    parent = configs[0]
    for kind, index in parts[:-1]:
        siblings = elements(parent, kind)
        if index >= len(siblings):
            raise ValueError("Stored configuration and %s node hierarchy differ." % spec["label"])
        parent = siblings[index]
    return parent


def _modify_wago(original, parts, change):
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
    parent = _walk_config(root, FORMATS["wago"], parts)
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


def _modify_codesys(original, parts, change):
    spec = FORMATS["codesys"]
    text = re.sub(r"^\s*<\?xml[^?]*\?>", u"", original)
    root = minidom.parseString(text.encode("utf-8")).documentElement
    if root.tagName != spec["description"] or root.getAttribute("Version") != spec["version"]:
        raise ValueError("Writing requires CODESYS Telecontrol project format " + spec["version"] + ".")
    parent = _walk_config(root, spec, parts)
    kind, index = parts[-1]
    change(parent, kind, index)
    xml = root.toxml()
    # DOM accepts control characters in attributes; the plug-in's XML reader does not.
    minidom.parseString(xml.encode("utf-8"))
    return xml


def modify_node(original, parts, change, flavor="wago"):
    if flavor == "codesys":
        return _modify_codesys(original, parts, change)
    return _modify_wago(original, parts, change)


def set_values(node, values, flavor="wago"):
    for key, value in values:
        if flavor == "codesys":
            node.setAttribute(key, value)
            continue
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


# --- CODESYS variable mappings ---------------------------------------------------------

def _mapping_list(root, create):
    lists = elements(root, "MappingList")
    if len(lists) > 1:
        raise ValueError("Expected at most one MappingList in the CODESYS Telecontrol document.")
    if lists:
        return lists[0]
    if not create:
        return None
    mapping = root.ownerDocument.createElement("MappingList")
    root.insertBefore(mapping, root.firstChild)
    return mapping


def _referenced_ids(root):
    """Lowercase attribute values of all configuration nodes (mapping IDs among them)."""
    found = set()
    for config in elements(root, FORMATS["codesys"]["config"]):
        stack = [config]
        while stack:
            node = stack.pop()
            for i in range(node.attributes.length):
                found.add(node.attributes.item(i).value.strip(u"{}").lower())
            stack.extend(c for c in node.childNodes if c.nodeType == 1)
    return found


def _prune_mappings(root, ids):
    """Drop mapping items among ids that no configuration node refers to any more."""
    mapping = _mapping_list(root, False)
    if mapping is None or not ids:
        return
    used = _referenced_ids(root)
    for item in elements(mapping, "CMappingItem"):
        key = item.getAttribute("ID").strip(u"{}").lower()
        if key in ids and key not in used:
            mapping.removeChild(item)


def mapping_variables(original):
    """{mapping ID (lowercase): variable} of a CODESYS project description."""
    root = minidom.parseString(re.sub(r"^\s*<\?xml[^?]*\?>", u"", original).encode("utf-8")).documentElement
    mapping = _mapping_list(root, False)
    if mapping is None:
        return {}
    return dict((item.getAttribute("ID").strip(u"{}").lower(), item.getAttribute("Variable"))
                for item in elements(mapping, "CMappingItem"))


def _set_variables(node, variables, new_id):
    """variables: {property: (variable, dataType, unmappedValue)}. "" unmaps the property."""
    root = node.ownerDocument.documentElement
    replaced = set()
    for key in sorted(variables):
        variable, data_type, unmapped = variables[key]
        old = node.getAttribute(key).strip(u"{}").lower()
        if old:
            replaced.add(old)
        if not variable:
            node.setAttribute(key, unmapped)
            continue
        item_id = new_id()
        item = node.ownerDocument.createElement("CMappingItem")
        item.setAttribute("ID", item_id)
        item.setAttribute("Variable", variable)
        item.setAttribute("DataType", data_type)
        item.setAttribute("IsGVLVariable", "False")
        _mapping_list(root, True).appendChild(item)
        node.setAttribute(key, item_id)
    _prune_mappings(root, replaced)


def _new_mapping_id():
    return str(uuid.uuid4())


# --- node changes ------------------------------------------------------------------------

def append_node(original, parts, values, object_id, flavor="wago", variables=None, new_id=_new_mapping_id):
    def append(parent, kind, index):
        if len(elements(parent, kind)) != index:
            raise ValueError("Stored child count has changed.")
        node = parent.ownerDocument.createElement(kind)
        parent.appendChild(node)
        if flavor == "codesys":
            set_values(node, sorted(values.items()), flavor)
            _set_variables(node, variables or {}, new_id)
        else:
            set_values(node, [(u"ObjectID", object_id)] + sorted(values.items()))
    return modify_node(original, parts, append, flavor)


def _build(doc, tree):
    tag, attributes, children = tree
    node = doc.createElement(tag)
    for key, value in attributes:
        node.setAttribute(key, value)
    for child in children:
        node.appendChild(_build(doc, child))
    return node


def append_tree(original, parts, tree, variables=None, new_id=_new_mapping_id):
    """CODESYS: append a node subtree (tag, [(attribute, value)], [children]) and map its variables."""
    def append(parent, kind, index):
        if tree[0] != kind:
            raise ValueError("Node type and path differ.")
        if len(elements(parent, kind)) != index:
            raise ValueError("Stored child count has changed.")
        node = _build(parent.ownerDocument, tree)
        parent.appendChild(node)
        _set_variables(node, variables or {}, new_id)
    return modify_node(original, parts, append, "codesys")


def _subtree_values(node):
    found = set()
    stack = [node]
    while stack:
        current = stack.pop()
        for i in range(current.attributes.length):
            found.add(current.attributes.item(i).value.strip(u"{}").lower())
        stack.extend(c for c in current.childNodes if c.nodeType == 1)
    return found


def edit_node(original, parts, object_id, values, delete, flavor="wago", variables=None, new_id=_new_mapping_id):
    def edit(parent, kind, index):
        node = elements(parent, kind)[index]
        if flavor == "codesys":
            root = node.ownerDocument.documentElement
            if delete:
                removed = _subtree_values(node)
                parent.removeChild(node)
                _prune_mappings(root, removed)
            else:
                set_values(node, sorted(values.items()), flavor)
                _set_variables(node, variables or {}, new_id)
            return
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
    return modify_node(original, parts, edit, flavor)


def empty_codesys_description(version=None, program_guid=None):
    """Description of a new, empty CODESYS Telecontrol configuration."""
    return (u'<TLC_ProjectDescription Version="%s" Guid="%s"><MappingList />'
            u'<CIEC60870S_Configuration Text="Configuration" /><EnumList /><ExtendetData />'
            u'</TLC_ProjectDescription>') % (version or FORMATS["codesys"]["version"],
                                              program_guid or CODESYS_PROGRAM_GUID)


# --- the custom item on the configurator device -------------------------------------------

def _canonical(text):
    root = minidom.parseString(re.sub(r"^\s*<\?xml[^?]*\?>", u"", text).encode("utf-8")).documentElement

    def form(node):
        attrs = sorted((node.attributes.item(i).name, node.attributes.item(i).value)
                       for i in range(node.attributes.length))
        texts = u"".join(c.data for c in node.childNodes if c.nodeType in (3, 4)).strip()
        return (node.tagName, attrs, texts, [form(c) for c in node.childNodes if c.nodeType == 1])

    return form(root)


def _same_xml(stored, written, flavor):
    """WAGO keeps the item text as written; CODESYS re-serializes plain XML items."""
    if stored == written:
        return True
    return flavor == "codesys" and stored is not None and _canonical(stored) == _canonical(written)


def description_item(meta, flavor="wago"):
    name = FORMATS[flavor]["description"]
    items = meta.Object.Connectors.GetById(0).CustomItems
    matches = [(i, item) for i, item in enumerate(items) if item.Name == name]
    if len(matches) != 1:
        raise ValueError("Save the %s configuration in the IDE first; expected one project description."
                         % FORMATS[flavor]["label"])
    return items, matches[0]


def current_description(project, device, flavor="wago"):
    from codesys_api import object_manager
    meta = object_manager().GetObjectToRead(project.Object.handle, device.guid)
    items = meta.Object.Connectors.GetById(0).CustomItems
    for item in items:
        if item.Name == FORMATS[flavor]["description"]:
            return item.Data
    return None


def current_revision(project, device, flavor="wago"):
    data = current_description(project, device, flavor)
    return revision(data) if data is not None else None


def replace_description(project, device, transform, flavor="wago"):
    from codesys_api import object_manager
    manager = object_manager()
    meta = manager.GetObjectToModify(project.Object.handle, device.guid)
    stored = False
    try:
        items, (index, item) = description_item(meta, flavor)
        original = item.Data
        updated = transform(original)
        items.Remove(item)
        inserted = items.Add(updated, index)
        if inserted.Name != FORMATS[flavor]["description"] or not _same_xml(inserted.Data, updated, flavor):
            raise ValueError("CODESYS did not accept the %s project description." % FORMATS[flavor]["label"])
        # CODESYS re-serializes plain XML items; keep its form so a rollback can compare it.
        updated = inserted.Data
        manager.SetObject(meta, True, None)
        stored = True
        return original, updated
    finally:
        if not stored:
            manager.SetObject(meta, False, None)


def initialize_codesys_description(project, device, description):
    """Store the description on a configurator device that has none yet."""
    from codesys_api import object_manager
    manager = object_manager()
    meta = manager.GetObjectToModify(project.Object.handle, device.guid)
    stored = False
    try:
        items = meta.Object.Connectors.GetById(0).CustomItems
        if any(item.Name == FORMATS["codesys"]["description"] for item in items):
            raise ValueError("The configurator already has a project description.")
        inserted = items.Add(description, items.Count)
        if inserted.Name != FORMATS["codesys"]["description"] or not _same_xml(inserted.Data, description, "codesys"):
            raise ValueError("CODESYS did not accept the CODESYS Telecontrol project description.")
        manager.SetObject(meta, True, None)
        stored = True
    finally:
        if not stored:
            manager.SetObject(meta, False, None)
