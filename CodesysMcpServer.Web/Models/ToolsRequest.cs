using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

/// <summary>POST /tools — which MCP tools are offered to clients.</summary>
public sealed class ToolsRequest
{
    /// <summary>Tool name to enabled (true) or disabled (false). Tools not named keep their state.</summary>
    [Required]
    public Dictionary<string, bool>? Tools { get; set; }
}
