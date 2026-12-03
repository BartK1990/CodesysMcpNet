---
title: Modbus devices
description: Create CODESYS TCP and serial Modbus clients and servers offline.
---

`modbus_create` (`POST /modbus/create`) adds one device to the configured project.
Specify an existing parent by its project-relative device-tree path, a new IEC
identifier as the name, and the exact device-description version installed in
the CODESYS Device Repository. The version belongs to the device, not the IDE.

| What the PLC should do | TCP kind | Serial kind | Parent |
| --- | --- | --- | --- |
| Provide the bus adapter | `ethernet` | `serial-com` | Controller |
| Poll other devices (master/client) | `tcp-client` | `serial-client` | Bus adapter |
| Represent a slave polled by this client | `tcp-remote-server` | `serial-remote-server` | Client |
| Answer requests as a slave/server | `tcp-local-server` | `serial-local-server` | Bus adapter |

For example, with an existing Ethernet adapter named `Eth` below `PLC`:

```json
{"parentPath":"PLC/Eth","name":"MeterClient","kind":"tcp-client","version":"4.6.0.0"}
```

The response includes `created`, `saved`, `kind`, `version`, and the new `path`
(here `PLC/Eth/MeterClient`). Use that path as the parent to add a remote server.

For example, the next MCP call to `modbus_create` takes these tool arguments:

```json
{"request":{"parentPath":"PLC/Eth/MeterClient","name":"Meter01","kind":"tcp-remote-server","version":"4.6.0.0"}}
```

For REST, send the inner `request` object as the body of `POST /modbus/create`.
Each successful call saves separately. Existing names are rejected. Devices
start with CODESYS defaults. This operation does not download the project or contact a PLC.

On the WAGO PFC300 test project, Ethernet used device version `4.2.0.0` and the
Modbus devices used `4.6.0.0`. The target rejected a second Modbus COM adapter;
reuse the existing adapter or check the controller's supported topology.

## Polling channels and register mappings

Use `modbus_channels` with the remote server's `path` to read channel IDs,
address ranges and a `revision`. For `modbus_channel_write`, pass that `path`
and `revision` with:

- `action: "create"` and `channel`, for example `{"name":"Meter","functionCode":3,"readOffset":100,"readLength":2}`.
  New channels default to cyclic reads at 100 ms.
- `action: "update"`, `channelId`, and only the fields to change in `channel`:
  `name`, `comment`, `cycleMs`, `functionCode`, `readOffset`, `readLength`,
  `writeOffset`, or `writeLength`. Offsets are zero-based. Changing function
  code or length recreates the channel's I/O and requires `resetMappings: true`.
- `action: "delete"` and `channelId` to remove that channel including its I/O.

These are TCP/serial **remote** server polling channels, not a local server's
register bank. For local or remote servers, `modbus_mappings` lists the actual
mappable elements. To bind, rename or clear an IEC variable, call
`modbus_mapping_set` with the same device `path`, returned `deviceId`, and the
entry's `connectorId`, `parameterId` and `elements`. Copy the listed `variable`
to `expectedVariable`, and supply the new `variable`; use `""` to clear it.
Clearing a binding leaves the register/channel in place.
Read the mappings again after editing a channel: CODESYS can assign new
I/O parameter IDs when its address changes. Mapping results are paged: pass
`nextOffset` as `offset` until it is null (`limit` defaults to 500; maximum 5000).

## Remove a device

`protocol_devices` lists supported devices with `path`, `kind`, `id` and
`hasChildren`. Pass the exact `path` and `id` (as `deviceId`) to
`protocol_device_delete`. Set `includeChildren: true` for a subtree. Removing
a remote server removes all its polling channels. This does not rewrite
references in PLC code or delete the controller.
