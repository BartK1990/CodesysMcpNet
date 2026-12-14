using System.Collections.Concurrent;

namespace CodesysMcpServer.Web.Services;

/// <summary>A PLC user name and password (device user management), as entered on the settings page.</summary>
public sealed record DeviceCredential(string Username, string Password);

/// <summary>
/// What the last online call learned about the PLC login of a project, so the settings page and
/// the tools can say whether a NEW user must be created or an EXISTING login entered.
/// </summary>
/// <param name="State">
/// <see cref="DeviceLogin.UserMissing"/>, <see cref="DeviceLogin.LoginRequired"/>,
/// <see cref="DeviceLogin.LoginInvalid"/> or <see cref="DeviceLogin.LoggedIn"/>.
/// </param>
/// <param name="PlcUser">The PLC user the last successful login ran as, when the PLC reports it.</param>
/// <param name="At">When it was learned.</param>
public sealed record DeviceLoginStatus(string State, string? PlcUser, DateTimeOffset At);

/// <summary>PLC login states; the first three are also the scripts' error codes.</summary>
public static class DeviceLogin
{
    /// <summary>The PLC has no user yet: a new one must be created (plc_online, createInitialUser).</summary>
    public const string UserMissing = "device_user_missing";

    /// <summary>The PLC has users and asked for a login, but none was entered.</summary>
    public const string LoginRequired = "device_login_required";

    /// <summary>The PLC rejected the entered login.</summary>
    public const string LoginInvalid = "device_login_invalid";

    /// <summary>Creating the PLC's first user failed: the password does not meet the PLC's password policy.</summary>
    public const string PasswordPolicy = "device_password_policy";

    /// <summary>The last online call logged in.</summary>
    public const string LoggedIn = "ok";

    public static bool IsFailureCode(string? code) => code is UserMissing or LoginRequired or LoginInvalid or PasswordPolicy;
}

/// <summary>
/// PLC login credentials per configured project, used by the online tools (plc_online,
/// plc_variables). Like <see cref="ProjectPasswords"/> they are kept in memory only, never
/// written to settings files and never returned; scripts receive them through a short-lived
/// file deleted right after the request. Also keeps the last known login state per project.
/// </summary>
public sealed class DeviceCredentials
{
    private readonly ConcurrentDictionary<string, DeviceCredential> _credentials = new(StringComparer.OrdinalIgnoreCase);
    private readonly ConcurrentDictionary<string, DeviceLoginStatus> _status = new(StringComparer.OrdinalIgnoreCase);

    public DeviceCredential? Get(string projectPath) =>
        _credentials.TryGetValue(ProjectCatalog.Normalize(projectPath), out var credential) ? credential : null;

    public bool Has(string projectPath) => _credentials.ContainsKey(ProjectCatalog.Normalize(projectPath));

    /// <summary>Stores, or with an empty user name forgets, the credentials of a project's PLC.</summary>
    public void Set(string projectPath, string? username, string? password)
    {
        var key = ProjectCatalog.Normalize(projectPath);
        if (string.IsNullOrWhiteSpace(username))
            _credentials.TryRemove(key, out _);
        else
            _credentials[key] = new DeviceCredential(username.Trim(), password ?? string.Empty);

        // A missing or rejected login is answered by the new one (untested until the next call);
        // a PLC without users still needs its first user created, whatever was entered (after a
        // password the PLC's policy refused, the new one is again ready to create).
        if (_status.TryGetValue(key, out var status))
        {
            if (status.State == DeviceLogin.PasswordPolicy)
                _status[key] = status with { State = DeviceLogin.UserMissing, At = DateTimeOffset.Now };
            else if (status.State != DeviceLogin.UserMissing)
                _status.TryRemove(key, out _);
        }
    }

    public DeviceLoginStatus? Status(string projectPath) =>
        _status.TryGetValue(ProjectCatalog.Normalize(projectPath), out var status) ? status : null;

    public void MarkFailure(string projectPath, string code) =>
        _status[ProjectCatalog.Normalize(projectPath)] = new DeviceLoginStatus(code, null, DateTimeOffset.Now);

    public void MarkLoggedIn(string projectPath, string? plcUser) =>
        _status[ProjectCatalog.Normalize(projectPath)] =
            new DeviceLoginStatus(DeviceLogin.LoggedIn, string.IsNullOrWhiteSpace(plcUser) ? null : plcUser, DateTimeOffset.Now);
}

/// <summary>
/// An online call failed on the PLC login. Maps to HTTP 401 in the REST layer; the message says
/// whether a new PLC user must be created or an existing login entered on the settings page.
/// </summary>
public sealed class DeviceLoginException : Exception
{
    public DeviceLoginException(CodesysProject project, string code, string message, Exception inner)
        : base(message, inner)
    {
        Project = project;
        Code = code;
    }

    public CodesysProject Project { get; }

    /// <summary>One of the failure codes in <see cref="DeviceLogin"/>.</summary>
    public string Code { get; }
}
