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
