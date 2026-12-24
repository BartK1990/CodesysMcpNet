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

All tools are enabled by default. Switch single ones off on the settings page's
[Tools tab](/CodesysMcpNet/guides/settings-page/#tools-tab): a disabled tool is not listed to
clients and calls to it are rejected.

## Projects

| Tool | Inputs | Returns |
|---|---|---|
| `projects` | – | Configured projects: `name`, `path`, `kind` (`project`, or `library` for a configured `.library` file — see [Libraries](/CodesysMcpNet/guides/libraries/)), `isDefault`, `exists`, the state of its CODESYS `session`, and `passwordNeeded` when the project's password has to be entered on the settings page. |

## Read

| Tool | Inputs | Returns |
|---|---|---|
| `structure` | `library?` | Full project structure: applications, folders, POUs, GVLs, DUTs and ENUMs, plus `kind`. For a configured library, `libraryInfo` (title, version, company, default namespace, ...). |
| `libraries` | – | Library references of the project, each with the `source` file it can be read from (or null). |
| `library_types` | `library?`, `type?`, `filter?`, `offset?`, `maxTypes?`, `application?` | Types of referenced libraries, compiled ones included (reads CODESYS's precompiled signatures; `dut_content` and the other read tools only read source libraries). With `type` (`DNP3.BinaryInput`): the members with section (`VAR_INPUT`, `PROPERTY`, ...), type, initial value, comment and `inheritedFrom`. Otherwise a list `{total, offset, types: [{name, kind, library}], nextOffset?}`, filtered by `library` and `filter` (wildcard or substring). |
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
| `pou_update` | `pouName`, `newCode?`, `newDeclaration?` | Supply at least one replacement. Omitted parts are preserved. To change a few variables, use `variables_update` instead of resending the declaration. |
| `pou_create` | `name`, `type` (`PRG`/`FB`/`FUN`/`ITF`), `language?`, `returnType?`, `parentPath?`, `declaration?`, `implementation?` | Creates a POU or interface (`ITF` or `INTERFACE`). To implement an interface, include `IMPLEMENTS` in the FB declaration. |
| `object_delete` | `path` | Deletes a POU, interface, member, GVL, DUT or enum including children and saves. Requires the exact project-relative path; references remain. |
| `gvl_create` | `name`, `parentPath?`, `variables?`, `qualifiedOnly?` | Creates a global variable list. `qualifiedOnly` (default `true`) adds `{attribute 'qualified_only'}`, so variables must be accessed as `GvlName.Variable`; `false` allows plain names. |
| `variables_update` | `name`, `add?`, `update?`, `remove?` | Adds, changes or removes single variables of a GVL or POU (`Parent.Member` for a method, action or property) and saves, leaving comments, pragmas and formatting untouched. `add` entries: `name`, `type`, `initialValue?`, `comment?`, `block?` (`VAR`, `VAR_INPUT`, ..., default `VAR` / `VAR_GLOBAL`), `qualifiers?` (`CONSTANT`, `RETAIN`, `PERSISTENT`); each goes to the end of the first matching block, which is created when missing. `update` entries change `type`, `initialValue` or `comment` (`""` clears). Returns the new declaration. |
| `task_update` | `task`, `create?`, `delete?`, `kind?`, `priority?`, `interval?`, `intervalUnit?`, `event?`, `externalEvent?`, `watchdog?`, `pous?`, `addPous?`, `removePous?`, `allowDuplicates?`, `application?` | Creates, changes or deletes a task and saves. `pous` replaces the whole call list, `addPous` / `removePous` change single calls. CODESYS cannot disable a task: to stop it running code, remove its calls (`pous: []`). `delete` keeps the POUs. Returns the task as `task_config` lists it. |
| `build_properties` | `target`, `compilerDefines?`, `excludeFromBuild?`, `external?`, `linkAlways?`, `enableSystemCall?` | Reads or sets build properties and saves. `target` is `project` (compile-options defines, CODESYS 3.5.20 compiler or newer) or an object path (the application, a POU, GVL or folder), e.g. `compilerDefines: "DNP3_LogErrors"` on the application. Only properties the object supports apply; with none given the current values are returned. Compile and download afterwards. |
| `project_copy` | `fileName`, `overwrite?` | Saves the project and copies its `.project` file to a new name in the same folder (a backup or a copy for tests). The server keeps working on the configured project, not the copy. |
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
| `dnp3_points` | `object?`, `variable?`, `includePoints?` | Lists CODESYS DNP3 SL point arrays (`ARRAY[..] OF DNP3.<PointType>` with initializers) per POU/GVL/DUT: `variable`, `pointType`, bounds, `editable`, `warnings` and `points` (`index`, `number`, `description`, `fields`), plus `groups` (`DNP3.Group*`), `dataModels` and `outstations`. Arrays without initializer (filled in code) are listed with `editable: false`. See [DNP3 outstations and points](../../guides/iec104-dnp3/#dnp3-outstations-and-points). |
| `dnp3_point_update` | `variable`, `object?`, `add?`, `update?`, `remove?` | Adds (`[{fields: {name: ST expression}}]`, `Number` defaults to max+1), changes (`[{number\|index, fields?, removeFields?}]`) or removes (`[{number\|index}]`) points of one array, in that order remove, update, add. Rewrites the array bound and the `numPoints` of groups that point at it, keeps untouched points verbatim and saves. Run `compile` afterwards. |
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

## Online

Work on the PLC the project's device points to; see [Working with a PLC online](/CodesysMcpNet/guides/online/).
Each call connects through the gateway, acts and logs out. The PLC user name and password are
entered on the [settings page](/CodesysMcpNet/guides/settings-page/#plc-login), never in chat. Dialogs
CODESYS opens are declined and reported in the error.

| Tool | Inputs | Effect |
|---|---|---|
| `boot_application` | `outputDirectory?`, `application?` | Offline, no PLC: builds the application and writes `<application>.app` and `.crc` to a folder inside the project's folder (default `BootApplication`). Copy them to the PLC's `PlcLogic/<application>/` folder. |
| `plc_connection` | `gateway?`, `ipAddress?`, `port?`, `address?`, `deviceName?`, `scan?`, `device?`, `application?` | Returns the device's gateway, the PLC it connects to (`connectBy`: `ipAddress`, `address` or `deviceName`, with its value in the field of that name) and the configured gateways. `ipAddress` (+ `port`, default 11740), `address` or `deviceName` set the address and save the project; `scan` lists PLCs the gateway finds (a PLC behind NAT, e.g. in Docker, is not found: set `ipAddress`). |
| `plc_online` | `action`, `start?`, `bootApplication?`, `onlineChangeOnly?`, `resetKind?`, `deleteForeignApplications?`, `createInitialUser?`, `timeoutSeconds?`, `application?` | `status` / `login`: application state, operating-state flags and forced expressions. `download`: compile, full download (stops the application), start (default) and create the boot application (default). `online_change`: falls back to a full download unless `onlineChangeOnly`. `start`, `stop`. `reset`: `resetKind` `warm` (default), `cold` or `origin` (deletes the application). `boot_application`: store the running application as boot application. `createInitialUser`: create the PLC's first user (an administrator) from the settings-page credentials, only with the user's consent. |
| `plc_variables` | `action`, `expressions?`, `values?`, `restore?`, `application?` | `read`, `write`, `force` or `unforce` variables of the application running on the PLC. Expressions as in the watch list, with or without the application (`GVL.xRun`, `Application.GVL.xRun`); `values` maps expression to an IEC literal as text (`"TRUE"`, `"12.5"`, `"T#1S"`). `unforce` with no expressions releases all; `restore` puts back the pre-force value. Returns each value (or error) and the forced expressions. |
| `plc_log` | `logger?`, `maxEntries?`, `minSeverity?`, `contains?`, `mapExceptions?`, `timeoutSeconds?`, `application?` | Reads the PLC log online like the device's Log page (logger service). Entries `{id, timestamp, severity, component, infoId, text}`, newest last; `maxEntries` default 100; `minSeverity` is `info`, `warning`, `error` or `exception`. Entries with a code address get `codePosition`. Response: `logger`, `loggers`, `total`, `returned`, `entries`. |
| `code_position` | `area?` + `offset?`, or `text?`; `application?` | Maps a code address (an exception's area and offset; decimal, `0x..` or `16#..`, or a text such as `Area: 3, Offset: 0x58BC9`) to `pou`, `object`, `line`, `column`, `section`, `statement` and `positionText`. `codeSource` is `downloaded` (the PLC's code) or `generated` (only valid while the project is unchanged since the download). No PLC connection needed. |

Exception mapping and the log are described in [Working with a PLC online](/CodesysMcpNet/guides/online/#5-read-the-plc-log-and-map-exceptions-to-source).
