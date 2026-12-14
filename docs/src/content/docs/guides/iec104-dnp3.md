---
title: IEC 104 and DNP3 (CODESYS runtime)
description: Create, edit and delete IEC 60870-5-104 server stations and points, and DNP3 device helpers, for CODESYS soft PLCs.
---

This page covers the protocol add-ons that CODESYS itself provides for its runtimes
(CODESYS Control Win, Control for Linux and other soft PLCs). They are separate products from
[WAGO Telecontrol](../telecontrol/): a different configurator plug-in, project format,
generated code (CODESYS `TC` library function blocks such as `TC.fb87s_Server104E1`, the
`DNP3` library) and runtime components. The `telecontrol_*` tools share their names only;
they detect which configurator is present and handle each one separately.

| Protocol | CODESYS package | Device in the device tree | Where points live |
| --- | --- | --- | --- |
| IEC 60870-5-104 server | Telecontrol (configurator plug-in 1.1.4.0) | **Telecontrol Configurator** (`codesys-telecontrol`) directly below the controller | In the configurator: stations (ASDU), groups and information objects |
| DNP3 outstation | CODESYS DNP3 SL 2.x | **DNP3 ETH device helper** (`dnp3-eth-helper`) below an Ethernet adapter | In ST code that uses the `DNP3` library |

Both add-ons must be installed in the profile that the server uses.

## Add or remove the devices

`protocol_device_create` (`POST /protocol/device/create`) adds a device by name, parent
path, kind and the device-description version installed in the Device Repository. It
accepts the [Modbus](../modbus/) kinds and these two:

```json
{"request":{"parentPath":"Device","name":"IEC104_Config","kind":"codesys-telecontrol","version":"1.0.2.0"}}
```

```json
{"request":{"parentPath":"Device/Ethernet","name":"DNP3_Outstation","kind":"dnp3-eth-helper","version":"2.0.0.0"}}
```

A controller has at most one Telecontrol Configurator. A new one starts with an empty
configuration that you can fill with `telecontrol_create`. The DNP3 helper must sit below an
Ethernet adapter (`ethernet`). CODESYS adds the `DNP3` library reference for it.

`protocol_devices` lists both kinds with their `id`. `protocol_device_delete` removes them.
Deleting a configurator needs `includeChildren: true` and removes its whole IEC 104
configuration. Code that the configurator generated earlier (the `IEC60870 Server` folder,
`GVSysTC`, `prgTC_Main`, the `SysTelecontrol` task) is not removed.

## IEC 60870-5-104 stations and points

The `telecontrol_*` tools detect the configurator below `controllerPath`. For the CODESYS
configurator the responses say `"configurator": "codesys"`. Start with
`telecontrol_node` and no `path`:

```json
{"controllerPath":"Device"}
```

The hierarchy is:

```text
CIEC60870S_Configuration                     (path "")
└─ CIEC60870S_Server[n]                      IEC 60870-5 server (up to 2)
   ├─ CIEC60870S_LinkLayer[0]
   │  └─ CIEC60870S_Ethernet[0]              104 link: k, w, t1–t3, command options
   │     └─ CIEC60870S_EthernetCon[n]        client connection: TCPPort, permitted IPs
   └─ CIEC60870S_ASDULayer[n]                station, ASDUAdr (up to 4)
      ├─ CIEC60870S_Grp_M_SP[0]              group per type identification
      │  └─ CIEC60870S_Obj_M_SP[n]           information object (point)
      ├─ … M_DP, M_ST, M_BO, M_ME, M_IT
      └─ … C_SC, C_DC, C_RC, C_SE, C_BO
```

Creating a server also creates its mandatory link layer, connection and first ASDU with
all groups. Creating an ASDU also creates its groups. Groups cannot be removed on their own.

### Create a point

Read the group with `childType` to see the point's properties and variable slots:

```json
{"controllerPath":"Device","path":"CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0]/CIEC60870S_Grp_M_ME[0]","childType":"CIEC60870S_Obj_M_ME"}
```

`childDefaults` lists the scalar properties; `childVariables` lists the slots that link the
point to PLC variables, with their IEC data type and direction (`I` monitored, `O` command).
Then create the point at the path from `nextPaths`:

```json
{
  "request": {
    "controllerPath": "Device",
    "path": "CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0]/CIEC60870S_Grp_M_ME[0]/CIEC60870S_Obj_M_ME[0]",
    "properties": {"InfoObjAdr": "2001", "InfoObjTyp_ME": "13", "Comment": "Active power"},
    "variables": {"IEC754": "GVL_Plant.rActivePower"}
  }
}
```

- **Address.** Without `InfoObjAdr`, the configurator assigns the next free information
  object address in the station. The stored address bytes are `InfoObjAdr1..3` (structure from
  the ASDU's `ObjectAddrInput_Flexible`, e.g. `8-8-8`). When you pass `InfoObjAdr`, the server
  splits it into those bytes. The response's `text` shows the result, e.g.
  `[TI13] [0.7.209 = 2001] Measured value`.
- **Variables.** Give each slot an existing PLC variable, qualified as you would write it in
  ST (`GVL.x`, `PLC_PRG.x`, `GVL.arr[3]`). The name and type are not checked against the
  application: compile after generating code. Variables cannot be set through `properties`.

### Edit or delete

Read the node to get `revision`, `propertyValues` and `variables`. Pass them to
`telecontrol_update` with `properties`, `variables` or both. An empty string removes a
variable mapping:

```json
{"request":{"controllerPath":"Device","path":"…/CIEC60870S_Obj_M_ME[0]","revision":"…","properties":{"Comment":"P total"},"variables":{"IEC754":"GVL_Plant.rPTotal","BL":""}}}
```

`telecontrol_delete` removes a point, an ASDU or a server (`includeChildren: true` for a
subtree). Mapping entries that no point uses any more are removed with it. Re-read the
siblings afterwards, because their indices shift.

Each change is saved, the project is reopened and the new state is checked through the
plug-in; on a mismatch the previous configuration is restored. Variables shown with
`"configuratorGvl": true` are declared by the configurator itself in `GVSysTC`.

### Generate code

The create, update and delete tools change the configuration only. `telecontrol_generate`
(`POST /telecontrol/generate`, `{"controllerPath":"Device"}`) then does what **Check** and
**Generate code** do in the IDE, and saves the project:

1. It runs the configurator's plausibility check. Errors such as an object address used
   twice stop generation and are returned; warnings are returned in `warnings`.
2. It deletes the existing `SysTelecontrol_Task…` and lets the generator create it again
   from the server's `TaskInterval` and `TaskPriority` (listed in `recreatedTasks`). The
   generator rejects a task created in an earlier CODESYS session with *The object GUID …
   is not valid*.
3. It regenerates the `IEC60870 Server` folder (`fbIEC60870_Server1` with one
   `TC.fb87s_InfOb…` instance per point and the variable assignments), `GVSysTC` and
   `prgTC_Main`. Manual edits to these objects are lost. The response lists them in `objects`.

Message boxes that the plug-in opens while generating are closed automatically, and their
text is returned as the error. Nothing is saved in that case. Run `compile` afterwards, then download.

```json
{"controllerPath":"Device","generated":true,"saved":true,"warnings":[],
 "recreatedTasks":["Device/Plc Logic/Application/Task Configuration/SysTelecontrol_Task10"],
 "objects":["Device/Plc Logic/Application/GVSysTC","Device/Plc Logic/Application/IEC60870 Server", "…"]}
```

On a CODESYS 3.5 SP22 Patch 4 test project, points created and mapped with these tools
generated the expected assignments (for example
`fbInfoObj_M_ME_13_0001_0007D1.rI_MEf := GVL_Plant.rActivePower;` for address 2001) and a
clean build gave 0 errors and 0 warnings. The configuration, mappings and generated
code were unchanged after reopening the project.

The WAGO Telecontrol Configurator is a different product; for it, use **Generate code** in the IDE.

## DNP3 outstations and points

CODESYS DNP3 SL has no point configurator: an outstation, its IP or serial settings and its
data model are function block instances in your application. The DNP3 ETH device helper
only links the outstation to the Ethernet adapter. For an outline, see the CODESYS DNP3 example
`Outstation_Overview_and_Dataflow_ST` in the package examples.

DNP3 SL points are elements of `ARRAY[..] OF DNP3.<PointType>` declarations with initializers, e.g.
`anlgIns : ARRAY[0..7] OF DNP3.AnalogInput := [(Description := 'MyAnlgIn_1', Number := 0, …), …]`.
Use `dnp3_points` and `dnp3_point_update` to list and change them:

1. `dnp3_points` lists, per POU/GVL/DUT, the point arrays (`variable`, `pointType`, bounds,
   `editable`, `warnings` and the `points` with `index`, `number`, `description` and `fields`),
   the groups (`DNP3.Group*`, with `pointsArray` and `numPoints`), data models and outstations.
   Narrow it with `object` or `variable`; `includePoints: false` lists only the structure.
2. `library_types` with `{"type":"DNP3.BinaryInput"}` lists the point type's fields (including
   inherited ones such as `Number`, `Description`, `EventClass`), also from the compiled `DNP3` library.
3. `dnp3_point_update` changes one array: `add`, `update` and `remove` (applied in that order)
   select points by `number` or `index`; field values are ST expressions.
4. Run `compile` to check the result.

```json
{"variable":"binIns",
 "add":[{"fields":{"Description":"'Pump 1 running'","pValue":"ADR(binInData[3])"}}],
 "update":[{"number":10,"fields":{"EventClass":"DNP3.Constants.TMWDEFS_CLASS_MASK_TWO"}}]}
```

A new point gets `Number` max+1 unless you give one; numbers must stay unique. The array's upper
bound is rewritten, and so is `numPoints` of every group with `aPoints := ADR(array)`: a
constant initialized with `SIZEOF(array)/SIZEOF(array[0])` follows automatically (the result
notes it), an integer-literal constant is rewritten. Untouched points keep their exact text, and
the project is saved.

Arrays without an initializer (filled in code, like `bi : ARRAY[0..199] OF DNP3.BinaryInput`
in a big data model) are listed with `editable: false`; change those with `pou_update`.

A new Ethernet outstation needs a DNP3 ETH device helper, an outstation configuration and a
data model, all connected in ST.
