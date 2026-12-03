using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

public class TelecontrolTargetRequest
{
    [Required] public string ControllerPath { get; set; } = string.Empty;
    [Required] public string Path { get; set; } = string.Empty;
    [Required, RegularExpression("[0-9a-f]{64}")] public string Revision { get; set; } = string.Empty;
}

public sealed class TelecontrolUpdateRequest : TelecontrolTargetRequest
{
    public Dictionary<string, string>? Properties { get; set; }

    /// <summary>CODESYS Telecontrol only: PLC variable per mapping property; "" removes the mapping.</summary>
    public Dictionary<string, string>? Variables { get; set; }
}

public sealed class TelecontrolGenerateRequest
{
    [Required] public string ControllerPath { get; set; } = string.Empty;
}

public sealed class ProtocolDeviceCreateRequest
{
    [Required, RegularExpression(@"[A-Za-z_][A-Za-z0-9_]*")]
    public string Name { get; set; } = string.Empty;

    [Required]
    public string ParentPath { get; set; } = string.Empty;

    [Required, RegularExpression("ethernet|serial-com|tcp-client|tcp-remote-server|tcp-local-server|serial-client|serial-remote-server|serial-local-server|dnp3-eth-helper|codesys-telecontrol")]
    public string Kind { get; set; } = string.Empty;

    [Required, RegularExpression(@"\d+\.\d+\.\d+\.\d+")]
    public string Version { get; set; } = string.Empty;
}

public sealed class TelecontrolDeleteRequest : TelecontrolTargetRequest
{
    public bool IncludeChildren { get; set; }
}

public sealed class ProtocolDeviceDeleteRequest
{
    [Required] public string Path { get; set; } = string.Empty;
    [Required] public Guid? DeviceId { get; set; }
    public bool IncludeChildren { get; set; }
}

public sealed class ModbusChannelRequest
{
    [Required] public string Path { get; set; } = string.Empty;
    [Required, RegularExpression("create|update|delete")] public string Action { get; set; } = string.Empty;
    [Required, RegularExpression("[0-9a-f]{64}")] public string Revision { get; set; } = string.Empty;
    public uint? ChannelId { get; set; }
    public ModbusChannelFields? Channel { get; set; }
    public bool ResetMappings { get; set; }
}

public sealed class ModbusChannelFields
{
    public string? Name { get; set; }
    public string? Comment { get; set; }
    public ushort? FunctionCode { get; set; }
    public ushort? ReadOffset { get; set; }
    public ushort? ReadLength { get; set; }
    public ushort? WriteOffset { get; set; }
    public ushort? WriteLength { get; set; }
    public uint? CycleMs { get; set; }
}

public sealed class ModbusMappingRequest
{
    [Required] public string Path { get; set; } = string.Empty;
    [Required] public Guid? DeviceId { get; set; }
    public int? ConnectorId { get; set; }
    [Required] public long? ParameterId { get; set; }
    public string[] Elements { get; set; } = [];
    [Required(AllowEmptyStrings = true)] public required string ExpectedVariable { get; set; }
    [Required(AllowEmptyStrings = true)] public required string Variable { get; set; }
}
