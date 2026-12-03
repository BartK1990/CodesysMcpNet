---
title: MCP tools
description: The tools the server exposes to MCP clients.
---

All tools act on the project configured on the
[settings page](/CodesysMcpNet/guides/settings-page/). Every tool except `projects` also takes
an optional `project` argument (a configured project's name or full path) to pick one of
several projects — see [Multiple projects](/CodesysMcpNet/guides/multiple-projects/); omit it
for the default project. The read tools also take an optional `library` argument that reads a
library the project references instead — see [Libraries](/CodesysMcpNet/guides/libraries/).
A failed validation or script run is
returned to the client as a tool error whose message carries the details (including the
Python traceback).

## Projects

| Tool | Inputs | Returns |
|---|---|---|
| `projects` | – | Configured projects: `name`, `path`, `kind` (`project`, or `library` for a configured `.library` file — see [Libraries](/CodesysMcpNet/guides/libraries/)), `isDefault`, `exists`, the state of its CODESYS `session`, and `passwordNeeded` when the project's password has to be entered on the settings page. |

## Read

| Tool | Inputs | Returns |
|---|---|---|
| `structure` | `library?` | Full project structure: applications, folders, POUs, GVLs, DUTs and ENUMs, plus `kind`. For a configured library, `libraryInfo` (title, version, company, default namespace, ...). |
| `libraries` | – | Library references of the project, each with the `source` file it can be read from (or null). |
| `pou_content` | `name`, `library?` | Declaration and implementation of a POU. Use `Parent.Member` for a method, action, property or transition (e.g. `FB_Motor.Reset`) and `Parent.Property.Get` for a property accessor. |
| `gvl_content` | `name`, `filter?`, `library?` | Variables of a GVL with types and initial values. `filter` is a case-insensitive wildcard (`*Fault*`, `x?Run`) or substring; with a filter the full declaration text is omitted. |
| `dut_content` | `name`, `library?` | Fields of a STRUCT/UNION DUT. |
| `enum_content` | `name`, `library?` | Values of an ENUM. |
| `search_text` | `pattern`, `regex?`, `caseSensitive?`, `ignoreComments?`, `maxResults?`, `library?` | One hit per matching line in all declarations and implementations: POU, member, section, line number and text. Graphical bodies (FBD/LD/CFC/SFC) are not searchable and are listed separately. |
| `task_config` | – | Every task with kind, priority, interval, event, watchdog and the POUs it calls, in call order. `duplicatePous` lists POUs a task calls more than once. Per task configuration also `systemEvents` (configured System Event handlers) and `availableSystemEvents` (the events the target offers). |
| `recipes` | `definition?`, `filter?`, `recipe?`, `offset?`, `maxVariables?`, `application?` | Without `definition`: every Recipe Manager with its settings and the variable count and recipe names of each recipe definition. With it: the definition's variables (expression, type, name, comment, min/max) with their value in every recipe (or only in `recipe`), paged — `maxVariables` per call (default 500, max 5000), continue with `offset` = the previous `nextOffset`; `filter` is a wildcard or substring on the expression or name. |

## Write

| Tool | Inputs | Effect |
|---|---|---|
| `pou_update` | `pouName`, `newCode?`, `newDeclaration?` | Supply at least one replacement. Omitted parts are preserved. |
| `pou_create` | `name`, `type` (`PRG`/`FB`/`FUN`/`ITF`), `language?`, `returnType?`, `parentPath?`, `declaration?`, `implementation?` | Creates a POU or interface (`ITF` or `INTERFACE`). To implement an interface, include `IMPLEMENTS` in the FB declaration. |
| `object_delete` | `path` | Deletes a POU, interface, member, GVL, DUT or enum including children and saves. Requires the exact project-relative path; references remain. |
| `gvl_create` | `name`, `parentPath?`, `variables?` | Creates a global variable list. |
| `modbus_create` | `name`, `parentPath`, `kind`, `version` | Adds a [Modbus device or adapter](../../guides/modbus/) with default parameters and saves. |
| `modbus_channels` | `path` | Inspect a remote server's cyclic/application polling channels, IDs and revision. |
| `modbus_channel_write` | `path`, `action`, `revision`, `channelId?`, `channel?`, `resetMappings?` | Create, update or delete one polling channel. |
| `modbus_mappings` | `path`, `offset?`, `limit?` | Inspect device/connector I/O elements and existing bindings; continue with `nextOffset`. |
| `modbus_mapping_set` | `path`, `deviceId`, `parameterId`, `connectorId?`, `elements`, `expectedVariable`, `variable` | Bind an IEC variable or clear a binding. |
| `protocol_devices`, `protocol_device_delete` | List: no required arguments. Delete: `path`, `deviceId`, `includeChildren?`. | Inspect or remove Modbus devices/adapters, DNP3 ETH device helpers, and WAGO and CODESYS Telecontrol configurators. |
| `protocol_device_create` | `name`, `parentPath`, `kind`, `version` | Adds a Modbus device, a `dnp3-eth-helper` or a `codesys-telecontrol` configurator ([IEC 104 and DNP3](../../guides/iec104-dnp3/)) and saves. |
| `telecontrol_update` | `controllerPath`, `path`, `revision`, `properties?`, `variables?` | Set scalar properties on an existing WAGO or CODESYS node; for CODESYS also map or unmap PLC variables. |
| `telecontrol_delete` | `controllerPath`, `path`, `revision`, `includeChildren?` | Delete a WAGO or CODESYS Telecontrol point, group or station. |
| `telecontrol_generate` | `controllerPath` | CODESYS IEC 104 only: runs the configurator check and Generate code, re-creates the `SysTelecontrol` task and saves ([details](../../guides/iec104-dnp3/#generate-code)). Run `compile` afterwards. |
| `telecontrol_node` | `controllerPath`, `path?` or `nodeId?`, `childType?` | Lists children and candidate creation paths; previews a child type's scalar property defaults. For CODESYS also returns `variables` (and `childVariables`). |
| `telecontrol_create` | `controllerPath`, `path`, `properties?`, `variables?` | Appends a [WAGO](../../guides/telecontrol/) or [CODESYS IEC 104](../../guides/iec104-dnp3/) configurator node and verifies it after reopening the project. On 1.6.9.0, do not create `CIEC61850SV_Subscriber`: headless reopen can time out. |
| `dut_create` | `name`, `fields`, `baseType?`, `parentPath?` | Creates a STRUCT. |
| `enum_create` | `name`, `values` (e.g. `["Idle := 3", "Busy"]`), `baseType?`, `parentPath?` | Creates an ENUM. |
| `system_event_update` | `event`, `function?`, `active?`, `remove?`, `createFunction?` (default true), `parentPath?`, `application?` | Adds, changes or removes the handler of one System Event and saves the project. A missing function is created with the event's interface; the target's event libraries are referenced when missing. See [System Events](/guides/system-events/). |
| `recipe_update` | `definition`, `application?`, `create?`, `variables?` (`[{variable, name?, comment?, minValue?, maxValue?}]`), `removeVariables?`, `recipes?` (`[{name, values?: {variable: value}}]`), `removeRecipes?` | Changes one recipe definition and saves the project: removes recipes and variables, adds or updates variables, creates recipes or sets their values. With `create`, a missing definition is created in the application's Recipe Manager (which must exist). All names are checked before anything changes; values outside min/max and unresolved variable types come back as `warnings`. |

## Build

| Tool | Inputs | Effect |
|---|---|---|
| `compile` | `clean?`, `saveAfterCompile?` | Generates code for every application and returns the verdict. A configured library has no application, so its objects are checked instead. Each message has `severity`, `text` (with its code, e.g. `C0046`), `object`, and `section` (`implementation`/`declaration`), 1-based `line` and `column` within that section, and the `length` of the flagged token. A build with only warnings still has `success: true`. `messagesAvailable` tells whether the compiler message list could be read on this CODESYS version; `success` is always meaningful. |
