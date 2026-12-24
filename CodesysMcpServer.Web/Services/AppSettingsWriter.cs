using System.Text.Json;
using System.Text.Json.Nodes;
using CodesysMcpServer.Web.Models;
using Microsoft.Extensions.Options;

namespace CodesysMcpServer.Web.Services;

/// <summary>
/// Backs the settings page (<c>wwwroot/index.html</c>, <c>GET</c>/<c>POST /settings</c>).
/// Persists the CODESYS executable path, the project paths and the enabled MCP tools to
/// <c>appsettings.production.json</c> next to the running binary (<see cref="AppContext.BaseDirectory"/>)
/// — the same path <c>Program.cs</c> registers as a reloading configuration source, so a save
/// takes effect immediately without restarting the server. That file is excluded from source
/// control and from the build/publish output (see McpServer.csproj and .gitignore): it only
/// ever exists as a machine-local file created the first time someone saves settings.
/// </summary>
public sealed class AppSettingsWriter
{
    private static readonly JsonSerializerOptions WriteOptions = new() { WriteIndented = true };
    private static readonly TimeSpan ReloadWait = TimeSpan.FromSeconds(5);

    // Guards read-modify-write of the settings file against concurrent saves.
    private static readonly SemaphoreSlim FileLock = new(1, 1);

    private readonly string _path;
    private readonly IOptionsMonitor<CodesysOptions> _options;

    public AppSettingsWriter(IOptionsMonitor<CodesysOptions> options)
    {
        _options = options;
        _path = Path.Combine(AppContext.BaseDirectory, "appsettings.production.json");
    }

    public SettingsSnapshot GetCurrent()
    {
        var current = _options.CurrentValue;
        return Describe(
            current.ExecutablePath,
            current.ProjectPath ?? string.Empty,
            current.Profile ?? string.Empty,
            current.EffectiveMaxProjects,
            current.AdditionalProjectPaths,
            current.StartSessionOnStartup);
    }

    /// <summary>
    /// Validates and saves <paramref name="request"/>. Paths must exist; <c>MaxProjects</c>,
    /// <c>AdditionalProjectPaths</c> and <c>StartSessionOnStartup</c> keep their current values when omitted.
    /// </summary>
    public async Task<SettingsSnapshot> SaveAsync(SettingsRequest request, CancellationToken ct)
    {
        var current = _options.CurrentValue;
        var executablePath = request.ExecutablePath.Trim();
        var projectPath = request.ProjectPath.Trim();
        var profile = request.Profile.Trim();
        var maxProjects = request.MaxProjects ?? current.EffectiveMaxProjects;
        var additional = CleanAdditional(projectPath, request.AdditionalProjectPaths ?? current.AdditionalProjectPaths);
        var startOnStartup = request.StartSessionOnStartup ?? current.StartSessionOnStartup;

        if (!File.Exists(executablePath))
            throw new CodesysValidationException($"CODESYS executable not found: {executablePath}");

        ProjectCatalog.ValidateExtension(projectPath);
        if (!File.Exists(projectPath))
            throw new CodesysValidationException($"Project file not found: {projectPath}");

        if (additional.Count > maxProjects - 1)
        {
            throw new CodesysValidationException(maxProjects == 1
                ? "Max projects is 1, so no additional projects can be configured. Remove them or raise Max projects."
                : $"Max projects is {maxProjects}, so at most {maxProjects - 1} additional project(s) can be configured; got {additional.Count}.");
        }

        foreach (var path in additional)
            ProjectCatalog.ValidateExtension(path);

        var missing = additional.FirstOrDefault(p => !File.Exists(p));
        if (missing is not null)
            throw new CodesysValidationException($"Project file not found: {missing}");

        await UpdateFileAsync(codesys =>
        {
            codesys["ExecutablePath"] = executablePath;
            codesys["ProjectPath"] = projectPath;
            codesys["Profile"] = profile;
            codesys["MaxProjects"] = maxProjects;
            codesys["AdditionalProjectPaths"] = new JsonArray(additional.Select(p => (JsonNode?)JsonValue.Create(p)).ToArray());
            codesys["StartSessionOnStartup"] = startOnStartup;
        }, ct);

        await WaitForReloadAsync(current =>
            current.ExecutablePath == executablePath &&
            current.ProjectPath == projectPath &&
            (current.Profile ?? string.Empty) == profile &&
            current.EffectiveMaxProjects == maxProjects &&
            current.AdditionalProjectPaths.SequenceEqual(additional) &&
            current.StartSessionOnStartup == startOnStartup, ct);
        return Describe(executablePath, projectPath, profile, maxProjects, additional, startOnStartup);
    }

    /// <summary>Saves the enabled state of the named MCP tools; the others keep theirs.</summary>
    public async Task SaveToolsAsync(IReadOnlyDictionary<string, bool> states, CancellationToken ct)
    {
        await UpdateFileAsync(codesys =>
        {
            if (codesys["Tools"] is not JsonObject tools)
            {
                tools = new JsonObject();
                codesys["Tools"] = tools;
            }

            foreach (var (name, enabled) in states)
                tools[name] = enabled;
        }, ct);

        await WaitForReloadAsync(current => states.All(s => current.IsToolEnabled(s.Key) == s.Value), ct);
    }

    /// <summary>Applies <paramref name="change"/> to the "Codesys" section, keeping everything else in the file.</summary>
    private async Task UpdateFileAsync(Action<JsonObject> change, CancellationToken ct)
    {
        await FileLock.WaitAsync(ct);
        try
        {
            var root = await ReadRootAsync(ct);

            if (root[CodesysOptions.SectionName] is not JsonObject codesys)
            {
                codesys = new JsonObject();
                root[CodesysOptions.SectionName] = codesys;
            }

            change(codesys);
            await File.WriteAllTextAsync(_path, root.ToJsonString(WriteOptions), ct);
        }
        finally
        {
            FileLock.Release();
        }
    }

    /// <summary>
    /// The file watcher reloads configuration shortly after the write. Wait for it (briefly), so
    /// the request right after a save — e.g. the page re-reading <c>/projects</c> — already sees it.
    /// </summary>
    private async Task WaitForReloadAsync(Func<CodesysOptions, bool> isLoaded, CancellationToken ct)
    {
        var deadline = DateTime.UtcNow + ReloadWait;
        while (DateTime.UtcNow < deadline)
        {
            if (isLoaded(_options.CurrentValue))
                return;

            await Task.Delay(50, ct);
        }
    }

    /// <summary>Trims, drops blanks, and removes duplicates (including of the default project).</summary>
    private static List<string> CleanAdditional(string projectPath, IEnumerable<string> paths)
    {
        var result = new List<string>();
        foreach (var raw in paths)
        {
            var path = raw?.Trim();
            if (string.IsNullOrEmpty(path) || ProjectCatalog.SamePath(path, projectPath) ||
                result.Any(p => ProjectCatalog.SamePath(p, path)))
            {
                continue;
            }

            result.Add(path);
        }

        return result;
    }

    private async Task<JsonObject> ReadRootAsync(CancellationToken ct)
    {
        if (!File.Exists(_path))
            return new JsonObject();

        var text = await File.ReadAllTextAsync(_path, ct);
        if (string.IsNullOrWhiteSpace(text))
            return new JsonObject();

        return JsonNode.Parse(text) as JsonObject ?? new JsonObject();
    }

    private static SettingsSnapshot Describe(
        string executablePath,
        string projectPath,
        string profile,
        int maxProjects,
        IEnumerable<string> additionalProjectPaths,
        bool startSessionOnStartup) => new(
        executablePath,
        projectPath,
        profile,
        !string.IsNullOrWhiteSpace(executablePath) && File.Exists(executablePath),
        !string.IsNullOrWhiteSpace(projectPath) && File.Exists(projectPath),
        maxProjects,
        CodesysOptions.MaxProjectsLimit,
        additionalProjectPaths
            .Where(p => !string.IsNullOrWhiteSpace(p))
            .Select(p => new ProjectPathStatus(p, File.Exists(p)))
            .ToList(),
        startSessionOnStartup);
}
