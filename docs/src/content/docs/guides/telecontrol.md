---
title: WAGO Telecontrol
description: Inspect protocol stations and points in the WAGO Telecontrol Configurator.
---

Call `telecontrol_node` (`GET /telecontrol/node`) with the project-relative path
of the **controller**, for example `_750_8302_PFC300`. The controller must contain
a WAGO Telecontrol Configurator device and the plug-in must be installed in the
selected CODESYS profile. This integration uses the WAGO 1.6.9.0 object model.

Omit `nodeId` to start at **Configuration**. The response includes the node's
`id`, `name`, `type`, its direct `children` and the `allowedTypes` advertised by
the plug-in. Pass a child's `id` as `nodeId` to inspect the next level. An empty
configuration can still list DNP3, IEC 60870 and IEC 61850 station types.
Available types depend on the parent; license and station limits can also apply.

## Engineering stations and points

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

### Headless creation: feasibility result

On a disposable copy of a PFC300 project, CODESYS native device export/import
preserved all six tested station roles: DNP3 Ethernet master and slave, IEC
60870-5-104 master and slave, and IEC 61850 client and server. After closing and
reopening the project, the WAGO plug-in also recognized a DNP3 slave binary
input beneath **Appl. Layer → Group Binary Input**.

The experiment modified the embedded `WAGOTLC_ProjectDescription` in the
export of a single configurator device. Import at the project root skipped
the device; removing the device on the disposable copy and importing it under
the controller worked. This establishes that offline creation can persist. It
does not establish that replacing a populated device preserves existing
mappings or generated-code references. Code generation, PLC variable binding
and runtime communication were not tested. No MCP write tool uses this path.
