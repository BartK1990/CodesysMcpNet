using CodesysMcpServer.Web.Services;
using Microsoft.Extensions.Options;
using ModelContextProtocol.Server;

namespace CodesysMcpServer.Web.Mcp;

/// <summary>One MCP tool as the settings page lists it.</summary>
public sealed record ToolStatus(string Name, string Description, bool Enabled);

/// <summary>
/// The registered MCP tools and whether each is enabled (<see cref="CodesysOptions.Tools"/>).
/// The request filters in <c>Program.cs</c> hide disabled tools and reject calls to them; the
/// REST endpoints are not affected.
/// </summary>
public sealed class ToolCatalog
{
    private readonly IReadOnlyList<McpServerTool> _tools;
    private readonly IOptionsMonitor<CodesysOptions> _options;
    private readonly AppSettingsWriter _settings;

    public ToolCatalog(IEnumerable<McpServerTool> tools, IOptionsMonitor<CodesysOptions> options, AppSettingsWriter settings)
    {
        _tools = tools.OrderBy(t => t.ProtocolTool.Name, StringComparer.Ordinal).ToList();
        _options = options;
        _settings = settings;
    }

    public bool IsEnabled(string name) => _options.CurrentValue.IsToolEnabled(name);

    public IReadOnlyList<ToolStatus> List() => _tools
        .Select(t => new ToolStatus(t.ProtocolTool.Name, t.ProtocolTool.Description ?? string.Empty, IsEnabled(t.ProtocolTool.Name)))
        .ToList();

    /// <summary>Saves the given states; tools not named keep theirs.</summary>
    public async Task<IReadOnlyList<ToolStatus>> SaveAsync(IReadOnlyDictionary<string, bool> states, CancellationToken ct)
    {
        var unknown = states.Keys.Where(name => _tools.All(t => t.ProtocolTool.Name != name)).ToList();
        if (unknown.Count > 0)
            throw new CodesysValidationException($"Unknown tool(s): {string.Join(", ", unknown)}");

        await _settings.SaveToolsAsync(states, ct);
        return List();
    }
}
