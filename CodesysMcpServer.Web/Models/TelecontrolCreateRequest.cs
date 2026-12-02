using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

public sealed class TelecontrolCreateRequest
{
    [Required]
    public string ControllerPath { get; set; } = string.Empty;

    [Required]
    public string Path { get; set; } = string.Empty;

    public Dictionary<string, string>? Properties { get; set; }
}
