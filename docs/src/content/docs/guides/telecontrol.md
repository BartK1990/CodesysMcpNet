---
title: WAGO Telecontrol
description: Inspect and create protocol stations and points in the WAGO Telecontrol Configurator.
---

Call `telecontrol_node` (`GET /telecontrol/node`) with the project-relative path
of the **controller**, for example `_750_8302_PFC300`. The controller must contain
a WAGO Telecontrol Configurator device and the plug-in must be installed in the
selected CODESYS profile. This integration uses the WAGO 1.6.9.0 object model.
The CODESYS soft PLC protocols (the CODESYS Telecontrol IEC 60870-5-104 server and
CODESYS DNP3 SL) are different products with their own libraries and runtime; the same tool
names handle them separately, see [IEC 104 and DNP3](../iec104-dnp3/).

Omit `path` and `nodeId` to start at **Configuration**. The response includes the node's
`id`, `name`, `type`, its direct `children` and the `allowedTypes` advertised by
the plug-in. Pass a child's `path` to inspect the next level. IDs are local to
the open WAGO model and may change after a save and reopen. An empty
configuration can still list DNP3, IEC 60870 and IEC 61850 station types.
Available types depend on the parent; license and station limits can also apply.

## Create a station or point

:::caution[IEC 61850 Sampled Values subscriber · WAGO 1.6.9.0]
Do not create `CIEC61850SV_Subscriber` with `telecontrol_create` or
`POST /telecontrol/create`, even if `nextPaths` lists it. In two tests the
project was saved, but reopening it in headless CODESYS timed out. A fresh
headless session also timed out on an affected copy.
:::

On copies of a PFC300 project, MCP creation and readback after reopening were
verified for DNP3 Ethernet and serial masters and slaves; IEC 60870-5-104
master, slave and redundant slave; and IEC 61850 client, server, GOOSE
publisher configuration and GOOSE subscriber. These checks covered project
objects and representative points, not code generation or live PLC traffic.

**Offline** means the change is saved to the `.project` file on the engineering
computer. No connection to a PLC is required. `telecontrol_create` appends one
node to a saved WAGO 1.6.9.0 configuration, keeping the existing configurator
device. Call `telecontrol_node` first and choose an entry from `nextPaths`.
For example, to add the first DNP3 slave:

```json
{"request":{"controllerPath":"_750_8302_PFC300","path":"CServerDNP3[0]"}}
```

For `POST /telecontrol/create`, send the inner `request` object. Inspect the new
station by path for its available children. For a DNP3 binary input, create
`CApplLayer[0]` under the slave, then `CGrpBinaryInput[0]` under that layer. The
point itself can set WAGO properties at creation:

```json
{
  "request": {
    "controllerPath": "_750_8302_PFC300",
    "path": "CServerDNP3[0]/CApplLayer[0]/CGrpBinaryInput[0]/CBinaryInput[0]",
    "properties": {"DatapointName": "BreakerClosed", "Index": "0"}
  }
}
```

The bracketed number is the zero-based sibling position **within that node
type**, not a protocol address. Existing paths are rejected. `properties` takes
string values. To discover the fields **before** creating a child, call
`telecontrol_node` on its parent with `childType` set to an entry in `allowedTypes`;
`childDefaults` lists its field names and default values. Each creation saves, reopens, and checks the new node and its
requested values. The response includes `path`, `type`, `name`, `id`, `created`
and `saved`. Re-read paths if someone reorders the configuration in the IDE.

The tool creates engineering objects. Configure or review PLC variable mappings,
protocol addresses and required child objects, then use the configurator's
**Check** and **Generate code** commands before deployment.

## Edit and remove nodes

To **edit or remove** a node, first read it with `telecontrol_node`. Use its
`path` and `revision` (a fingerprint of the stored configuration) in
`telecontrol_update` or `telecontrol_delete`. `propertyValues` contains the
current scalar values. An update takes a `properties` object, for example
`{"DatapointName":"MainBreakerClosed"}`; omitted fields stay unchanged.
Re-read after an edit, since the revision changes. Deletion of a nonempty
station or group requires `includeChildren: true`. `canDelete` reports whether
WAGO allows individual removal. For example, the IEC 61850 client model can
mark a `DataAttribute` non-deletable even when it is editable. Manage those
points in their IEC 61850 model. Re-read siblings after deletion because their indices may shift.
The server saves and verifies the change after reopening the project.

To remove the entire configurator device, use `protocol_devices`, then
`protocol_device_delete` with its exact `path`, its `id` as `deviceId`, and
`includeChildren: true`. Generated PLC code and external references are not
automatically removed.

## Bulk interchange

`telecontrol_node` is read-only. For bulk engineering, WAGO documents different
interchange formats for each protocol:

- **DNP3:** import or export point lists as CSV. DNP3 Device Profile interchange
  also covers device configuration. Check object indices after a merge.
- **IEC 60870:** use CSV for point lists within a configured station. A point
  list is not a backup of the entire station.
- **IEC 61850:** use SCL files. WAGO lists ICD, SCD, SSD and CID as inputs;
  supported elements depend on the client or server role.

See the [WAGO protocol overview](https://www.wago.com/global/power-engineering/renewable-energy-generation/reliable-telecontrol-technology/telecontrol-technology-rtu)
and the [1.6.9.0 package and protocol manuals](https://downloadcenter.wago.com/wago/software/details/mcev37xitstrd821u2q).
