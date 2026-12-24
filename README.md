# CodesysMcpNet

An ASP.NET Core 10 host that manipulates a CODESYS V3 project by executing Python scripts
against the **official CODESYS Scripting Engine**, exposed both as a plain REST/JSON API
and as a native [MCP](https://modelcontextprotocol.io) server — the same operations, on
the same Kestrel instance, over two protocols.

```
REST request  ──► Program.cs endpoint     ──┐
MCP tool call ──► Mcp/CodesysTools.cs /mcp ──┴─► CodesysOperations ──► PythonRunner ──► CODESYS.exe --runscript=<script>.py
                                                                                                    │
                                    JSON envelope ◄── result file + stdout ◄───────────────────────┘
```
<img width="649" height="800" alt="CodesysMcpIntro" src="https://github.com/user-attachments/assets/27fa8508-1fae-4da1-a442-8401e9313e9e" />

`CodesysOperations` (see [Layout](#layout)) is the only place that knows how to turn a
request into a script run — validation, script selection, payload shaping. The REST
endpoints and the MCP tools are both thin adapters on top of it that differ only in how
they report success/failure for their protocol.

Every operation acts on **one** CODESYS executable and, by default, **one** project, picked
on the [settings page](#settings-page) served at `/` — no endpoint or tool takes an arbitrary
project path as input. Raise `MaxProjects` to configure several projects; callers then pick
one of those by name (see [Multiple projects](#multiple-projects)).

📖 **Documentation** (installation, settings page walkthrough with screenshots, MCP client
setup): <https://bartk1990.github.io/CodesysMcpNet/>

⬇️ **Download**: [latest release](https://github.com/BartK1990/CodesysMcpNet/releases/latest) —
`win-x64` (needs the ASP.NET Core 10 runtime) or `win-x64-portable` (self-contained, unzip and run).

## Layout

```
/McpServer
  Program.cs                 Minimal API endpoints + MCP server registration
  /wwwroot
    index.html               Settings page: CODESYS.exe path + project path, served at "/"
  /Models                    Request DTOs (+ DataAnnotations validation), shared by REST and MCP
    SettingsRequest.cs       Body of POST /settings
  /Mcp
    CodesysTools.cs          [McpServerToolType] — one MCP tool per operation, calls CodesysOperations
  /Services
    CodesysOperations.cs     Shared implementation: validation, script selection, payload shaping
    PythonRunner.cs          Process host, live log streaming, JSON envelope handling
    CodesysSession.cs        Persistent CODESYS instance fed through a queue directory
    CodesysOptions.cs        Configuration ("Codesys" section), incl. ExecutablePath + ProjectPath + MaxProjects
    ProjectCatalog.cs        Configured projects; resolves a call's optional "project" argument
    CodesysSessionPool.cs    One persistent session (+ gate) per project, stops removed ones
    AppSettingsWriter.cs     Reads/writes appsettings.production.json for the settings page
    SettingsSnapshot.cs      Response shape of GET/POST /settings
    FileBrowserService.cs    Drive/folder/file listing backing the settings page's path picker
    FileBrowserEntry.cs      Response shape of GET /files
    RequestValidator.cs      DataAnnotations validation, shared by REST and MCP
    CodesysValidationException.cs
    ScriptExecutionException.cs
  /Logging                   Dependency-free rolling file logger
  /Scripts
    mcp_io.py                Request/result plumbing shared by every script
    codesys_api.py           Facade over the Scripting Engine + Structured Text parser
    selftest.py              Parser self-test (no CODESYS required)
    session_host.py          Long-running host script of the persistent session
    ping.py                  Opens the project only (session warm-up)
    compile.py  structure.py
    pou_read.py   pou_update.py  pou_create.py
    gvl_read.py   gvl_create.py
    dut_read.py   dut_create.py
    enum_read.py  enum_create.py
    search_text.py  task_config.py
    recipes_read.py recipe_update.py
    system_event_update.py
```

## Settings page

`http://127.0.0.1:5088/` serves [wwwroot/index.html](McpServer/wwwroot/index.html): two
fields — CODESYS.exe path and project (`.project`) file path — pre-filled from the current
configuration, each showing whether the path actually exists on this machine. **Save**
`POST`s to `/settings`, which validates both paths and writes them to
`Codesys:ExecutablePath` / `Codesys:ProjectPath` in `appsettings.production.json`, created
or updated next to the running binary. That file is loaded as a reloading configuration
source (see [Program.cs](McpServer/Program.cs)), so a save takes effect within a couple of
seconds — no restart needed.

**Open the project(s) when the server starts** (`StartSessionOnStartup`, on by default) starts
CODESYS and opens every configured project right after the server starts. Clear it to start
CODESYS only on the first request (or with **Start** on the session card); it takes effect on
the next server start.

The **Tools** tab lists every MCP tool with a checkbox (all enabled by default) and a **?** icon
that shows its description. A disabled tool is hidden from MCP clients and calls to it are
rejected; the REST endpoints are not affected. Changes are saved immediately to `Codesys:Tools`
and need no restart, but a connected client has to reconnect to refresh its tool list.

`appsettings.production.json` is intentionally **not** built, published, or committed: it's
excluded from the project's `Content` items in
[McpServer.csproj](McpServer/McpServer.csproj) and listed in `.gitignore`. It only ever
exists as a machine-local file that [AppSettingsWriter](McpServer/Services/AppSettingsWriter.cs)
creates the first time someone saves settings.

Each field has a **Browse…** button that opens an in-page file picker instead of typing a
path by hand. A browser page has no way to learn the real absolute path of a file chosen
through `<input type="file">` — it only ever gets a fake one, by design — so the picker
isn't a native OS dialog; it's a small file explorer driven by
[FileBrowserService](McpServer/Services/FileBrowserService.cs) over `GET /files`, which
walks the server's own filesystem (drives → folders → files, filtered to `.exe` or
`.project`) since the server already has full local access to it anyway.

| Method | Route | Body / Query |
|---|---|---|
| GET  | `/settings` | – → `{ executablePath, projectPath, profile, executableExists, projectExists, maxProjects, maxProjectsLimit, additionalProjects: [{path, exists}], startSessionOnStartup }` |
| POST | `/settings` | `{ executablePath, projectPath, profile?, maxProjects?, additionalProjectPaths?, startSessionOnStartup? }` → same shape, `400` if a path doesn't exist or there are more projects than `maxProjects` |
| GET  | `/tools` | – → `[{ name, description, enabled }]`, every MCP tool |
| POST | `/tools` | `{ tools: { "<name>": true \| false } }` → same shape as `GET /tools`, `400` for an unknown tool; unnamed tools keep their state |
| GET  | `/files` | `path?` (omit for the drive list), `filter?` (e.g. `.exe`) → `{ path, parent, entries: [{name, fullPath, isDirectory}] }` |

## Endpoints

Every operation below acts on the default project configured on the
[settings page](#settings-page). Each one (and the `/session` routes) also takes an optional
`project` query parameter naming another configured project — see
[Multiple projects](#multiple-projects).

| Method | Route | Body / Query |
|---|---|---|
| GET  | `/structure`     | – |
| GET  | `/libraries`     | `name?` — library references, each with the file it can be read from (see [Referenced libraries](#referenced-libraries)) |
| POST | `/libraries/types` | `{ library?, type?, filter?, offset?, maxTypes?, application? }` — types of referenced libraries, **compiled ones included**: a list, or one type's members (see [Referenced libraries](#referenced-libraries)) |
| GET  | `/pou/content`   | `name` — a POU, or `Parent.Member` for a method/action/property/transition |
| GET  | `/gvl/content`   | `name`, `filter?` (`*Fault*` wildcard or substring; omits the full declaration) |
| GET  | `/dut/content`   | `name` |
| GET  | `/enum/content`  | `name` |
| GET  | `/search`        | `pattern`, `regex?`, `caseSensitive?`, `ignoreComments?`, `maxResults?` (default 200, max 5000) |
| GET  | `/tasks`         | – (kind, priority, interval, event trigger, watchdog and called POUs per task; `duplicatePous` flags POUs a task calls twice; `systemEvents` and `availableSystemEvents` per task configuration) |
| POST | `/tasks/system-events` | `{ event, function?, active?, remove?, createFunction? (default true), parentPath?, application? }` |
| GET  | `/recipes`       | `definition?`, `application?`, `filter?`, `recipe?`, `offset?`, `maxVariables?` (default 500, max 5000) — Recipe Managers, or one definition's variables and values (see [Recipe Manager](#recipe-manager)) |
| POST | `/pou/update`    | `{ pouName, newCode?, newDeclaration? }` (supply at least one replacement) |
| POST | `/object/delete` | `{ path }` — delete a code object and its children, then save |
| POST | `/recipes/update` | `{ definition, application?, create?, variables?: [{variable,name?,comment?,minValue?,maxValue?}], removeVariables?, recipes?: [{name,values?}], removeRecipes? }` |
| POST | `/pou/create`    | `{ name, type, language, returnType?, parentPath?, declaration?, implementation? }` |
| POST | `/gvl/create`    | `{ name, parentPath?, variables?: [{name,type,initialValue?,comment?}], qualifiedOnly? (default true: adds `{attribute 'qualified_only'}`) }` |
| POST | `/variables/update` | `{ name, add?: [{name,type,initialValue?,comment?,block?,qualifiers?}], update?: [{name,type?,initialValue?,comment?}], remove? }` — add, change or remove single variables of a GVL or POU declaration |
| POST | `/tasks/update` | `{ task, create?, delete?, kind?, priority?, interval?, intervalUnit?, event?, externalEvent?, watchdog?, pous?, addPous?, removePous?, allowDuplicates?, application? }` — create, change or delete a task and its POU calls |
| POST | `/build-properties` | `{ target, compilerDefines?, excludeFromBuild?, external?, linkAlways?, enableSystemCall? }` — `target` is `project` or an object path; with no property it reads the current values |
| POST | `/project/copy` | `{ fileName, overwrite? }` — copy the `.project` file next to the original |
| POST | `/boot-application` | `{ outputDirectory?, application? }` — write `<application>.app` and `.crc` offline (see [Online access](#online-access)) |
| POST | `/plc/connection` | `{ gateway?, ipAddress?, port?, address?, deviceName?, scan?, device?, application? }` — read or set the PLC's communication settings |
| POST | `/plc/online` | `{ action, start?, bootApplication?, onlineChangeOnly?, resetKind?, deleteForeignApplications?, createInitialUser?, timeoutSeconds?, application? }` — `action`: `status`, `login`, `download`, `online_change`, `start`, `stop`, `reset`, `boot_application` |
| POST | `/plc/variables` | `{ action, expressions?, values?, restore?, application? }` — `action`: `read`, `write`, `force`, `unforce` |
| POST | `/plc/log` | `{ logger?, maxEntries? (default 100), minSeverity?, contains?, mapExceptions? (default true), timeoutSeconds?, application? }` — read the PLC log online, newest last; entries with a code address get `codePosition` |
| POST | `/code-position` | `{ area, offset }` or `{ text, application? }` — map a code address (exception area/offset) to POU, source line and statement; no PLC connection needed |
| POST | `/dnp3/points` | `{ object?, variable?, includePoints? (default true) }` — list DNP3 point arrays, groups, data models and outstations ([DNP3 guide](docs/src/content/docs/guides/iec104-dnp3.md#dnp3-outstations-and-points)) |
| POST | `/dnp3/points/update` | `{ variable, object?, add?, update?, remove? }` — add, change or remove points of one DNP3 point array, then save |
| POST | `/modbus/create` | `{ name, parentPath, kind, version }` — [add a CODESYS Modbus device](docs/src/content/docs/guides/modbus.md). |
| GET | `/modbus/channels`, `/modbus/mappings` | `path` — inspect polling channels or I/O variable mappings. |
| POST | `/modbus/channel/write`, `/modbus/mapping/set` | [Edit/remove channels and assign or clear register bindings](docs/src/content/docs/guides/modbus.md). |
| GET | `/protocol/devices` | List Modbus devices, adapters, DNP3 ETH device helpers, and WAGO and CODESYS Telecontrol configurators with their GUIDs. |
| POST | `/protocol/device/create` | `{ name, parentPath, kind, version }` — Modbus kinds plus `dnp3-eth-helper` and `codesys-telecontrol` ([IEC 104 and DNP3](docs/src/content/docs/guides/iec104-dnp3.md)). |
| POST | `/protocol/device/delete` | `{ path, deviceId, includeChildren? }` |
| POST | `/telecontrol/update`, `/telecontrol/delete` | [Edit or remove a WAGO](docs/src/content/docs/guides/telecontrol.md) or [CODESYS IEC 104](docs/src/content/docs/guides/iec104-dnp3.md) point, group or station using the revision from `/telecontrol/node`. Update takes `properties` and/or (CODESYS) `variables`. |
| POST | `/telecontrol/generate` | `{ controllerPath }` — CODESYS IEC 104 only: run the configurator check and Generate code, then save ([details](docs/src/content/docs/guides/iec104-dnp3.md#generate-code)). Run `/compile` afterwards. |
| GET | `/telecontrol/node` | `controllerPath`, optional `path` or `nodeId`, `childType` — inspect nodes and preview child defaults. |
| POST | `/telecontrol/create` | `{ controllerPath, path, properties?, variables? }` — append a [WAGO](docs/src/content/docs/guides/telecontrol.md) or [CODESYS IEC 104](docs/src/content/docs/guides/iec104-dnp3.md) station, group or point; `variables` maps CODESYS point slots to PLC variables. On 1.6.9.0, do not create `CIEC61850SV_Subscriber`: headless reopen can time out. |
| POST | `/dut/create`    | `{ name, fields: [{name,type,initialValue?,comment?}], baseType?, parentPath? }` |
| POST | `/enum/create`   | `{ name, values: ["Idle := 3","Busy"], baseType?, parentPath? }` |
| POST | `/compile`       | `{ clean?, saveAfterCompile? }` |
| GET  | `/health`        | – |
| GET  | `/version`       | – (`{ "version": "1.0.0" }`) |
| GET  | `/projects`      | – (configured projects, default first, with their session state) |
| GET  | `/sessions`      | – (session status of every configured project) |
| POST | `/projects/password` | `{ project?, password }` (password of a password-protected project; memory only, empty forgets it) |
| POST | `/projects/device-credentials` | `{ project?, username, password }` (PLC login for the online tools; memory only, empty `username` forgets it) |
| GET  | `/session`       | – (persistent CODESYS status) |
| POST | `/session/start` | – (start CODESYS and open the project) |
| POST | `/session/stop`  | – (stop CODESYS, releasing the project file; `?force=true` kills it without waiting for the running script) |

Status codes: `200` success, `400` invalid request, no project configured, `project` names
no configured project, or the project file doesn't exist, `401` the project is password
protected and its password is missing (`code: password_required`) or wrong
(`password_invalid`) — enter it on the settings page — or, for the online endpoints, the PLC
login is needed (`device_user_missing`: the PLC has no user yet, create one;
`device_login_required`: enter an existing login; `device_login_invalid`: rejected;
`device_password_policy`: the PLC refused the new user's password as too weak), `502` the script failed (the
ProblemDetails body carries `script`, `exitCode`, `pythonTraceback` and `stderr`), `499`
client disconnected mid-run.

`type` accepts `PRG` / `FB` / `FUN` / `ITF` (`INTERFACE`). Interfaces have no implementation.
For an FB, include `IMPLEMENTS I_Name` in its full `declaration` or `newDeclaration`.
`language` accepts `ST`, `IL`, `LD`, `FBD`, `SFC`, `CFC` for implemented POUs.
To delete a POU, interface, member, GVL, DUT or enum, use its exact project-relative path
from `structure` (append `.Member` for a member). References are not updated.

## MCP tools

The following operations are exposed as MCP tools at `POST /mcp` (Streamable HTTP
transport), registered in [Program.cs](McpServer/Program.cs) via
`AddMcpServer().WithHttpTransport().WithTools<CodesysTools>()` and implemented in
[Mcp/CodesysTools.cs](McpServer/Mcp/CodesysTools.cs). Tool names and inputs mirror the
REST routes:

| Tool | Equivalent REST route |
|---|---|
| `structure` | `GET /structure` |
| `libraries` | `GET /libraries` |
| `library_types` | `POST /libraries/types` |
| `pou_content` | `GET /pou/content` |
| `gvl_content` | `GET /gvl/content` |
| `dut_content` | `GET /dut/content` |
| `enum_content` | `GET /enum/content` |
| `search_text` | `GET /search` |
| `task_config` | `GET /tasks` |
| `system_event_update` | `POST /tasks/system-events` |
| `recipes` | `GET /recipes` |
| `recipe_update` | `POST /recipes/update` |
| `pou_update` | `POST /pou/update` |
| `pou_create` | `POST /pou/create` |
| `object_delete` | `POST /object/delete` |
| `gvl_create` | `POST /gvl/create` |
| `variables_update` | `POST /variables/update` |
| `task_update` | `POST /tasks/update` |
| `build_properties` | `POST /build-properties` |
| `project_copy` | `POST /project/copy` |
| `boot_application` | `POST /boot-application` |
| `plc_connection` | `POST /plc/connection` |
| `plc_online` | `POST /plc/online` |
| `plc_variables` | `POST /plc/variables` |
| `plc_log` | `POST /plc/log` |
| `code_position` | `POST /code-position` |
| `dnp3_points` | `POST /dnp3/points` |
| `dnp3_point_update` | `POST /dnp3/points/update` |
| `modbus_create` | `POST /modbus/create` |
| `modbus_channels`, `modbus_channel_write` | `GET /modbus/channels`, `POST /modbus/channel/write` |
| `modbus_mappings`, `modbus_mapping_set` | `GET /modbus/mappings`, `POST /modbus/mapping/set` |
| `protocol_devices`, `protocol_device_create`, `protocol_device_delete` | `GET /protocol/devices`, `POST /protocol/device/create`, `POST /protocol/device/delete` |
| `telecontrol_update`, `telecontrol_delete` | `POST /telecontrol/update`, `POST /telecontrol/delete` |
| `telecontrol_node` | `GET /telecontrol/node` |
| `telecontrol_create` | `POST /telecontrol/create` |
| `telecontrol_generate` | `POST /telecontrol/generate` |
| `dut_create` | `POST /dut/create` |
| `enum_create` | `POST /enum/create` |
| `compile` | `POST /compile` |
| `projects` | `GET /projects` |

Every tool except `projects` takes an optional `project` argument (see
[Multiple projects](#multiple-projects)).

### Recipe Manager

`recipes` (`GET /recipes`) without a `definition` lists every Recipe Manager: its application,
its settings (storage type, file path, extension, separator and columns, load and write mode,
recipe management in the PLC, ...) and each recipe definition with its variable count and
recipe names. With a `definition` (name or path) it returns that definition's variables —
variable expression, type, display name, comment, min/max — each with its value in every
recipe, or only in `recipe`. Definitions can hold tens of thousands of variables, so the
result is paged: `maxVariables` per call (default 500), `offset` to continue from the
previous result's `nextOffset`, and `filter` (wildcard or substring on the expression or
display name) to narrow it down.

`recipe_update` (`POST /recipes/update`) changes one definition in a single call and saves the
project, in this order: remove recipes, remove variables, add or update variables (fields
left out stay unchanged), create recipes or set their values. With `create: true` a missing
definition is created first. Names are matched case-insensitively and all of them are checked
before anything changes, so a bad request leaves the definition as it was. Values are text,
as the recipe editor shows them. CODESYS does not check them against min/max, so a value
outside them is accepted and reported in `warnings`; so is a variable whose type does not
resolve (not a full path to a global variable, or not compiled yet).

The Recipe Manager itself has to exist: the scripting engine can add recipe definitions to
it, but cannot add the manager to an application. Its settings are read-only here.

### System Events

`task_config` also returns, per task configuration, `systemEvents` (the configured handlers
under *Task Configuration → System Events*: event, function, active, parameter type) and
`availableSystemEvents` (the events the target's device description offers, such as
`PrepareStart`, `StopDone`, `Exception`).

`system_event_update` (`POST /tasks/system-events`) adds, changes or removes the handler of one
event and saves the project, the way the IDE's *Add Event Handler* does:

* the event must be one the target offers;
* a missing function is created (unless `createFunction: false`) with the interface the IDE
  generates, `FUNCTION <name> : DWORD` with `VAR_IN_OUT EventPrm: <event parameter struct>;`, in
  the application or in `parentPath`; an existing function must be a FUNCTION, and one that does
  not declare the event parameter is reported in `warnings`;
* the libraries the target needs for System Events (CmpApp, CmpIecTask, CmpEventMgr, ...) are
  referenced when missing (`librariesAdded`);
* an event that already has a handler is changed, not added twice: a new `function` and/or
  `active`. `remove: true` removes the handler and keeps the function.

The Scripting Engine has no API for System Events, so this goes through the task
configuration's internal object model (the same calls the IDE's editor makes). It was verified
against CODESYS 3.5 SP21 Patch 3; on a version without that model the call fails and
`task_config` reports `systemEventsError` instead of the lists.

### Online access

The online tools work on the PLC the project's device points to. Each call connects through the
gateway, acts and logs out again; credential prompts are disabled and every dialog CODESYS
opens is declined (Cancel/No/Close) and reported in the error.

1. `plc_connection` shows the communication settings (the gateway, and in `connectBy` whether
   CODESYS uses the `ipAddress`, `address` or `deviceName`; the unused ones are null) and sets
   them: `ipAddress` (and `port`, default 11740), `address` or `deviceName`; `scan` lists PLCs
   the gateway finds. A soft PLC in a Docker container is behind NAT and is **not found by a
   scan**: set `ipAddress` to e.g. `127.0.0.1` with the published port `11740`.
2. Enter the PLC's user name and password in the **PLC login** form of the project's row in the
   session card on the settings page (**Set** / **Forget**). Like project passwords they are
   kept in memory only; never type them in chat. The form says which login the PLC wants, as
   learned by the last online call: *create a new PLC user* (the PLC has no user yet — with the
   user's consent `plc_online` with `createInitialUser` creates an administrator from that
   login), *enter your PLC login* (an existing user), *login rejected*, or *logged in as
   &lt;user&gt;*. Failing calls return the same codes (`device_user_missing`,
   `device_login_required`, `device_login_invalid`, `device_password_policy`).
3. `plc_online` runs one command: `status` (application state, operating-state flags, forced
   expressions), `download` (compile, full download, start, create the boot application on the
   PLC), `online_change` (falls back to a full download unless `onlineChangeOnly`), `start`,
   `stop`, `reset` (`resetKind` warm, cold or origin) and `boot_application`.
4. `plc_variables` reads, writes, forces and unforces variables of the application running on
   the PLC (it must be the project's current one: download first). Expressions are fully
   qualified (`Application.GVL.xRun`), values IEC literals as text (`TRUE`, `12.5`, `T#1S`).

`boot_application` is the offline variant: it writes `<application>.app` and `.crc` into a
folder inside the project's folder (default `BootApplication`) without any PLC; copy them to the
PLC's `PlcLogic/<application>/` folder.

5. `plc_log` reads the PLC log like the device's Log page in the IDE (through the logger
   service, so it works wherever the PLC stores its log): entries `{id, timestamp, severity,
   component, infoId, text}`, newest last, filtered by `minSeverity`, `contains` and
   `maxEntries`. Entries that report a code address (an exception's area and offset) carry a
   `codePosition`. It needs the PLC login like the other online tools.
6. `code_position` maps such an address (`area` + `offset`, decimal, `0x..` or `16#..`, or a
   `text` containing `Area: 3, Offset: 0x58BC9`) to the POU, line, column and statement,
   without a PLC connection. `codeSource` is `downloaded` (the compile information CODESYS
   keeps after a download) or `generated` (valid only while the project is unchanged since the
   download). Addresses in compiler-generated code (POU names starting with `__`) get a note.

CODESYS cannot disable a task: remove its POU calls instead (`task_update` with
`pous: []`). See the [online guide](docs/src/content/docs/guides/online.mdx).

### Library files as projects

A source library (`.library`) can be configured wherever a `.project` can — as the default
project or as an additional one — so a library is read **and edited** with the same tools as a
project: `pou_create`, `pou_update`, `gvl_create`, `dut_create`, `enum_create`, `search_text`,
... and `compile`. The settings page's picker lists both file types. Compiled libraries
(`.compiled-library`, `.compiled-library-v3`) carry no source and are rejected; read their
types with `library_types` instead (see [Referenced libraries](#referenced-libraries)).

* `projects` (`GET /projects`) reports `kind`: `project` or `library`.
* `structure` reports `kind` too and, for a library, `libraryInfo`: title, version, company,
  default namespace, author, description, category and placeholder from its Project Information.
* `compile` on a library checks its objects (*Build → Check all pool objects*), since a
  library has no application to generate code for.
* `task_config` and `recipes` return empty lists: libraries have no tasks or Recipe Managers.
* The `project` argument accepts the file name with or without `.library`.

### Referenced libraries

The code of a library lives in the library, not in the project, so the project tools never
see it. `libraries` (`GET /libraries`) lists the project's library references — the
project-level library manager and every application's — with their placeholder, namespace,
requested and effective resolution (`title`, `version`, `company`), and `source`: the file
the library can be read from, or null.

The source file is looked for, in this order:

1. in the library repositories (`<root>/<company>/<title>/<version>/`, the newest version for
   a `*` reference);
2. next to the project, named after the library (`Title.library`, `Title_1.2.3.library`;
   spaces, underscores and dashes are ignored, the version-matching file wins).

A source `.library` beats a compiled one in the same place.

The read tools — `structure`, `pou_content`, `gvl_content`, `dut_content`, `enum_content` and
`search_text` (and their REST routes) — take an optional `library` argument: a title,
placeholder or namespace from that list. The operation then runs on the library's source
file instead of the project. The file is always the one the configured project's own
reference resolves to; a caller can never point the server at another file. Compiled
libraries carry no readable source and are rejected with a clear message. Library access is
read-only: the create/update tools and `compile` act on projects only.

`library_types` (`POST /libraries/types`) reads CODESYS's precompiled type signatures, so it
works for compiled libraries too, where the tools above only read source libraries. With
`library` (title, title and version, or the full reference text) and optionally `filter`
(wildcard or substring), `offset` and `maxTypes` it lists types
(`{total, offset, types: [{name, kind, library}], nextOffset?}`); with `type`
(`DNP3.BinaryInput`) it returns that type's members: section (`VAR_INPUT`, `PROPERTY`, ...),
type, initial value, comment, and inherited members marked `inheritedFrom`.

CODESYS only exposes a project's object tree when it is the primary project, so the
library is opened in the project's CODESYS session in place of the project (with
`MaxProjects` = 1) or in a session of its own (with more). With a single session, alternating
between project and library reads therefore reloads the project each time.

A failed validation or script run raises `McpException`, so its message reaches the
calling model as a tool error — the same detail the REST layer puts in a ProblemDetails
body, just without the HTTP status code or `exitCode`/`stderr` extensions (those are
REST-specific; on the MCP side the message text carries the traceback instead).

### Creating Modbus masters and slaves

Use `modbus_create` for TCP or serial devices. To poll a meter, add a client
(master) below the bus adapter, then add a remote server (slave) below that
client. To make the PLC itself answer requests, add a local server directly
below the adapter. Each call saves one offline device with CODESYS defaults.
See the [Modbus guide](docs/src/content/docs/guides/modbus.md) for request examples.

## Configuration (`appsettings.json`)

```jsonc
"Codesys": {
  "UseCodesys": true,                     // false -> run scripts under a plain interpreter
  "ExecutablePath": "C:\\Program Files\\CODESYS 3.5.20.0\\CODESYS\\Common\\CODESYS.exe",
  "ProjectPath": null,                    // the default .project every endpoint/tool acts on
  "MaxProjects": 1,                       // >1 allows AdditionalProjectPaths (one CODESYS each)
  "AdditionalProjectPaths": [],           // further projects, selected per call via "project"
  "Profile": "CODESYS V3.5 SP20 Patch 0", // must match an installed profile
  "NoUserInterface": true,
  "PythonExecutablePath": "python",       // only used when UseCodesys is false
  "ScriptsDirectory": "Scripts",
  "WorkDirectory": "C:\\ProgramData\\CodesysMcpNet\\work",
  "TimeoutSeconds": 1200,                 // per script
  "SessionStartTimeoutSeconds": 300,      // persistent session: how long CODESYS may take to start
  "KeepTempFiles": false,
  "KeepSessionAlive": true,               // one long-lived CODESYS instead of one per call
  "StartSessionOnStartup": true,          // open the project as soon as the server starts
  "SessionIdleMinutes": 0,                // >0 stops CODESYS after that much idle time
  "Tools": {}                             // MCP tools by name, e.g. { "plc_online": false }; unlisted = enabled
}
```

`ExecutablePath`, `ProjectPath`, `Profile`, `MaxProjects`, `AdditionalProjectPaths` and
`StartSessionOnStartup` are the fields the [settings page](#settings-page) edits, and it writes them to `appsettings.production.json`, not this file — treat the
values above as first-run defaults / a template for that generated file, not something you
need to hand-edit day to day. The page's Tools tab writes `Tools` to the same file.

**Set `ExecutablePath` and `Profile` to match your installation** — the exact profile
name is what `CODESYS.exe --profile=` expects (see the CODESYS installation directory).

`WorkDirectory` should contain **no spaces**: CODESYS splits its `--scriptargs` value on
whitespace. The server logs a warning if it does.

Scripts for one project run serialized behind a semaphore, because a CODESYS instance can
only run one script at a time. One-shot runs (`KeepSessionAlive: false`) are serialized
globally. Callers can send several calls at once: the later ones wait for their turn.

### Persistent session

Starting CODESYS and opening a project takes 30–60 s, so by default (`KeepSessionAlive`)
the server does it once: `CODESYS.exe --noUI --runscript=session_host.py` stays running
with the project open, and each request is a JSON file moved into
`<WorkDirectory>\sessions\<key>\`, which the host claims, runs and answers through the usual
result file. Warm calls take a second or two instead of the full start-up.

* The first request (or server start-up, with `StartSessionOnStartup`) pays the start-up.
* No request is handed over until CODESYS has started and the host reports ready. If that takes
  longer than `SessionStartTimeoutSeconds`, CODESYS is terminated and the call fails.
* If CODESYS exits while starting, it is started once more: several CODESYS processes share option
  files, and one that finds such a file in use quits. The error after a second exit includes what
  CODESYS reported.
* A session that is running but does not pick up a request within a minute (or exits before
  picking it up) is replaced, and the request is sent to the new one. It never ran before that,
  so nothing is executed twice.
* The host reloads the project if the `.project` file changes on disk, switches when a
  different project is configured, and restarts when the executable/profile changes.
* A request that fails with unsaved changes has those changes discarded (project closed
  without saving), as a failed one-shot run would.
* While the session runs **CODESYS holds the project open**, so opening it in the CODESYS
  IDE at the same time is not supported. `POST /session/stop` (or `SessionIdleMinutes`)
  releases it; the next call starts it again.
* Stop waits for the running script. When that one is stuck, `POST /session/stop?force=true`
  (**Force stop** on the settings page) kills CODESYS at once: unsaved changes are lost, and the
  running call and all waiting ones fail.
* A timed-out request kills the session; the host also exits by itself if the server
  process disappears.
* Edits to `codesys_api.py` / `mcp_io.py` take effect after `POST /session/stop`
  (individual operation scripts are re-read on every call).

### Multiple projects

`MaxProjects` (default `1`, up to `10`) controls how many projects can be configured. With 1
nothing changes: there is one project and one shared session. Raise it and add
`AdditionalProjectPaths` (or use **Max projects** / **Additional projects** on the settings
page), and:

* every tool and endpoint takes an optional `project` — a configured project's file name
  without `.project` (case-insensitive) or its full path; omitted means `ProjectPath`. Only
  configured projects can be selected. The `projects` tool / `GET /projects` lists them.
* with `KeepSessionAlive`, each project gets **its own CODESYS instance** with the project kept
  open: no reload when alternating between projects, and calls for different projects run in
  parallel (calls for the same project are still serialized). Each instance costs memory.
* `StartSessionOnStartup` warms up every configured project; removing one (or lowering
  `MaxProjects`) stops its session and releases the file.

The [settings page](#settings-page) shows the session state (Stopped / Starting / Ready /
Busy / Stopping, with the running script, number of waiting calls, uptime and last error) with **Start** / **Stop** / **Force stop**
buttons — one row per configured project, each started and stopped independently; it polls
`GET /sessions`.

Set `KeepSessionAlive` to `false` to go back to one CODESYS process per call.

## Logging

Console **and** rolling files under `Logs/` (next to the binary), configured via the
`FileLogging` section: daily rolling, 20 MB size cap, 30 files retained. Every line the
Python script prints is logged the moment it arrives, so CODESYS progress is visible live.

## Running

```bash
dotnet run --project McpServer/McpServer.csproj
```

Listens on `http://127.0.0.1:5088` (see the `Kestrel` section in `appsettings.json`).
Open `http://127.0.0.1:5088/` first and save a CODESYS.exe path and a project path — every
call below fails with `400` until that's done.

```bash
curl http://127.0.0.1:5088/structure
```

## Versioning and releases

The release version is defined once, as `<Version>` in
[CodesysMcpServer.Web.csproj](CodesysMcpServer.Web/CodesysMcpServer.Web.csproj). It is shown
next to the title on the settings page, returned by `GET /version` and `GET /health`, and
printed in the startup log.

To release: bump `<Version>`, push, then run **Actions → Release → Run workflow**
([.github/workflows/release.yml](.github/workflows/release.yml)). It builds the `win-x64`
(framework-dependent) and `win-x64-portable` (self-contained single file) zips and publishes
them as GitHub release `v<Version>`. It refuses to run if that tag already exists.

Changes that can affect existing scripts and clients are listed in [CHANGELOG.md](CHANGELOG.md).

## Documentation site

The [Starlight](https://starlight.astro.build/) site in [docs/](docs/) is deployed to GitHub
Pages by [.github/workflows/docs.yml](.github/workflows/docs.yml) on every push to `master`
that touches `docs/`. Run it locally with `cd docs && npm ci && npm run dev`; regenerate the
web UI screenshots with `npm run screenshots` while the server is running.

## Connecting from Claude Code, OpenCode, or any other MCP client

With the server running, point an MCP client at `http://127.0.0.1:5088/mcp` using the
HTTP (Streamable HTTP) transport — no bridge or adapter needed, it's a real MCP endpoint.

**Claude Code**:

```bash
claude mcp add --transport http codesys http://127.0.0.1:5088/mcp
```

or, for a project-scoped, team-shared entry, add it to `.mcp.json` at the repo root:

```json
{
  "mcpServers": {
    "codesys": {
      "type": "http",
      "url": "http://127.0.0.1:5088/mcp"
    }
  }
}
```

**OpenCode** — merge this into `~/.config/opencode/opencode.json` (on Windows
`%USERPROFILE%\.config\opencode\opencode.json`; global, every project) or into `opencode.json` /
`opencode.jsonc` at a project root. The entry goes under `mcp` → `servers`; keep any other keys
and servers already in the file. Use `"type": "remote"` even though the server is local
(`"local"` in OpenCode means a stdio process):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "codesys": {
        "type": "remote",
        "url": "http://127.0.0.1:5088/mcp"
      }
    }
  }
}
```

or `opencode mcp add codesys --global --url http://127.0.0.1:5088/mcp`. Check with
`opencode mcp list`; `"disabled": true` switches the entry off. The older format (entries
directly under `mcp`, `"enabled": false`) still works. Details:
[MCP clients guide](https://bartk1990.github.io/CodesysMcpNet/guides/mcp-clients/#opencode).

Both clients will then list `structure`, `pou_content`, `pou_update`, `compile`, … as
ordinary tools (see [MCP tools](#mcp-tools)). The server must already be running — start
it as described under [Running](#running) before adding it to either client.

## The scripting facade

The API surface used by the scripts (`Application()`, `OpenProject()`, `project.Pous`,
`pou.SetText()`, `gvl.Variables`, `dut.Elements`, `enum.Values`, `compiler.Compile()`,
`project.Save()`, …) does not exist in the engine itself. The engine injects the globals
`system` and `projects`, and works with `projects.open()`, `object.get_children()`,
`object.textual_declaration.replace()`, `create_pou()`, `create_dut()`, `create_gvl()`.

`codesys_api.py` is the adapter: the documented surface on the outside, the official API
on the inside. It also contains a Structured Text parser (comment/pragma/string aware)
that turns declarations into the variable, field and enumerator lists the endpoints return.

Version-tolerant by design: enum members (`PouType`, `ImplementationLanguages`, `DutType`),
build entry points (`generate_code` / `build` / `check`) and object flags are all probed
against several candidate names, so the scripts survive engine differences between
CODESYS releases.

### Known version-dependent spot

Reading the **compiler message list** is the one thing that differs materially between
engine versions, and some do not expose a message store to scripts at all.
`_collect_messages()` probes the known accessors and the `/compile` response reports
`messagesAvailable` so you can tell whether `messages` is authoritative. The `success`
flag is always meaningful: it also reflects whether the build call itself threw.

Each message carries `severity`, `text` (with its code, e.g. `C0046: ...`), `object` (the POU
it points at), and where in it: `section` (`implementation` or `declaration`), 1-based `line`
and `column` within that section, and `length` of the flagged token. They are parsed from the
message's position text; when the engine gives none, they are null. `position` is CODESYS's
raw, engine-internal position value, not a line number.

## Verifying without CODESYS

The ST parser and declaration generators run standalone:

```bash
C:\Development\Python\Python314\python.exe McpServer/Scripts/selftest.py
```

To exercise the whole HTTP → script → JSON pipeline without CODESYS, set
`Codesys:UseCodesys=false`, point `Codesys:PythonExecutablePath` at a Python interpreter,
and put a module on `PYTHONPATH` that injects `system` / `projects` / `PouType` /
`ImplementationLanguages` / `DutType` into `builtins`.
