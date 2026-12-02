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
start with CODESYS defaults; configure addresses, registers, and channel mappings
in the device editor. This operation does not download the project or contact a PLC.

On the WAGO PFC300 test project, Ethernet used device version `4.2.0.0` and the
Modbus devices used `4.6.0.0`. The target rejected a second Modbus COM adapter;
reuse the existing adapter or check the controller's supported topology.
