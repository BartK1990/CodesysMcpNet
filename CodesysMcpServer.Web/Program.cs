using System.Reflection;
using System.Text.Json;
using CodesysMcpServer.Web.Logging;
using CodesysMcpServer.Web.Mcp;
using CodesysMcpServer.Web.Models;
using CodesysMcpServer.Web.Services;
using ModelContextProtocol.Protocol;

// Launched by a stdio-only MCP client: forward to the running HTTP server instead of hosting.
if (StdioProxy.TryGetEndpoint(args, out var proxyEndpoint))
    return await StdioProxy.RunAsync(proxyEndpoint);

var builder = WebApplication.CreateBuilder(args);

builder.Host.UseWindowsService();

// Machine-local overrides (CODESYS.exe path, selected project, ...) written by the settings
// page at runtime. Not part of source control or the publish output — see McpServer.csproj
// and .gitignore. Read from next to the binary regardless of the process's working directory,
// and reloaded on change so a save takes effect without restarting the server.
var productionSettingsPath = Path.Combine(AppContext.BaseDirectory, "appsettings.production.json");
builder.Configuration.AddJsonFile(productionSettingsPath, optional: true, reloadOnChange: true);

// ---------------------------------------------------------------------------
// Logging: console + rolling files under ./Logs
// ---------------------------------------------------------------------------
builder.Logging.ClearProviders();
builder.Logging.AddConfiguration(builder.Configuration.GetSection("Logging"));
builder.Logging.AddSimpleConsole(options =>
{
    options.SingleLine = true;
    options.TimestampFormat = "HH:mm:ss.fff ";
});
builder.Logging.AddDebug();
builder.Logging.AddFile(builder.Configuration.GetSection("FileLogging"));

// Release version, set by <Version> in CodesysMcpServer.Web.csproj.
var appVersion = typeof(Program).Assembly
    .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion
    ?? typeof(Program).Assembly.GetName().Version?.ToString(3)
    ?? "0.0.0";

// ---------------------------------------------------------------------------
// Services
// ---------------------------------------------------------------------------
builder.Services.Configure<CodesysOptions>(builder.Configuration.GetSection(CodesysOptions.SectionName));
builder.Services.AddSingleton<ProjectCatalog>();
builder.Services.AddSingleton<ProjectPasswords>();
builder.Services.AddSingleton<DeviceCredentials>();
builder.Services.AddSingleton<CodesysSessionPool>();
builder.Services.AddSingleton<PythonRunner>();
builder.Services.AddSingleton<CodesysOperations>();
builder.Services.AddSingleton<AppSettingsWriter>();
builder.Services.AddSingleton<FileBrowserService>();
builder.Services.AddSingleton<CodesysProfileService>();
builder.Services.AddProblemDetails();

builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen(options =>
{
    options.SwaggerDoc("v1", new Microsoft.OpenApi.Models.OpenApiInfo
    {
        Title = "CODESYS MCP Server",
        Version = appVersion,
        Description = "Local HTTP API that drives a CODESYS project via the official Scripting Engine.",
    });
});

builder.Services.ConfigureHttpJsonOptions(options =>
{
    options.SerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.CamelCase;
    options.SerializerOptions.PropertyNameCaseInsensitive = true;
    options.SerializerOptions.WriteIndented = true;
});

builder.Services.AddSingleton<ToolCatalog>();
ToolCatalog? toolCatalog = null; // resolved once the app is built, used by the filters below

// Same CodesysOperations the REST endpoints below use, exposed as MCP tools over
// Streamable HTTP at /mcp. See Mcp/CodesysTools.cs.
builder.Services
    .AddMcpServer()
    .WithHttpTransport()
    .WithTools<CodesysTools>()
    // Tools switched off on the settings page are neither listed nor callable. Checked per
    // request, so a change applies without restarting the server.
    .WithRequestFilters(filters => filters
        .AddListToolsFilter(next => async (context, ct) =>
        {
            var result = await next(context, ct);
            result.Tools = result.Tools.Where(t => toolCatalog!.IsEnabled(t.Name)).ToList();
            return result;
        })
        .AddCallToolFilter(next => (context, ct) =>
            toolCatalog!.IsEnabled(context.Params.Name)
                ? next(context, ct)
                : ValueTask.FromResult(new CallToolResult
                {
                    IsError = true,
                    Content =
                    [
                        new TextContentBlock
                        {
                            Text = $"The tool '{context.Params.Name}' is disabled. The user can enable it on the Tools tab of the server's settings page.",
                        },
                    ],
                })));

var app = builder.Build();
toolCatalog = app.Services.GetRequiredService<ToolCatalog>();

app.UseExceptionHandler();
app.UseStatusCodePages();

// Settings page (wwwroot/index.html) — serves it at "/" and its static assets.
app.UseDefaultFiles();
app.UseStaticFiles();

app.UseSwagger();
app.UseSwaggerUI(options =>
{
    options.SwaggerEndpoint("/swagger/v1/swagger.json", "CODESYS MCP Server v1");
    options.RoutePrefix = "swagger";
});

app.MapMcp("/mcp");

var log = app.Services.GetRequiredService<ILoggerFactory>().CreateLogger("McpServer");
var ops = app.Services.GetRequiredService<CodesysOperations>();
var settings = app.Services.GetRequiredService<AppSettingsWriter>();
var fileBrowser = app.Services.GetRequiredService<FileBrowserService>();
var profiles = app.Services.GetRequiredService<CodesysProfileService>();

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

// Runs a CodesysOperations call and maps its exceptions onto ProblemDetails responses.
// CodesysOperations (Services/CodesysOperations.cs) is the shared implementation behind both
// this REST API and the MCP tools in Mcp/CodesysTools.cs; this helper only adds the
// REST-specific error shape on top.
async Task<IResult> RunAsync(Func<CancellationToken, Task<JsonElement>> operation, CancellationToken ct)
{
    try
    {
        var data = await operation(ct);
        return Results.Json(data, statusCode: StatusCodes.Status200OK);
    }
    catch (CodesysValidationException ex)
    {
        return ValidationProblemResult(ex);
    }
    catch (ProjectPasswordException ex)
    {
        // 401: the project needs a password that only the user can provide, on the settings page.
        return Results.Problem(
            title: "Project password required",
            detail: ex.Message,
            statusCode: StatusCodes.Status401Unauthorized,
            extensions: new Dictionary<string, object?>
            {
                ["code"] = ex.Code,
                ["project"] = ex.Project.Name,
                ["projectPath"] = ex.Project.Path,
            });
    }
    catch (DeviceLoginException ex)
    {
        // 401: the PLC login (a new first user, or an existing login) is entered by the user on
        // the settings page; the code says which.
        return Results.Problem(
            title: ex.Code switch
            {
                DeviceLogin.UserMissing => "PLC user must be created",
                DeviceLogin.PasswordPolicy => "Password does not meet the PLC's password policy",
                _ => "PLC login required",
            },
            detail: ex.Message,
            statusCode: StatusCodes.Status401Unauthorized,
            extensions: new Dictionary<string, object?>
            {
                ["code"] = ex.Code,
                ["project"] = ex.Project.Name,
                ["projectPath"] = ex.Project.Path,
            });
    }
    catch (ScriptExecutionException ex)
    {
        log.LogError(ex, "Script {Script} failed: {Message}", ex.ScriptName, ex.Message);

        return Results.Problem(
            title: $"CODESYS script '{ex.ScriptName}' failed",
            detail: ex.Message,
            statusCode: StatusCodes.Status502BadGateway,
            extensions: new Dictionary<string, object?>
            {
                ["script"] = ex.ScriptName,
                ["exitCode"] = ex.ExitCode,
                ["pythonTraceback"] = ex.PythonTraceback,
                ["stderr"] = ex.StandardError,
            });
    }
    catch (OperationCanceledException) when (ct.IsCancellationRequested)
    {
        // 499: client closed the request while CODESYS was still working.
        return Results.StatusCode(499);
    }
}

static IResult Problem(string detail, int statusCode) =>
    Results.Problem(detail: detail, statusCode: statusCode);

static IResult ValidationProblemResult(CodesysValidationException ex) =>
    ex.Errors is not null
        ? Results.ValidationProblem(ex.Errors)
        : Problem(ex.Message, StatusCodes.Status400BadRequest);

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

app.MapGet("/health", () => Results.Ok(new
{
    status = "ok",
    version = appVersion,
    utc = DateTimeOffset.UtcNow,
}))
.WithName("Health")
.WithTags("Health")
.WithSummary("Liveness check.");

app.MapGet("/version", () => Results.Json(new { version = appVersion }))
.WithName("Version")
.WithTags("Health")
.WithSummary("Release version of the running server.");

// 0. Settings: CODESYS.exe path + selected project, edited from the page at "/" ----------
app.MapGet("/settings", () => Results.Json(settings.GetCurrent()))
    .WithName("GetSettings")
    .WithTags("Settings")
    .WithSummary("Current CODESYS executable, project paths and project limit.");

app.MapPost("/settings", async (SettingsRequest request, CancellationToken ct) =>
    {
        try
        {
            RequestValidator.Validate(request);

            var saved = await settings.SaveAsync(request, ct);
            return Results.Json(saved);
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("SaveSettings")
    .WithTags("Settings")
    .WithSummary("Create or update appsettings.production.json with the CODESYS executable, project paths and project limit.");

app.MapGet("/tools", () => Results.Json(toolCatalog.List()))
    .WithName("ListTools")
    .WithTags("Settings")
    .WithSummary("Every MCP tool with its description and whether it is enabled.");

app.MapPost("/tools", async (ToolsRequest request, CancellationToken ct) =>
    {
        try
        {
            RequestValidator.Validate(request);

            return Results.Json(await toolCatalog.SaveAsync(request.Tools!, ct));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("SaveTools")
    .WithTags("Settings")
    .WithSummary("Enable or disable MCP tools by name. REST endpoints are not affected.");

app.MapGet("/files", (string? path, string? filter) =>
    {
        try
        {
            return Results.Json(fileBrowser.List(path, filter));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("BrowseFiles")
    .WithTags("Settings")
    .WithSummary("List drives (path omitted) or a directory's folders/files, for the settings page's path picker.");

app.MapGet("/profiles", (string? executablePath) =>
    {
        try
        {
            var path = string.IsNullOrWhiteSpace(executablePath)
                ? settings.GetCurrent().ExecutablePath
                : executablePath;

            return Results.Json(profiles.List(path));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("ListProfiles")
    .WithTags("Settings")
    .WithSummary("CODESYS version profiles installed alongside the given (or currently saved) CODESYS.exe.");

// 0b. Projects and their persistent CODESYS sessions ------------------------------
var sessions = app.Services.GetRequiredService<CodesysSessionPool>();
var projects = app.Services.GetRequiredService<ProjectCatalog>();

app.MapGet("/projects", () => Results.Json(ops.ListProjects()))
    .WithName("ListProjects")
    .WithTags("Projects")
    .WithSummary("Configured projects (default first) with the state of their CODESYS session.");

app.MapPost("/projects/password", (ProjectPasswordRequest request) =>
    {
        try
        {
            var project = ops.SetProjectPassword(request.Project, request.Password);
            return Results.Json(sessions.GetStatus(project));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("SetProjectPassword")
    .WithTags("Projects")
    .WithSummary("Enter (or, with an empty password, forget) the password of a password-protected project. Kept in memory only.");

app.MapPost("/projects/device-credentials", (DeviceCredentialsRequest request) =>
    {
        try
        {
            var project = ops.SetDeviceCredentials(request.Project, request.Username, request.Password);
            return Results.Json(ops.ListProjects().First(p => p.Path == project.Path));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("SetDeviceCredentials")
    .WithTags("Projects")
    .WithSummary("Enter (or, with an empty user name, forget) the PLC user name and password the online tools log in with. Kept in memory only.");

app.MapGet("/sessions", () => Results.Json(projects.List().Select(sessions.GetStatus)))
    .WithName("ListSessions")
    .WithTags("Session")
    .WithSummary("Persistent CODESYS session status of every configured project.");

app.MapGet("/session", (string? project) =>
    {
        try
        {
            return Results.Json(sessions.GetStatus(projects.Resolve(project)));
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }
    })
    .WithName("GetSession")
    .WithTags("Session")
    .WithSummary("Whether the persistent CODESYS instance of a project (default: the default project) is running, and since when.");

app.MapPost("/session/start", (string? project, CancellationToken ct) =>
        RunAsync(async ct2 =>
        {
            try
            {
                return await ops.OpenProjectAsync(project, ct2);
            }
            catch (ScriptExecutionException ex)
            {
                // Opening the project is the point of a start, so its failure is session state.
                sessions.ReportFailure(projects.Resolve(project).Path, $"Start failed: {ex.Message}");
                throw;
            }
        }, ct))
    .WithName("StartSession")
    .WithTags("Session")
    .WithSummary("Start CODESYS (if needed) and open a configured project (default: the default project), so later calls are fast.");

app.MapPost("/session/stop", async (string? project, bool? force, CancellationToken ct) =>
    {
        CodesysProject resolved;
        try
        {
            resolved = projects.Resolve(project);
        }
        catch (CodesysValidationException ex)
        {
            return ValidationProblemResult(ex);
        }

        if (force == true)
            await sessions.ForceStopAsync(resolved.Path);
        else
            await sessions.StopAsync(resolved.Path, ct);

        return Results.Json(sessions.GetStatus(resolved));
    })
    .WithName("StopSession")
    .WithTags("Session")
    .WithSummary("Close a project (default: the default project) and stop its CODESYS instance, releasing the project file. Waits for the running script, unless ?force=true kills CODESYS at once.");

// 1. Project structure -------------------------------------------------------
app.MapGet("/structure", (string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetStructureAsync(project, library, ct2), ct))
    .WithName("GetStructure")
    .WithTags("Structure")
    .WithSummary("Full project structure: POUs, GVLs, DUTs and ENUMs (of a referenced library with ?library=).");

app.MapGet("/libraries", (string? project, string? name, CancellationToken ct) =>
        RunAsync(ct2 => ops.ListLibrariesAsync(project, name, ct2), ct))
    .WithName("GetLibraries")
    .WithTags("Structure")
    .WithSummary("Library references of the project, each with the file it can be read from; ?name= returns one.");

// 2. Read object contents ----------------------------------------------------
// Every read route takes an optional ?library= to read from a referenced library instead.
app.MapGet("/pou/content", (string name, string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetPouContentAsync(name, project, library, ct2), ct))
    .WithName("GetPouContent")
    .WithTags("Read")
    .WithSummary("Full ST source (declaration + implementation) of a POU.");

app.MapGet("/gvl/content", (string name, string? filter, string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetGvlContentAsync(name, filter, project, library, ct2), ct))
    .WithName("GetGvlContent")
    .WithTags("Read")
    .WithSummary("Variables of a global variable list, with types and initial values; optional name filter.");

app.MapGet("/dut/content", (string name, string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetDutContentAsync(name, project, library, ct2), ct))
    .WithName("GetDutContent")
    .WithTags("Read")
    .WithSummary("Fields of a structure/union DUT.");

app.MapGet("/enum/content", (string name, string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetEnumContentAsync(name, project, library, ct2), ct))
    .WithName("GetEnumContent")
    .WithTags("Read")
    .WithSummary("Values of an ENUM DUT.");

app.MapGet("/search", (string pattern, bool? regex, bool? caseSensitive, bool? ignoreComments, int? maxResults, string? project, string? library, CancellationToken ct) =>
        RunAsync(ct2 => ops.SearchTextAsync(
            pattern, regex ?? false, caseSensitive ?? false, ignoreComments ?? false, maxResults, project, library, ct2), ct))
    .WithName("SearchText")
    .WithTags("Read")
    .WithSummary("Search declarations and implementations of all POUs, members, GVLs, DUTs and ENUMs.");

app.MapPost("/telecontrol/create", (TelecontrolCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateTelecontrolNodeAsync(request, project, ct2), ct))
    .WithName("CreateTelecontrolNode")
    .WithTags("Create")
    .WithSummary("Append an offline WAGO or CODESYS Telecontrol station, group or point and save the project.");

app.MapGet("/telecontrol/node", (string controllerPath, Guid? nodeId, string? path, string? childType, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetTelecontrolNodeAsync(controllerPath, nodeId, path, childType, project, ct2), ct))
    .WithName("GetTelecontrolNode")
    .WithTags("Read")
    .WithSummary("Read a WAGO or CODESYS Telecontrol configurator node, its children and supported child types.");

app.MapPost("/telecontrol/update", (TelecontrolUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.UpdateTelecontrolAsync(request, project, token), ct)).WithTags("Update");
app.MapPost("/telecontrol/generate", (TelecontrolGenerateRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.GenerateTelecontrolAsync(request, project, token), ct))
    .WithName("GenerateTelecontrolCode")
    .WithTags("Update")
    .WithSummary("Check a CODESYS Telecontrol (IEC 60870-5-104) configuration and generate its PLC code, then save.");
app.MapPost("/telecontrol/delete", (TelecontrolDeleteRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.DeleteTelecontrolAsync(request, project, token), ct)).WithTags("Delete");
app.MapGet("/protocol/devices", (string? project, CancellationToken ct) =>
        RunAsync(token => ops.ProtocolDevicesAsync(project, token), ct)).WithTags("Read");
app.MapPost("/protocol/device/create", (ProtocolDeviceCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.CreateProtocolDeviceAsync(request, project, token), ct))
    .WithName("CreateProtocolDevice")
    .WithTags("Create")
    .WithSummary("Add a Modbus device, a DNP3 ETH device helper or a CODESYS Telecontrol (IEC 60870-5-104) configurator and save.");
app.MapPost("/protocol/device/delete", (ProtocolDeviceDeleteRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.DeleteProtocolDeviceAsync(request, project, token), ct)).WithTags("Delete");

app.MapGet("/modbus/channels", (string path, string? project, CancellationToken ct) =>
        RunAsync(token => ops.ModbusChannelsAsync(path, project, token), ct)).WithTags("Read");
app.MapPost("/modbus/channel/write", (ModbusChannelRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.WriteModbusChannelAsync(request, project, token), ct)).WithTags("Update");
app.MapGet("/modbus/mappings", (string path, int? offset, int? limit, string? project, CancellationToken ct) =>
        RunAsync(token => ops.ModbusMappingsAsync(path, offset ?? 0, limit ?? 500, project, token), ct)).WithTags("Read");
app.MapPost("/modbus/mapping/set", (ModbusMappingRequest request, string? project, CancellationToken ct) =>
        RunAsync(token => ops.SetModbusMappingAsync(request, project, token), ct)).WithTags("Update");

app.MapGet("/tasks", (string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetTaskConfigurationAsync(project, ct2), ct))
    .WithName("GetTaskConfiguration")
    .WithTags("Read")
    .WithSummary("Tasks with kind, priority, interval, event trigger, watchdog and called POUs.");

app.MapGet("/recipes", (string? definition, string? application, string? filter, string? recipe, int? offset, int? maxVariables, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.GetRecipesAsync(definition, application, filter, recipe, offset, maxVariables, project, ct2), ct))
    .WithName("GetRecipes")
    .WithTags("Read")
    .WithSummary("Recipe Managers with their settings and definitions; with ?definition= its variables and recipe values (paged).");

// 3. Update POU code ---------------------------------------------------------
app.MapPost("/pou/update", (PouUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdatePouAsync(request, project, ct2), ct))
    .WithName("UpdatePou")
    .WithTags("Update")
    .WithSummary("Replace a POU's implementation, declaration, or both.");

// 4. Create new objects ------------------------------------------------------
app.MapPost("/pou/create", (PouCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreatePouAsync(request, project, ct2), ct))
    .WithName("CreatePou")
    .WithTags("Create")
    .WithSummary("Create a POU (PRG, FB, FUN) or interface (ITF).");

app.MapPost("/object/delete", (ObjectDeleteRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.DeleteObjectAsync(request, project, ct2), ct))
    .WithName("DeleteObject")
    .WithTags("Delete")
    .WithSummary("Delete a code object and its children by exact project-relative path, then save.");

app.MapPost("/modbus/create", (ModbusCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateModbusAsync(request, project, ct2), ct))
    .WithName("CreateModbus")
    .WithTags("Create")
    .WithSummary("Add a CODESYS Modbus device or bus adapter to the project and save.");

app.MapPost("/gvl/create", (GvlCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateGvlAsync(request, project, ct2), ct))
    .WithName("CreateGvl")
    .WithTags("Create")
    .WithSummary("Create a new global variable list, optionally with initial variables.");

app.MapPost("/dut/create", (DutCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateDutAsync(request, project, ct2), ct))
    .WithName("CreateDut")
    .WithTags("Create")
    .WithSummary("Create a new STRUCT data unit type with the given fields.");

app.MapPost("/enum/create", (EnumCreateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateEnumAsync(request, project, ct2), ct))
    .WithName("CreateEnum")
    .WithTags("Create")
    .WithSummary("Create a new ENUM data unit type with the given values.");

app.MapPost("/recipes/update", (RecipeUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdateRecipesAsync(request, project, ct2), ct))
    .WithName("UpdateRecipes")
    .WithTags("Update")
    .WithSummary("Add/update/remove variables and create/update/remove recipes of a recipe definition.");

app.MapPost("/tasks/system-events", (SystemEventUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdateSystemEventAsync(request, project, ct2), ct))
    .WithName("UpdateSystemEvent")
    .WithTags("Update")
    .WithSummary("Add, change or remove the handler function of a System Event (Task Configuration > System Events).");

app.MapPost("/tasks/update", (TaskUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdateTaskAsync(request, project, ct2), ct))
    .WithName("UpdateTask")
    .WithTags("Update")
    .WithSummary("Create, change or delete a task: kind, priority, interval, event, watchdog and the POUs it calls.");

app.MapPost("/variables/update", (VariablesUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdateVariablesAsync(request, project, ct2), ct))
    .WithName("UpdateVariables")
    .WithTags("Update")
    .WithSummary("Add, change or remove single variables in a POU or GVL declaration.");

app.MapPost("/build-properties", (BuildPropertiesRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.BuildPropertiesAsync(request, project, ct2), ct))
    .WithName("BuildProperties")
    .WithTags("Update")
    .WithSummary("Read or set build properties (compiler defines, exclude from build, ...) of an object, or the project compiler defines.");

app.MapPost("/project/copy", (ProjectCopyRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CopyProjectAsync(request, project, ct2), ct))
    .WithName("CopyProject")
    .WithTags("Create")
    .WithSummary("Save the project and copy its .project file to a new name in the same folder.");

// 5. Compile -----------------------------------------------------------------
app.MapPost("/compile", (CompileRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CompileAsync(request, project, ct2), ct))
    .WithName("Compile")
    .WithTags("Build")
    .WithSummary("Generate code for every application in the project and return the compiler verdict.");

app.MapPost("/boot-application", (BootApplicationRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CreateBootApplicationAsync(request, project, ct2), ct))
    .WithName("CreateBootApplication")
    .WithTags("Build")
    .WithSummary("Build the application and write its boot application (.app and .crc) to a folder inside the project's folder, offline.");

// 6. Online (PLC) ------------------------------------------------------------
app.MapPost("/plc/connection", (PlcConnectionRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.PlcConnectionAsync(request, project, ct2), ct))
    .WithName("PlcConnection")
    .WithTags("Online")
    .WithSummary("Read or set the PLC's communication settings (gateway, device address or IP); optionally scan the network.");

app.MapPost("/plc/online", (PlcOnlineRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.PlcOnlineAsync(request, project, ct2), ct))
    .WithName("PlcOnline")
    .WithTags("Online")
    .WithSummary("Status, download, online change, start, stop, reset or boot application on the PLC.");

app.MapPost("/plc/variables", (PlcVariablesRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.PlcVariablesAsync(request, project, ct2), ct))
    .WithName("PlcVariables")
    .WithTags("Online")
    .WithSummary("Read, write, force or unforce variables of the application running on the PLC.");

app.MapPost("/dnp3/points", (Dnp3PointsRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.Dnp3PointsAsync(request, project, ct2), ct))
    .WithName("Dnp3Points")
    .WithTags("Protocols")
    .WithSummary("List DNP3 outstations, data models, groups and point arrays (CODESYS DNP3 SL).");

app.MapPost("/dnp3/points/update", (Dnp3PointUpdateRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.UpdateDnp3PointsAsync(request, project, ct2), ct))
    .WithName("Dnp3PointsUpdate")
    .WithTags("Protocols")
    .WithSummary("Add, change or remove points of a DNP3 point array; keeps bounds and group sizes in step.");

app.MapPost("/plc/log", (PlcLogRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.PlcLogAsync(request, project, ct2), ct))
    .WithName("PlcLog")
    .WithTags("Online")
    .WithSummary("Read the PLC log (or another PLC logger); exception addresses are mapped to source lines.");

app.MapPost("/code-position", (CodePositionRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.CodePositionAsync(request, project, ct2), ct))
    .WithName("CodePosition")
    .WithTags("Diagnostics")
    .WithSummary("Map a code address (an exception's area and offset) to the POU, source line and statement.");

app.MapPost("/libraries/types", (LibraryTypesRequest request, string? project, CancellationToken ct) =>
        RunAsync(ct2 => ops.LibraryTypesAsync(request, project, ct2), ct))
    .WithName("LibraryTypes")
    .WithTags("Libraries")
    .WithSummary("Types of the referenced libraries, compiled libraries included, and a type's members.");

log.LogInformation(
    "CODESYS MCP server {Version} starting. REST on this Kestrel instance, MCP tools at /mcp. " +
    "Scripts for one project run serially against its CODESYS instance.", appVersion);

// Pay CODESYS start-up and project load in the background now rather than on the first call —
// for every configured project, each in its own session when more than one is allowed.
app.Lifetime.ApplicationStarted.Register(() =>
{
    var options = app.Services.GetRequiredService<Microsoft.Extensions.Options.IOptionsMonitor<CodesysOptions>>().CurrentValue;
    if (!sessions.Enabled || !options.StartSessionOnStartup)
        return;

    foreach (var project in projects.List())
    {
        _ = Task.Run(async () =>
        {
            try
            {
                log.LogInformation("Warming up the CODESYS session with {Project}", project.Path);
                await ops.OpenProjectAsync(project.Path, app.Lifetime.ApplicationStopping);
                log.LogInformation("CODESYS session for {Project} is warm", project.Name);
            }
            catch (ProjectPasswordException ex)
            {
                // Not a session failure: the settings page asks for the password.
                log.LogWarning("Not warming up {Project}: {Message}", project.Name, ex.Message);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                log.LogWarning(ex, "Warming up the CODESYS session for {Project} failed; it will be retried on the first request", project.Name);
                sessions.ReportFailure(project.Path, $"Warm-up failed: {ex.Message}");
            }
            catch (OperationCanceledException)
            {
            }
        });
    }
});

app.Run();
return 0;
