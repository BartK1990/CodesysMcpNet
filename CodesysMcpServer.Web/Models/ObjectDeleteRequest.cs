using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

public sealed class ObjectDeleteRequest
{
    [Required]
    public string Path { get; set; } = string.Empty;
}
