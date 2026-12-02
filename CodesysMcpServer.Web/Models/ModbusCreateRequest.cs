using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

public sealed class ModbusCreateRequest
{
    [Required, RegularExpression(@"[A-Za-z_][A-Za-z0-9_]*")]
    public string Name { get; set; } = string.Empty;

    [Required]
    public string ParentPath { get; set; } = string.Empty;

    [Required, RegularExpression("ethernet|serial-com|tcp-client|tcp-remote-server|tcp-local-server|serial-client|serial-remote-server|serial-local-server")]
    public string Kind { get; set; } = string.Empty;

    [Required, RegularExpression(@"\d+\.\d+\.\d+\.\d+")]
    public string Version { get; set; } = string.Empty;
}
