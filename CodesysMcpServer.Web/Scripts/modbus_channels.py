# -*- coding: utf-8 -*-
"""Offline TCP/serial remote-server channels, using the CODESYS editor's channel model."""
from __future__ import print_function

import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcp_io
from codesys_api import Application, object_manager


FIELDS = {"name": "stName", "comment": "stComment", "functionCode": "usFunctionCode",
          "readOffset": "usReadOffset", "readLength": "usReadLength", "writeOffset": "usWriteOffset",
          "writeLength": "usWriteLength", "cycleMs": "uiCycleTime"}
READ_MAX = {1: 2000, 2: 2000, 3: 125, 4: 125, 23: 125}
WRITE_MAX = {5: 1, 6: 1, 15: 1968, 16: 123, 23: 121}


def describe(item):
    result = {}
    for key, field in FIELDS.items():
        value = getattr(item, field)
        result[key] = value if key in ("name", "comment") else int(value)
    result.update(id=int(item.uiParamID), trigger=str(item.triggerType))
    return result


def snapshot(device, items):
    channels = [describe(item) for item in items]
    stamp = json.dumps([str(device.guid), channels], sort_keys=True).encode("utf-8")
    return {"channels": channels, "revision": hashlib.sha256(stamp).hexdigest()}


def validate(item):
    code = int(item.usFunctionCode)
    if code not in READ_MAX and code not in WRITE_MAX:
        raise ValueError("Unsupported Modbus function code: " + str(code))
    if not item.stName or not item.stName.strip():
        raise ValueError("A channel name is required.")
    for limits, offset, length in [(READ_MAX, item.usReadOffset, item.usReadLength),
                                   (WRITE_MAX, item.usWriteOffset, item.usWriteLength)]:
        if code in limits and (length < 1 or length > limits[code] or offset + length > 65536):
            raise ValueError("Invalid address range or length for function code " + str(code))
    if str(item.triggerType) == "CYCLIC" and not item.uiCycleTime:
        raise ValueError("A cyclic channel requires cycleMs > 0.")


def handler(request):
    import System
    from System.Reflection import BindingFlags

    project = Application().OpenProject(mcp_io.require(request, "projectPath"))
    device = project.ResolveParent(mcp_io.require(request, "path"))
    ident = device.get_device_identification()
    if (ident.type, ident.id) not in ((89, "0000 0005"), (91, "0000 0001")):
        raise ValueError("Select a Modbus TCP or serial remote server under a client.")
    assembly = next((a for a in System.AppDomain.CurrentDomain.GetAssemblies()
                     if a.GetName().Name == "DeviceEditorModbus.plugin"), None)
    if assembly is None:
        raise RuntimeError("The CODESYS Modbus editor is not loaded in this profile.")
    namespace = "_3S.CoDeSys.DeviceEditorModbus."
    factory = assembly.GetType(namespace + "New.ChannelDataBase").GetMethod("Create")
    manager = object_manager()
    action = request.get("action", "list")
    writable = action != "list"
    acquire = manager.GetObjectToModify if writable else manager.GetObjectToRead
    meta = acquire(project.Object.handle, device.guid)
    stored = False
    try:
        connector = meta.Object.Connectors.GetById(1)
        editor = factory.Invoke(None, System.Array[System.Object]([connector]))
        contract = assembly.GetType(namespace + "New.IChannelData")

        def call(name, *args):
            return contract.GetMethod(name).Invoke(editor, System.Array[System.Object](args))

        items = call("LoadSlaveChannels", connector)
        before = snapshot(device, items)
        if not writable:
            return before
        if before["revision"] != request.get("revision"):
            raise ValueError("Stale revision; list the channels again.")
        values = request.get("channel") or {}
        values = dict((k, v) for k, v in values.items() if v is not None)
        if action == "create":
            maximum = int(call("get_MaxChannels"))
            if maximum > 0 and items.Count >= maximum:
                raise ValueError("The maximum channel count has been reached.")
            item = System.Activator.CreateInstance(assembly.GetType(namespace + "ModbusChannelItem"))
            item.uiParamID = call("GetNextAvailableParamID", items)
            item.usFunctionCode = 3
            item.usReadLength = 1
            item.usWriteLength = 1
            item.uiCycleTime = 100
            item.triggerType = System.Enum.Parse(item.triggerType.GetType(), "CYCLIC")
        else:
            item = next((i for i in items if i.uiParamID == request.get("channelId")), None)
            if item is None:
                raise ValueError("Channel ID not found.")
        channel_id = int(item.uiParamID)
        if action == "delete":
            call("RemoveSingleChannel", connector, item)
        else:
            if not values:
                raise ValueError("Provide channel fields to create or update.")
            resize = action == "update" and any(k in values and values[k] != getattr(item, FIELDS[k])
                                                  for k in ("functionCode", "readLength", "writeLength"))
            if resize and not request.get("resetMappings"):
                raise ValueError("Changing channel layout requires resetMappings=true.")
            if resize:
                call("RemoveSingleChannel", connector, item)
            for key, value in values.items():
                setattr(item, FIELDS[key], value)
            validate(item)
            if any(i.uiParamID != channel_id and i.stName.lower() == item.stName.lower() for i in items):
                raise ValueError("Channel name already exists.")
            preset_type = assembly.GetType(namespace + "New.PresetFactory")
            flags = BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic
            presets = preset_type.GetMethod("Create", flags).Invoke(None, System.Array[System.Object]([connector, True]))
            if action == "create" or resize:
                call("CreateSlaveChannel", connector, item, presets)
            else:
                call("UpdateSlaveChannel", connector, item, presets)
        result = snapshot(device, call("LoadSlaveChannels", connector))
        after = next((c for c in result["channels"] if c["id"] == channel_id), None)
        if action == "delete":
            if after is not None:
                raise RuntimeError("CODESYS did not remove the channel.")
        elif after is None or any(after[k] != v for k, v in values.items()):
            raise RuntimeError("CODESYS did not retain the requested channel fields.")
        manager.SetObject(meta, True, None)
        stored = True
        project.Save()
        result.update(saved=True, channelId=channel_id)
        return result
    finally:
        if writable and not stored:
            manager.SetObject(meta, False, None)


mcp_io.run(handler)
