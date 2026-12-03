using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

public sealed class TelecontrolCreateRequest
{
    [Required]
    public string ControllerPath { get; set; } = string.Empty;

    [Required]
    public string Path { get; set; } = string.Empty;

    public Dictionary<string, string>? Properties { get; set; }

    /// <summary>CODESYS Telecontrol only: PLC variable per mapping property, e.g. IEC754 → GVL.rValue.</summary>
    public Dictionary<string, string>? Variables { get; set; }
}
