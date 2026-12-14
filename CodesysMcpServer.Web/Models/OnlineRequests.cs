using System.ComponentModel;
using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

/// <summary>POST /plc/connection. Reads or changes the PLC device's communication settings.</summary>
public sealed class PlcConnectionRequest
{
    [Description("Optional gateway name or GUID (as listed in gateways). Defaults to the device's current gateway, else the first one.")]
    public string? Gateway { get; set; }

    [Description("Set the device address by IP address or host name of the PLC runtime (TCP block driver), e.g. \"192.168.0.10\".")]
    public string? IpAddress { get; set; }

    [Description("Optional TCP port with ipAddress (default 11740).")]
    public int? Port { get; set; }

    [Description("Set the device address in CODESYS's bus-independent format instead, e.g. \"0301.1000.2DDC.C0A8.000A\" (from a scan).")]
    public string? Address { get; set; }

    [Description("Set the device by its name as a network scan reports it instead.")]
    public string? DeviceName { get; set; }

    [Description("Also scan the gateway's network for PLCs (can take several seconds; PLCs behind NAT, e.g. in Docker, are not found by a scan - set ipAddress).")]
    public bool Scan { get; set; }

    [Description("Optional device name when the project has several PLCs. Defaults to the device of the active application.")]
    public string? Device { get; set; }

    [Description("Optional application whose device to use.")]
    public string? Application { get; set; }
}

/// <summary>POST /plc/online. One online command on the PLC application.</summary>
public sealed class PlcOnlineRequest
{
    [Required(AllowEmptyStrings = false)]
    [RegularExpression("^(status|login|download|online_change|start|stop|reset|boot_application)$",
        ErrorMessage = "action must be status, login, download, online_change, start, stop, reset or boot_application.")]
    [Description("status: log in without changing anything and report the application state. login: same as status (use with createInitialUser). download: full download (stops the application), then start and boot application. online_change: online change, falling back to a full download unless onlineChangeOnly. start, stop. reset: warm, cold or origin (resetKind). boot_application: create the boot application on the PLC from the application running there.")]
    public string Action { get; set; } = "status";

    [Description("download / online_change: start the application afterwards (default true). reset: start it after the reset (default false).")]
    public bool? Start { get; set; }

    [Description("download / online_change: create the boot application on the PLC afterwards, so the application survives a PLC restart (default true).")]
    public bool BootApplication { get; set; } = true;

    [Description("online_change: fail instead of falling back to a full download when an online change is not possible.")]
    public bool OnlineChangeOnly { get; set; }

    [RegularExpression("^(warm|cold|origin)$", ErrorMessage = "resetKind must be warm, cold or origin.")]
    [Description("reset: warm (keeps retain variables, default), cold (keeps persistent variables) or origin (deletes the application from the PLC).")]
    public string? ResetKind { get; set; }

    [Description("download / online_change: delete other applications on the PLC that are not in the project.")]
    public bool DeleteForeignApplications { get; set; }

    [Description("Create the PLC's first user from the user name and password entered on the settings page, when the PLC has no user yet. Only with the user's consent: it creates an administrator account on the PLC.")]
    public bool CreateInitialUser { get; set; }

    [Range(5, 600)]
    [Description("Optional timeout in seconds for start/stop and similar waits (default 60).")]
    public int? TimeoutSeconds { get; set; }

    [Description("Optional application name. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /plc/variables. Read, write, force or unforce variables online.</summary>
public sealed class PlcVariablesRequest
{
    [Required(AllowEmptyStrings = false)]
    [RegularExpression("^(read|write|force|unforce)$", ErrorMessage = "action must be read, write, force or unforce.")]
    [Description("read: current values of expressions. write: write values once. force: force values (they stay until unforced). unforce: release forced expressions (all when expressions is empty).")]
    public string Action { get; set; } = "read";

    [Description("Expressions to read or unforce, fully qualified as in the IDE's watch list, e.g. \"Application.PLC_PRG.xRun\" or \"Application.GVL.iCount\".")]
    public List<string>? Expressions { get; set; }

    [Description("write / force: expression -> value as IEC literal text, e.g. {\"Application.GVL.xUseBigModel\": \"TRUE\", \"Application.GVL.rSet\": \"12.5\"}.")]
    public Dictionary<string, string?>? Values { get; set; }

    [Description("unforce: restore the value from before forcing instead of keeping the forced one.")]
    public bool Restore { get; set; }

    [Description("Optional application name. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /boot-application. Writes the boot application to files, offline.</summary>
public sealed class BootApplicationRequest
{
    [Description("Optional folder for the .app and .crc files, relative to the project's folder (default \"BootApplication\"). It must stay inside the project's folder.")]
    public string? OutputDirectory { get; set; }

    [Description("Optional application name. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /plc/device-credentials. Kept in memory only, never saved or returned.</summary>
public sealed class DeviceCredentialsRequest
{
    /// <summary>A configured project's name or full path; omit for the default project.</summary>
    public string? Project { get; set; }

    /// <summary>User name on the PLC. Empty forgets the stored credentials.</summary>
    public string? Username { get; set; }

    public string? Password { get; set; }
}
