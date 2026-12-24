using System.ComponentModel;
using System.Text.Json;
using CodesysMcpServer.Web.Models;
using CodesysMcpServer.Web.Services;
using ModelContextProtocol;
using ModelContextProtocol.Server;

namespace CodesysMcpServer.Web.Mcp;

/// <summary>
/// The MCP tool surface. Every tool is a direct pass-through to <see cref="CodesysOperations"/> —
/// the same service the REST endpoints in <c>Program.cs</c> call — so there's exactly one place
/// that knows how to talk to CODESYS. This class only adapts <see cref="CodesysOperations"/>'
/// exceptions into <see cref="McpException"/>, which is how MCP tools report a recoverable
/// error message back to the calling model.
/// </summary>
[McpServerToolType]
public sealed class CodesysTools
{
    private const string ProjectDescription =
        "Optional: which configured project to act on, by name (file name without .project/.library) or full path. " +
        "Omit for the default project. The projects tool lists the configured ones; a configured .library " +
        "(kind library) is edited like a project.";

    private const string LibraryDescription =
        "Optional: read from a library the project references instead of the project itself - its title, " +
        "placeholder or namespace as the libraries tool lists them (e.g. \"Standard\"). Only libraries " +
        "available as source (.library) can be read.";

    private readonly CodesysOperations _ops;

    public CodesysTools(CodesysOperations ops)
    {
        _ops = ops;
    }

    [McpServerTool(Name = "projects")]
    [Description("Projects this server is configured for: name, path, whether it is the default one (used when a tool's project argument is omitted), kind (project for a .project file, library for a source .library opened and edited like a project), whether the file exists, the state of its CODESYS session, and passwordNeeded when the project is password protected and its password has to be entered on the settings page. Pass a name from this list as the project argument of the other tools.")]
    public IReadOnlyList<ProjectSummary> Projects() => _ops.ListProjects();

    [McpServerTool(Name = "libraries")]
    [Description("Libraries the project references (project-level and per application): name, namespace, placeholder, requested and effective resolution (title, version, company), and source - the file the library can be read from (a .library in a library repository or next to the project; kind source or compiled), or null when none was found. Pass a title from this list as the library argument of structure, pou_content, gvl_content, dut_content, enum_content and search_text to read the library's code. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> LibrariesAsync(
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.ListLibrariesAsync(project, name: null, ct));

    [McpServerTool(Name = "structure")]
    [Description("Full project structure: POUs, GVLs, DUTs and ENUMs - or, with library, those of a referenced library. kind is project or library; for a configured .library, libraryInfo carries its title, version, company and default namespace. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> StructureAsync(
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetStructureAsync(project, library, ct));

    [McpServerTool(Name = "pou_content")]
    [Description("Full ST source (declaration + implementation) of a POU, or of one of its methods, actions, properties or transitions - in the project or, with library, in a referenced library. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> PouContentAsync(
        [Description("POU name or path. Use \"Parent.Member\" for a method/action/property/transition (e.g. \"FB_Motor.Reset\"), and \"Parent.Property.Get\" for a property accessor.")] string name,
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetPouContentAsync(name, project, library, ct));

    [McpServerTool(Name = "gvl_content")]
    [Description("Variables of a global variable list, with types and initial values. Pass a filter for large lists: the result then holds only matching variables and omits the full declaration text. With library, reads a GVL of a referenced library. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> GvlContentAsync(
        [Description("GVL name.")] string name,
        [Description("Optional case-insensitive variable-name filter: a wildcard pattern (\"*Fault*\", \"x?Run\") or, without * or ?, a substring.")] string? filter = null,
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetGvlContentAsync(name, filter, project, library, ct));

    [McpServerTool(Name = "search_text")]
    [Description("Search the declarations and implementations of all POUs (incl. methods, actions, properties, transitions), GVLs, DUTs and ENUMs - of the project or, with library, of a referenced library. Returns one hit per matching line: POU, member, section, 1-based line number and the line text. Use a regex such as \"\\bxFault\\s*:=\" to find writes to a variable. Graphical (FBD/LD/CFC/SFC) bodies are not searchable and are listed in implementationNotTextual. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> SearchTextAsync(
        [Description("Text to find. Plain text unless regex is true.")] string pattern,
        [Description("Treat pattern as a Python regular expression.")] bool regex = false,
        [Description("Match case exactly (default: case-insensitive).")] bool caseSensitive = false,
        [Description("Skip matches inside comments and pragmas.")] bool ignoreComments = false,
        [Description("Maximum number of hits to return (1-5000, default 200). The result says when it was truncated.")] int? maxResults = null,
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.SearchTextAsync(pattern, regex, caseSensitive, ignoreComments, maxResults, project, library, ct));

    private const string SampledValuesNote = " On WAGO Telecontrol 1.6.9.0, do not create the IEC 61850 Sampled Values subscriber (CIEC61850SV_Subscriber), even if nextPaths lists it: saving can leave the project unable to reopen in headless CODESYS.";

    [McpServerTool(Name = "telecontrol_create")]
    [Description("Append one station, group or point to the Telecontrol configuration of a controller (offline): the WAGO Telecontrol Configurator (DNP3, IEC 60870-5, IEC 61850) or the CODESYS Telecontrol Configurator (IEC 60870-5-104 server for CODESYS runtimes). Use a path from telecontrol_node.nextPaths, e.g. CServerDNP3[0] or CIEC60870S_Server[0]/CIEC60870S_ASDULayer[0]/CIEC60870S_Grp_M_ME[0]/CIEC60870S_Obj_M_ME[1], and optional scalar properties by name. CODESYS only: variables maps a point's variable properties (telecontrol_node childVariables, e.g. IEC754) to existing PLC variables such as GVL.rValue. Existing paths are rejected. Saves and reopens the project. Does not generate or download PLC code; run the configurator's Generate code in the IDE afterwards." + SampledValuesNote)]
    public Task<JsonElement> TelecontrolCreateAsync(TelecontrolCreateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CreateTelecontrolNodeAsync(request, project, ct));

    [McpServerTool(Name = "telecontrol_node")]
    [Description("Inspect a controller's Telecontrol configuration: WAGO Telecontrol Configurator or CODESYS Telecontrol Configurator (IEC 60870-5-104 server); configurator says which. Omit path and nodeId for Configuration. Pass a child's path across sessions, or its ID within the current session. propertyValues and revision support telecontrol_update/delete; for CODESYS, variables lists each PLC variable mapping (variable, dataType, direction). nextPaths gives candidate paths for telecontrol_create; specify an allowed childType to preview its scalar property names and defaults (and, for CODESYS, childVariables)." + SampledValuesNote)]
    public Task<JsonElement> TelecontrolNodeAsync(string controllerPath, Guid? nodeId = null,
        [Description(ProjectDescription)] string? project = null, string? path = null, string? childType = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetTelecontrolNodeAsync(controllerPath, nodeId, path, childType, project, ct));

    [McpServerTool(Name = "telecontrol_update")]
    [Description("Edit scalar properties on an existing WAGO or CODESYS Telecontrol station, group or point by controllerPath, path and revision from telecontrol_node. CODESYS only: variables sets PLC variable mappings by property name (\"\" removes one). Saves and verifies after reopening.")]
    public Task<JsonElement> TelecontrolUpdateAsync(TelecontrolUpdateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.UpdateTelecontrolAsync(request, project, ct));

    [McpServerTool(Name = "telecontrol_generate")]
    [Description("CODESYS Telecontrol (IEC 60870-5-104 server for CODESYS runtimes) only, not WAGO: run the configurator's plausibility check and Generate code for the controller at controllerPath, then save. Regenerates the IEC60870 Server folder (fbIEC60870_Server1 with one TC.fb87s_InfOb instance and variable assignment per point), GVSysTC, prgTC_Main and the SysTelecontrol task (re-created from TaskInterval/TaskPriority); manual edits there are lost. Check errors such as duplicate object addresses stop generation. Plug-in message boxes are captured and reported as the error instead of blocking. Run compile afterwards.")]
    public Task<JsonElement> TelecontrolGenerateAsync(TelecontrolGenerateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.GenerateTelecontrolAsync(request, project, ct));

    [McpServerTool(Name = "telecontrol_delete", Destructive = true)]
    [Description("Remove an existing WAGO or CODESYS Telecontrol point, group or station by controllerPath, path and revision from telecontrol_node. Set includeChildren to delete a subtree. Unused CODESYS variable mappings are removed with it. Saves and verifies after reopening.")]
    public Task<JsonElement> TelecontrolDeleteAsync(TelecontrolDeleteRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.DeleteTelecontrolAsync(request, project, ct));

    [McpServerTool(Name = "protocol_devices")]
    [Description("List CODESYS Modbus devices, their bus adapters, DNP3 ETH device helpers (dnp3-eth-helper), WAGO Telecontrol configurators (wago-telecontrol) and CODESYS Telecontrol IEC 60870-5-104 configurators (codesys-telecontrol) with exact path, id and kind.")]
    public Task<JsonElement> ProtocolDevicesAsync([Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) => Run(() => _ops.ProtocolDevicesAsync(project, ct));

    [McpServerTool(Name = "protocol_device_create")]
    [Description("Add an offline protocol device by name, exact parentPath, installed device-description version and kind, then save. Kinds: the Modbus kinds of modbus_create; dnp3-eth-helper (CODESYS DNP3 SL, version e.g. 2.0.0.0) below an Ethernet adapter; codesys-telecontrol (CODESYS Telecontrol Configurator for an IEC 60870-5-104 server, version e.g. 1.0.2.0) directly below the controller, at most one per controller, created with an empty configuration for telecontrol_create. DNP3 outstations and points are not device objects: they are ST code using the DNP3 library.")]
    public Task<JsonElement> ProtocolDeviceCreateAsync(ProtocolDeviceCreateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CreateProtocolDeviceAsync(request, project, ct));

    [McpServerTool(Name = "protocol_device_delete", Destructive = true)]
    [Description("Delete a listed protocol device by exact path and deviceId (protocol_devices.id). includeChildren is required for subtrees or an entire WAGO or CODESYS Telecontrol configurator. Related code references are not rewritten.")]
    public Task<JsonElement> ProtocolDeviceDeleteAsync(ProtocolDeviceDeleteRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.DeleteProtocolDeviceAsync(request, project, ct));

    [McpServerTool(Name = "modbus_channels")]
    [Description("Inspect polling channels of a TCP or serial remote server under a Modbus client. Returns channel IDs, function codes, address ranges, cycle times and a revision for modbus_channel_write.")]
    public Task<JsonElement> ModbusChannelsAsync(string path, [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) => Run(() => _ops.ModbusChannelsAsync(path, project, ct));

    [McpServerTool(Name = "modbus_channel_write", Destructive = true)]
    [Description("Create, update or delete a remote server polling channel offline. Supply action, path and revision from modbus_channels, plus channelId for update/delete. channel contains fields to set on create/update. Changing function code or register count requires resetMappings=true and recreates that channel's I/O.")]
    public Task<JsonElement> ModbusChannelWriteAsync(ModbusChannelRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.WriteModbusChannelAsync(request, project, ct));

    [McpServerTool(Name = "modbus_mappings")]
    [Description("List mappable I/O elements on a Modbus local or remote server by device path. Returns deviceId and the connectorId, parameterId, elements and current variable for each entry. Pass nextOffset as offset for the next page.")]
    public Task<JsonElement> ModbusMappingsAsync(string path, int offset = 0, int limit = 500,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.ModbusMappingsAsync(path, offset, limit, project, ct));

    [McpServerTool(Name = "modbus_mapping_set", Destructive = true)]
    [Description("Assign, replace or remove one Modbus I/O variable mapping. Copy device and element identifiers from modbus_mappings. Pass expectedVariable as currently listed; an empty variable clears the binding without deleting the channel.")]
    public Task<JsonElement> ModbusMappingSetAsync(ModbusMappingRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.SetModbusMappingAsync(request, project, ct));

    [McpServerTool(Name = "task_config")]
    [Description("Task configuration of every application: per task its kind (Cyclic/Event/Status/Freewheeling/External), priority, interval (also normalized to ms), event variable or external event, watchdog, and the POUs it calls, in call order; duplicatePous lists POUs the task calls more than once (each call runs the POU again in the same cycle). Per task configuration also systemEvents (configured System Event handlers: event, function, active, parameterType) and availableSystemEvents (the events the target offers; set handlers with system_event_update). Only the POUs attached directly to the task are listed, not what they call in turn. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> TaskConfigAsync(
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetTaskConfigurationAsync(project, ct));

    [McpServerTool(Name = "recipes")]
    [Description("Recipe Manager contents. Without definition: every Recipe Manager (its application and settings: storage type/path/extension/separator/columns, load and write mode, recipe management in PLC, ...) with a summary of each recipe definition (variable count, recipe names). With definition: that definition's variables - variable expression, type, display name, comment, min/max - each with its value in every recipe (or only in recipe), one page at a time; use filter and offset for large definitions. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> RecipesAsync(
        [Description("Optional recipe definition name or path. Omit for the overview of all Recipe Managers.")] string? definition = null,
        [Description("Optional variable filter (case-insensitive) on the variable expression or display name: a wildcard pattern (\"*Speed*\") or, without * or ?, a substring.")] string? filter = null,
        [Description("Optional: return the values of this recipe only.")] string? recipe = null,
        [Description("Index of the first matching variable to return (default 0). Pass the nextOffset of the previous result to page on.")] int? offset = null,
        [Description("Maximum number of variables to return (1-5000, default 500). The result says when it was truncated.")] int? maxVariables = null,
        [Description("Optional application (name or path) whose Recipe Manager holds the definition. Needed only when several applications have one with the same definition name.")] string? application = null,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetRecipesAsync(definition, application, filter, recipe, offset, maxVariables, project, ct));

    [McpServerTool(Name = "recipe_update")]
    [Description("Change a recipe definition of a Recipe Manager, then save the project: add or update variables (display name, comment, min/max), remove variables, create recipes or set their values, remove recipes - in one call. With create, the definition is created first when missing (the application must already have a Recipe Manager). Every name is checked before anything changes. Values outside a variable's min/max and variables whose type does not resolve are reported as warnings, not rejected. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> RecipeUpdateAsync(
        RecipeUpdateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.UpdateRecipesAsync(request, project, ct));

    [McpServerTool(Name = "dut_content")]
    [Description("Fields of a structure/union DUT - in the project or, with library, in a referenced library. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> DutContentAsync(
        [Description("DUT name.")] string name,
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetDutContentAsync(name, project, library, ct));

    [McpServerTool(Name = "enum_content")]
    [Description("Values of an ENUM DUT - in the project or, with library, in a referenced library. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> EnumContentAsync(
        [Description("ENUM name.")] string name,
        [Description(ProjectDescription)] string? project = null,
        [Description(LibraryDescription)] string? library = null,
        CancellationToken ct = default) =>
        Run(() => _ops.GetEnumContentAsync(name, project, library, ct));

    [McpServerTool(Name = "pou_update")]
    [Description("Replace a POU's implementation (newCode), declaration (newDeclaration), or both. Omitted parts are preserved. To add, change or remove a few variables, use variables_update instead of resending the whole declaration.")]
    public Task<JsonElement> PouUpdateAsync(
        PouUpdateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.UpdatePouAsync(request, project, ct));

    [McpServerTool(Name = "system_event_update")]
    [Description("Add, change or remove the handler of a System Event (Task Configuration > System Events: PrepareStart, StopDone, Exception, ...), then save the project. Works like the IDE's Add Event Handler: the event must be one the target offers (task_config lists them as availableSystemEvents); a missing function is created with the interface the IDE generates (FUNCTION <name> : DWORD, VAR_IN_OUT EventPrm: <event parameter struct>) unless createFunction is false; the libraries the target needs for System Events are referenced when missing. An event that already has a handler is changed (new function and/or active), not duplicated. With remove, the handler is removed and the function kept. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> SystemEventUpdateAsync(
        SystemEventUpdateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.UpdateSystemEventAsync(request, project, ct));

    [McpServerTool(Name = "pou_create")]
    [Description("Create a POU (PRG, FB, FUN) or interface (ITF or INTERFACE). Interfaces have no implementation. To implement an existing interface, include IMPLEMENTS in the full FB declaration.")]
    public Task<JsonElement> PouCreateAsync(
        PouCreateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.CreatePouAsync(request, project, ct));

    [McpServerTool(Name = "object_delete", Destructive = true)]
    [Description("Delete a POU, interface, POU member, GVL, DUT or enum including its children, then save. Supply the exact project-relative path from structure, appending .Member for members. References are not removed.")]
    public Task<JsonElement> DeleteObjectAsync(
        ObjectDeleteRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.DeleteObjectAsync(request, project, ct));

    [McpServerTool(Name = "modbus_create")]
    [Description("Add an offline CODESYS device by name, exact parentPath, installed device-description version and kind. Add ethernet or serial-com below the controller; add tcp-client, tcp-local-server, serial-client or serial-local-server below the corresponding adapter. Use tcp-remote-server or serial-remote-server below a client. Client means master, server means slave. Saves with device defaults.")]
    public Task<JsonElement> ModbusCreateAsync(ModbusCreateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CreateModbusAsync(request, project, ct));

    [McpServerTool(Name = "gvl_create")]
    [Description("Create a new global variable list, optionally with initial variables. qualifiedOnly (default true) adds {attribute 'qualified_only'}, so the variables must be accessed as GvlName.Variable; set it false to use plain names. To change an existing GVL, use variables_update.")]
    public Task<JsonElement> GvlCreateAsync(
        GvlCreateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.CreateGvlAsync(request, project, ct));

    [McpServerTool(Name = "dut_create")]
    [Description("Create a new STRUCT data unit type with the given fields.")]
    public Task<JsonElement> DutCreateAsync(
        DutCreateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.CreateDutAsync(request, project, ct));

    [McpServerTool(Name = "enum_create")]
    [Description("Create a new ENUM data unit type with the given values.")]
    public Task<JsonElement> EnumCreateAsync(
        EnumCreateRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.CreateEnumAsync(request, project, ct));

    [McpServerTool(Name = "compile")]
    [Description("Generate code for every application in the project and return the compiler verdict. A library (kind library) has no application, so its objects are checked instead (Build > Check all pool objects). Each message has severity, text (with its code), object (the POU), and section (implementation or declaration) with a 1-based line and column within that section and the length of the flagged token.")]
    public Task<JsonElement> CompileAsync(
        CompileRequest request,
        [Description(ProjectDescription)] string? project = null,
        CancellationToken ct = default) =>
        Run(() => _ops.CompileAsync(request, project, ct));

    private const string OnlineNote =
        " Connects through the gateway and device address that plc_connection shows (set them there first), logs in with the PLC user name and password entered on the settings page (never ask the user for them in chat), and logs out again before returning. A login failure starts with its code: [device_user_missing] = the PLC has no user yet, so ask the user to enter the login for a NEW user on the settings page and, with their consent, call plc_online with action login and createInitialUser true; [device_login_required] = ask them to enter an EXISTING PLC login there; [device_login_invalid] = the stored login was rejected, ask them to correct it; [device_password_policy] = the PLC refused to create the new user because the password does not meet its password policy (no user was created), ask them to enter a stronger password there and try createInitialUser again. Dialogs CODESYS opens on the way are declined and reported, never accepted.";

    [McpServerTool(Name = "variables_update")]
    [Description("Add, change or remove single variables in the declaration of a GVL or POU (also a method, action or property as \"Parent.Member\"), leaving the rest of the declaration - comments, pragmas, formatting - untouched, then save. add puts each variable at the end of the first block of its kind (block: VAR, VAR_INPUT, VAR_OUTPUT, VAR_IN_OUT, VAR_TEMP, VAR_STAT, VAR_GLOBAL; default VAR for POUs, VAR_GLOBAL for GVLs) whose qualifiers (CONSTANT, RETAIN, PERSISTENT) match, and creates that block when there is none. update changes type, initialValue or comment of an existing variable. remove deletes variables with their line. Returns the new declaration. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> VariablesUpdateAsync(VariablesUpdateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.UpdateVariablesAsync(request, project, ct));

    [McpServerTool(Name = "task_update")]
    [Description("Create, change or delete a task in the Task Configuration, then save: kind (cyclic, freewheeling, event, external, status), priority, interval (e.g. t#20ms), event variable, watchdog, and the POUs it calls - pous replaces the whole call list, addPous / removePous change single calls. To stop a task from running its code without deleting it, remove its POU calls (pous: []). delete removes the task; the POUs stay. Returns the task as task_config lists it. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> TaskUpdateAsync(TaskUpdateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.UpdateTaskAsync(request, project, ct));

    [McpServerTool(Name = "build_properties")]
    [Description("Read or set build properties, then save. target \"project\": the project compiler defines (Project Settings > Compile options, CODESYS 3.5.20 compiler or newer). Otherwise the name or path of an object - the application, a POU, GVL or folder: its compiler defines (e.g. DNP3_LogErrors on the application, as library documentation recommends for bring-up), exclude from build (a folder excludes everything below it), external, link always, enable system call - only those the object supports. Pass only the properties to change; with none, the current values are returned. Compile and download afterwards for a change to reach the PLC. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> BuildPropertiesAsync(BuildPropertiesRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.BuildPropertiesAsync(request, project, ct));

    [McpServerTool(Name = "project_copy")]
    [Description("Save the project and copy its .project file to a new file name in the same folder (e.g. a backup before a risky change, or a copy for tests). The server keeps working on the configured project, not on the copy; add the copy on the settings page to work on it. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> ProjectCopyAsync(ProjectCopyRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CopyProjectAsync(request, project, ct));

    [McpServerTool(Name = "boot_application")]
    [Description("Build the application and write its boot application (<application>.app and .crc) to a folder inside the project's folder (default BootApplication), offline - no PLC connection needed. Copy the files to the PLC's boot project folder (PlcLogic/<application>/) to deploy without logging in. To create it directly on a connected PLC, use plc_online with action boot_application or download. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> BootApplicationAsync(BootApplicationRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CreateBootApplicationAsync(request, project, ct));

    [McpServerTool(Name = "plc_connection")]
    [Description("Communication settings of the project's PLC: the gateway and the PLC the online tools connect to, plus the gateways configured in CODESYS. connectBy tells what CODESYS connects by (ipAddress, address or deviceName) and the field of that name holds its value; fields not in use are null (with address, ipAddress shows the IP address in it), and details may still hold values of earlier settings. Set the PLC with ipAddress (and port, default 11740), address or deviceName, which saves the project; scan lists PLCs the gateway finds on its network (PLCs behind NAT such as a Docker container do not answer a scan: set ipAddress instead, e.g. 127.0.0.1 for a container publishing port 11740). Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> PlcConnectionAsync(PlcConnectionRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.PlcConnectionAsync(request, project, ct));

    [McpServerTool(Name = "plc_online", Destructive = true)]
    [Description("Online command on the PLC application. status: log in without changing anything and report applicationState (run, stop, ...), operatingState flags (program_loaded, exception, bootproject_valid, force_active, ...), forced expressions and plcUser (the PLC user logged in). download: compile, full download (stops the application), start (start, default true) and create the boot application on the PLC (bootApplication, default true). online_change: online change instead, falling back to a full download unless onlineChangeOnly. start / stop. reset: resetKind warm (default), cold or origin (origin deletes the application from the PLC); start true restarts it. boot_application: store the application running on the PLC as its boot application. A PLC without any user asks to create one: with the user's consent, pass createInitialUser to create it from the credentials on the settings page." + OnlineNote + " Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> PlcOnlineAsync(PlcOnlineRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.PlcOnlineAsync(request, project, ct));

    [McpServerTool(Name = "plc_variables", Destructive = true)]
    [Description("Read, write, force or unforce variables of the application running on the PLC, without downloading: the application on the PLC must be the project's current one (download first after changes). Expressions name variables as in the IDE's watch list, with or without the application name, e.g. GVL.xRun or Application.PLC_PRG.fbOutstation.xBusy. write sets values once; force keeps them until unforce (expressions, or none for all; restore puts back the value from before forcing). Values are IEC literals as text (TRUE, 12.5, T#1S, 'text'). Returns each expression's current value (or its error) and the forced expressions." + OnlineNote + " Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> PlcVariablesAsync(PlcVariablesRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.PlcVariablesAsync(request, project, ct));

    [McpServerTool(Name = "dnp3_points", ReadOnly = true)]
    [Description("List the DNP3 outstations and points of a CODESYS DNP3 SL project. Points are elements of arrays of DNP3 point types (DNP3.AnalogInput, BinaryInput, BinaryOutput, AnalogOutput, BinaryCounter, DoubleBitInput, OctetString, ...) declared in POUs, GVLs and DUTs. Per object: arrays (variable, pointType, bounds, size, initialized count, editable or why not, and each point's index, number, description and fields as ST expressions), groups (DNP3.Group*: which array, numPoints), data models and outstation instances; warnings for duplicate point numbers or numPoints that differ from the array size. Arrays without an initializer are filled in code and listed as not editable. Filter with object and variable; includePoints false for a summary. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> Dnp3PointsAsync(Dnp3PointsRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.Dnp3PointsAsync(request, project, ct));

    [McpServerTool(Name = "dnp3_point_update")]
    [Description("Add, change or remove DNP3 points in one point array (as dnp3_points lists it), then save. add: new points as {fields: {name: ST expression}} (Number defaults to the next free number). update: {number or index, fields to set, removeFields}. remove: {number or index}. The array bounds and the numPoints of DNP3 groups pointing at the array are kept in step, point numbers must stay unique, and untouched points keep their exact text. Field names and types come from library_types with the point type (e.g. DNP3.AnalogInput). Only arrays with an initializer can be edited; for arrays filled in code use pou_update. Run compile afterwards. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> UpdateDnp3PointsAsync(Dnp3PointUpdateRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.UpdateDnp3PointsAsync(request, project, ct));

    [McpServerTool(Name = "plc_log", ReadOnly = true)]
    [Description("Read the PLC log (the device's Log page in the IDE), or another PLC logger, over the online connection: entries with id, timestamp, severity (info/warning/error/exception), component, infoId and text, newest last. Filter with minSeverity and contains; maxEntries limits the count (default 100). Entries that report a code address (an exception's area and offset) get codePosition: the POU, line, column and statement, as code_position returns. The response lists the PLC's loggers." + OnlineNote + " Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> PlcLogAsync(PlcLogRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.PlcLogAsync(request, project, ct));

    [McpServerTool(Name = "code_position", ReadOnly = true)]
    [Description("Map a code address, as the PLC reports it for an exception (area and offset, or a log line containing them), to the POU, object path, line, column and statement text. Uses the compile information of the code on the PLC when CODESYS has it (codeSource \"downloaded\"), otherwise newly generated code (codeSource \"generated\"), which only matches while the project is unchanged since the download. No PLC connection needed. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> CodePositionAsync(CodePositionRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.CodePositionAsync(request, project, ct));

    [McpServerTool(Name = "library_types", ReadOnly = true)]
    [Description("Types of the libraries the project references, compiled libraries included (dut_content and friends only read source libraries). Without type: a page of {name, kind, library}, filtered by library (title such as DNP3) and filter (wildcard or substring); page with offset / nextOffset. With type (\"AnalogInput\" or \"DNP3.AnalogInput\"): its members (name, section such as VAR_INPUT, type, initial value, comment), base type, interfaces, methods and properties. Read from CODESYS's precompiled signatures; builds the application once if needed. Acts on the default project unless project names another configured one.")]
    public Task<JsonElement> LibraryTypesAsync(LibraryTypesRequest request,
        [Description(ProjectDescription)] string? project = null, CancellationToken ct = default) =>
        Run(() => _ops.LibraryTypesAsync(request, project, ct));

    /// <summary>
    /// Translates <see cref="CodesysOperations"/>' exceptions into <see cref="McpException"/> so
    /// their message reaches the model — any other exception type is reported back only as a
    /// generic error by the SDK, to avoid leaking internal details.
    /// </summary>
    private static async Task<JsonElement> Run(Func<Task<JsonElement>> operation)
    {
        try
        {
            return await operation();
        }
        catch (CodesysValidationException ex)
        {
            throw new McpException(ex.Message);
        }
        catch (ProjectPasswordException ex)
        {
            // Only the user can supply it: point them (via the model) at the settings page.
            throw new McpException(ex.Message + " Ask the user to enter it there; do not ask them for the password in chat.");
        }
        catch (DeviceLoginException ex)
        {
            // The message says whether a NEW PLC user must be created or an EXISTING login entered.
            throw new McpException($"[{ex.Code}] {ex.Message} Do not ask the user for the PLC password in chat.");
        }
        catch (ScriptExecutionException ex)
        {
            var message = $"CODESYS script '{ex.ScriptName}' failed: {ex.Message}";
            if (!string.IsNullOrWhiteSpace(ex.PythonTraceback))
                message += $"\n{ex.PythonTraceback}";

            throw new McpException(message);
        }
    }
}
