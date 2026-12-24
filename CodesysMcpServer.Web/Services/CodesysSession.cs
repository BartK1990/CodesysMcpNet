using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Microsoft.Extensions.Options;

namespace CodesysMcpServer.Web.Services;

/// <summary>Snapshot of the persistent CODESYS session, for <c>GET /session</c> and the settings page.</summary>
/// <param name="State">
/// <c>disabled</c> (KeepSessionAlive off), <c>stopped</c>, <c>starting</c> (CODESYS launching /
/// project loading), <c>ready</c> (idle with the project open), <c>busy</c> (running a script)
/// or <c>stopping</c>.
/// </param>
/// <param name="CurrentScript">Script being run right now, if any.</param>
/// <param name="BusySince">When the current script was submitted.</param>
/// <param name="QueuedRequests">Requests waiting for the current one to finish (they run one at a time).</param>
/// <param name="LastError">Last session-level failure (crash, timeout, failed start), cleared by the next success.</param>
/// <param name="Project">Name of the project this session serves (filled in by <see cref="CodesysSessionPool"/>).</param>
/// <param name="ProjectPath">Full path of that project.</param>
/// <param name="PasswordNeeded"><c>password_required</c> / <c>password_invalid</c> when the project could not be opened for its password.</param>
/// <param name="HasPassword">Whether a password was entered for the project (it is never returned).</param>
/// <param name="HasDeviceCredentials">Whether a PLC user name and password were entered for the project's PLC.</param>
/// <param name="PlcLogin">Last known PLC login state, as in <see cref="ProjectSummary.PlcLogin"/>.</param>
/// <param name="PlcUser">The PLC user the last successful online call was logged in as.</param>
public sealed record CodesysSessionStatus(
    string State,
    bool Enabled,
    bool Running,
    int? ProcessId,
    DateTimeOffset? StartedAt,
    int RequestsServed,
    string? CurrentScript,
    DateTimeOffset? BusySince,
    string? LastError,
    DateTimeOffset? LastErrorAt,
    string? Project = null,
    string? ProjectPath = null,
    string? PasswordNeeded = null,
    bool HasPassword = false,
    bool HasDeviceCredentials = false,
    string? PlcLogin = null,
    string? PlcUser = null,
    int QueuedRequests = 0);

/// <summary>
/// Keeps one CODESYS instance alive running <c>Scripts/session_host.py</c>, which holds the
/// project open and serves script requests from a queue directory. Starting CODESYS and
/// loading a project take minutes; a request against a warm session takes seconds.
///
/// Hand-off protocol
/// -----------------
/// The request file written by <see cref="PythonRunner"/> (it carries the script name and
/// the result path) is moved atomically into the queue directory. The host claims it by
/// renaming it, runs the script and writes the usual envelope to the result path, which
/// this class polls for. See session_host.py for the host side.
///
/// Nothing is queued before the host reports (through a ready file) that CODESYS is up. A host
/// that is up but does not claim a request is stale: it is replaced and the request, which
/// never ran, is sent to the new one.
///
/// Lifetime
/// --------
/// Started lazily on the first request (or at server start-up, see
/// <see cref="CodesysOptions.StartSessionOnStartup"/>), restarted automatically after a crash
/// or when the CODESYS executable/profile settings change, and stopped when the server stops.
/// The host also exits by itself when this server process disappears, so it never lingers
/// holding the project locked.
///
/// One instance per project when <see cref="CodesysOptions.MaxProjects"/> is above 1, each with
/// its own queue directory (see <see cref="CodesysSessionPool"/>); a single shared one otherwise.
///
/// Not thread-safe on purpose: every call arrives under its <see cref="CodesysSessionPool"/>
/// gate, except <see cref="DisposeAsync"/> at shutdown.
/// </summary>
public sealed class CodesysSession : IAsyncDisposable
{
    private const string HostScript = "session_host.py";
    private const string ShutdownScript = "__shutdown__";
    private const string UnansweredSuffix = ".unanswered";
    private const int OutputTailLines = 200;
    private const int ErrorTailLines = 5;

    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly TimeSpan PollInterval = TimeSpan.FromMilliseconds(100);
    private static readonly TimeSpan ShutdownGracePeriod = TimeSpan.FromSeconds(20);
    private static readonly TimeSpan KillGracePeriod = TimeSpan.FromSeconds(10);

    // Normally a fraction of a second. Generous because the host first finishes cleaning up
    // after the previous request (e.g. closing the project to discard unsaved changes).
    private static readonly TimeSpan ClaimTimeout = TimeSpan.FromSeconds(60);

    // All CODESYS processes of a user share option files (CODESYS.opt). One that starts while
    // another has such a file open quits, so give the other a moment before the second start.
    private static readonly TimeSpan RestartDelay = TimeSpan.FromSeconds(3);

    private readonly IOptionsMonitor<CodesysOptions> _optionsMonitor;
    private readonly ILogger _logger;
    private readonly string _key;
    private readonly Queue<string> _outputTail = new();
    private readonly Queue<string> _errorTail = new();   // guarded by _outputTail

    private Process? _process;
    private string? _signature;
    private string? _queueDirectory;
    private DateTimeOffset? _startedAt;
    private int _requestsServed;

    // Read by GetStatus from other threads; only ever informational.
    private volatile string? _currentScript;
    private DateTimeOffset? _busySince;
    private volatile bool _stopping;
    private volatile bool _disposed;

    // A request is admitted with the count it saw when it was made; a higher count since then
    // means that the user force-stopped the session, which ends that request.
    private int _forceStops;
    private int _admittedForceStops;
    private string? _lastError;
    private DateTimeOffset? _lastErrorAt;

    /// <param name="key">Names this session's queue directory and config file under the work directory.</param>
    public CodesysSession(IOptionsMonitor<CodesysOptions> options, ILogger logger, string key)
    {
        _optionsMonitor = options;
        _logger = logger;
        _key = key;
    }

    private CodesysOptions Options => _optionsMonitor.CurrentValue;

    /// <summary>Whether requests should go through the session rather than a one-shot CODESYS run.</summary>
    public bool Enabled => Options.UseCodesys && Options.KeepSessionAlive;

    public CodesysSessionStatus GetStatus()
    {
        var process = _process;
        var running = IsRunning(process);
        var currentScript = _currentScript;

        var state =
            !Enabled ? "disabled" :
            _stopping ? "stopping" :
            currentScript is not null && (!running || _requestsServed == 0) ? "starting" :
            currentScript is not null ? "busy" :
            running ? "ready" :
            "stopped";

        return new CodesysSessionStatus(
            state,
            Enabled,
            running,
            running ? process!.Id : null,
            running ? _startedAt : null,
            _requestsServed,
            currentScript,
            currentScript is not null ? _busySince : null,
            _lastError,
            _lastErrorAt);
    }

    /// <summary>Records a session-level failure (e.g. a failed warm-up) for the status display.</summary>
    public void ReportFailure(string message)
    {
        _lastError = message;
        _lastErrorAt = DateTimeOffset.UtcNow;
    }

    /// <summary>Flags a pending stop so the status shows it while in-flight work finishes.</summary>
    public void MarkStopping() => _stopping = true;

    /// <summary>How often the session was force-stopped, see <see cref="RequestForceStop"/>.</summary>
    public int ForceStops => Volatile.Read(ref _forceStops);

    /// <summary>
    /// Makes the running request kill CODESYS and fail, and fails the ones already waiting.
    /// Safe to call without the gate; <see cref="ForceStopAsync"/> completes the stop under it.
    /// </summary>
    public void RequestForceStop()
    {
        _stopping = true;
        Interlocked.Increment(ref _forceStops);
    }

    private bool ForceStopRequested => ForceStops != _admittedForceStops;

    /// <summary>
    /// Queues a request with the session (starting it if needed) and waits for its result file.
    /// Returns the time spent waiting; the caller reads and interprets the envelope.
    /// </summary>
    /// <param name="forceStopsSeen"><see cref="ForceStops"/> when the request was made, before it waited for its turn.</param>
    public async Task<TimeSpan> RunAsync(
        string scriptName,
        string scriptsDirectory,
        string workDirectory,
        string requestPath,
        string resultPath,
        int forceStopsSeen,
        CancellationToken ct)
    {
        _admittedForceStops = forceStopsSeen;
        if (ForceStopRequested)
        {
            throw new ScriptExecutionException(
                scriptName,
                $"The CODESYS session was force-stopped by the user while '{scriptName}' was waiting for its turn. The script did not run.");
        }

        _busySince = DateTimeOffset.UtcNow;
        _currentScript = scriptName;
        try
        {
            var elapsed = await RunCoreAsync(scriptName, scriptsDirectory, workDirectory, requestPath, resultPath, ct);
            _lastError = null;
            _lastErrorAt = null;
            return elapsed;
        }
        catch (ScriptExecutionException ex)
        {
            ReportFailure(ex.Message);
            throw;
        }
        finally
        {
            _currentScript = null;
        }
    }

    private async Task<TimeSpan> RunCoreAsync(
        string scriptName,
        string scriptsDirectory,
        string workDirectory,
        string requestPath,
        string resultPath,
        CancellationToken ct)
    {
        for (var attempt = 1; ; attempt++)
        {
            var process = await EnsureStartedAsync(scriptsDirectory, workDirectory, ct);

            // A caller that gave up during start-up still leaves a warm session for the next one.
            ct.ThrowIfCancellationRequested();

            var elapsed = await SubmitAsync(process, scriptName, requestPath, resultPath, ct);
            if (elapsed is not null)
            {
                _requestsServed++;
                return elapsed.Value;
            }

            // The host never picked the request up, so nothing ran and it is safe to send it again.
            await DiscardProcessAsync(process);
            if (attempt == 2)
            {
                throw new ScriptExecutionException(
                    scriptName,
                    $"The CODESYS session did not pick up '{scriptName}', not even after a restart. The script did not run.",
                    stderr: OutputTail());
            }

            _logger.LogWarning("CODESYS session {Key} did not pick up {Script}; restarting it and sending the request again", _key, scriptName);
        }
    }

    /// <summary>
    /// Hands one request to a ready host and waits for its result. Returns null when the host
    /// exited or stalled without claiming it; the request file is then back at <paramref name="requestPath"/>.
    /// </summary>
    private async Task<TimeSpan?> SubmitAsync(
        Process process, string scriptName, string requestPath, string resultPath, CancellationToken ct)
    {
        var queuedPath = Path.Combine(_queueDirectory!, Path.GetFileName(requestPath));
        var unansweredPath = queuedPath + UnansweredSuffix;

        File.Move(requestPath, queuedPath);

        var stopwatch = Stopwatch.StartNew();
        var timeout = TimeSpan.FromSeconds(Math.Max(1, Options.TimeoutSeconds));
        var cancellationSeen = false;

        while (!File.Exists(resultPath))
        {
            if (ForceStopRequested)
            {
                _logger.LogWarning("CODESYS session {Key} is force-stopped while running {Script}", _key, scriptName);
                await DiscardProcessAsync(process);
                throw new ScriptExecutionException(
                    scriptName,
                    $"The CODESYS session was force-stopped by the user while running '{scriptName}'. Its unsaved changes are " +
                    "lost, but changes it already saved remain: check the project before repeating the call.",
                    stderr: OutputTail());
            }

            var exited = !IsRunning(process);

            // Requests are sent one at a time, so a live host is idle now and claims within one
            // poll interval. The withdrawal settles the race: if it succeeds, the script never ran.
            if ((exited || stopwatch.Elapsed > ClaimTimeout) && TryWithdraw(queuedPath, requestPath))
                return null;

            if (exited)
            {
                // It may have answered just before exiting.
                if (File.Exists(resultPath))
                    break;

                var exitCode = ExitCodeOf(process);
                throw new ScriptExecutionException(
                    scriptName,
                    $"The CODESYS session exited (code {exitCode?.ToString() ?? "unknown"}) while running '{scriptName}'. " +
                    "It will be restarted on the next request.",
                    exitCode,
                    stderr: OutputTail());
            }

            // Written by the host when it is done with a request but could not deliver the result.
            if (File.Exists(unansweredPath))
            {
                TryDelete(unansweredPath);
                throw new ScriptExecutionException(
                    scriptName,
                    $"The CODESYS session finished '{scriptName}' but could not deliver its result (see the server log). " +
                    "Changes it made may have been saved: check the project before repeating the call.",
                    stderr: OutputTail());
            }

            if (stopwatch.Elapsed > timeout)
            {
                _logger.LogWarning("Script {Script} timed out after {Timeout}s; killing the CODESYS session", scriptName, Options.TimeoutSeconds);
                await DiscardProcessAsync(process);
                throw new ScriptExecutionException(
                    scriptName,
                    $"Script '{scriptName}' timed out after {Options.TimeoutSeconds}s. The CODESYS session was terminated " +
                    "and will be restarted on the next request.",
                    stderr: OutputTail());
            }

            // A request the host has not picked up yet can be withdrawn cleanly. Once claimed it
            // cannot be interrupted without killing the session, so it is allowed to finish.
            if (ct.IsCancellationRequested && !cancellationSeen)
            {
                cancellationSeen = true;
                if (TryWithdraw(queuedPath, requestPath))
                    ct.ThrowIfCancellationRequested();

                _logger.LogInformation("Request for {Script} was cancelled but CODESYS is already running it; waiting for it to finish", scriptName);
            }

            await Task.Delay(PollInterval, CancellationToken.None);
        }

        return stopwatch.Elapsed;
    }

    /// <summary>Stops the session gracefully (the host closes the project without saving).</summary>
    public async Task StopAsync()
    {
        try
        {
            await StopCoreAsync();
        }
        finally
        {
            _stopping = false;
        }
    }

    /// <summary>Kills CODESYS without asking the host to close the project.</summary>
    public async Task ForceStopAsync()
    {
        try
        {
            if (_process is { } process)
                await DiscardProcessAsync(process);
        }
        finally
        {
            _stopping = false;
        }
    }

    private async Task StopCoreAsync()
    {
        var process = _process;
        _process = null;
        _signature = null;
        _startedAt = null;

        if (!IsRunning(process))
        {
            process?.Dispose();
            return;
        }

        _logger.LogInformation("Stopping CODESYS session {Key} (pid {Pid})", _key, process!.Id);

        try
        {
            var id = Guid.NewGuid().ToString("N");
            await EnqueueAsync(id, new { script = ShutdownScript, resultPath = Path.Combine(_queueDirectory!, id + ".res.json") });

            using var grace = new CancellationTokenSource(ShutdownGracePeriod);
            await process.WaitForExitAsync(grace.Token);
            _logger.LogInformation("CODESYS session stopped");
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "CODESYS session did not stop gracefully; killing it");
            await KillAsync(process);
        }
        finally
        {
            process.Dispose();
        }
    }

    public async ValueTask DisposeAsync()
    {
        _disposed = true;   // an in-flight request must not start CODESYS again
        await StopAsync();
    }

    /// <summary>Returns the running host, starting one first if needed. It is ready for requests on return.</summary>
    private async Task<Process> EnsureStartedAsync(string scriptsDirectory, string workDirectory, CancellationToken ct)
    {
        var options = Options;
        var signature = string.Join('|',
            options.ExecutablePath,
            options.Profile,
            options.NoUserInterface,
            string.Join(' ', options.AdditionalArguments),
            options.SessionIdleMinutes,
            workDirectory);

        if (IsRunning(_process))
        {
            if (signature == _signature)
                return _process!;

            _logger.LogInformation("CODESYS settings changed; restarting the session");
            await StopCoreAsync();
        }
        else if (_process is not null)
        {
            _logger.LogWarning("CODESYS session (pid {Pid}) is no longer running; starting a new one", _process.Id);
            _process.Dispose();
            _process = null;
        }

        for (var attempt = 1; ; attempt++)
        {
            ct.ThrowIfCancellationRequested();
            ObjectDisposedException.ThrowIf(_disposed, this);
            ThrowIfForceStoppedWhileStarting();

            var (process, readyPath) = await StartProcessAsync(options, signature, scriptsDirectory, workDirectory);
            if (await WaitUntilReadyAsync(process, readyPath, options))
                return process;

            var exitCode = ExitCodeOf(process);
            await DiscardProcessAsync(process);
            ObjectDisposedException.ThrowIf(_disposed, this);

            var reason = LastErrorOutput();
            if (attempt == 2)
            {
                throw new ScriptExecutionException(
                    HostScript,
                    $"CODESYS exited (code {exitCode?.ToString() ?? "unknown"}) while starting, twice in a row. No script ran. " +
                    (reason.Length > 0
                        ? $"CODESYS reported: {reason}"
                        : "Check Codesys:ExecutablePath and Codesys:Profile."),
                    exitCode,
                    stderr: OutputTail());
            }

            // No script ran yet, so starting again is safe.
            _logger.LogWarning(
                "CODESYS session {Key} exited (code {ExitCode}) while starting; starting it again. {Reason}", _key, exitCode, reason);
            await Task.Delay(RestartDelay, ct);
        }
    }

    private async Task<(Process Process, string ReadyPath)> StartProcessAsync(
        CodesysOptions options, string signature, string scriptsDirectory, string workDirectory)
    {
        var sessionsDirectory = Path.Combine(workDirectory, "sessions");
        _queueDirectory = Path.Combine(sessionsDirectory, _key);
        ResetQueueDirectory(_queueDirectory);

        // A new name per start, so a leftover file can never pass for this host's signal.
        var readyPath = Path.Combine(_queueDirectory, $"{Guid.NewGuid():N}.ready");
        var configPath = Path.Combine(sessionsDirectory, _key + ".json");
        var config = new
        {
            queueDirectory = _queueDirectory,
            readyPath,
            parentProcessId = Environment.ProcessId,
            pollIntervalMs = (int)PollInterval.TotalMilliseconds,
            idleShutdownSeconds = Math.Max(0, options.SessionIdleMinutes) * 60,
            keepTempFiles = options.KeepTempFiles,
        };
        await File.WriteAllTextAsync(configPath, JsonSerializer.Serialize(config), Utf8NoBom);

        var startInfo = new ProcessStartInfo
        {
            FileName = options.ExecutablePath,
            Arguments = PythonRunner.BuildCodesysArguments(options, Path.Combine(scriptsDirectory, HostScript), [configPath]),
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
            WorkingDirectory = scriptsDirectory,
        };

        _logger.LogInformation("Starting CODESYS session {Key}: {File} {Arguments}", _key, startInfo.FileName, startInfo.Arguments);

        var process = new Process { StartInfo = startInfo, EnableRaisingEvents = true };
        process.OutputDataReceived += (_, e) => OnOutput(e.Data, isError: false);
        process.ErrorDataReceived += (_, e) => OnOutput(e.Data, isError: true);
        process.Exited += (_, _) => _logger.LogInformation("CODESYS session {Key} process exited", _key);

        lock (_outputTail)
        {
            _outputTail.Clear();
            _errorTail.Clear();
        }

        try
        {
            process.Start();
        }
        catch (Exception ex)
        {
            process.Dispose();
            throw new ScriptExecutionException(
                HostScript,
                $"Failed to start '{startInfo.FileName}'. Check Codesys:ExecutablePath. {ex.Message}",
                inner: ex);
        }

        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        _process = process;
        _signature = signature;
        _startedAt = DateTimeOffset.UtcNow;
        _requestsServed = 0;

        return (process, readyPath);
    }

    /// <summary>Waits for the host's ready file. Returns false when CODESYS exited instead.</summary>
    private async Task<bool> WaitUntilReadyAsync(Process process, string readyPath, CodesysOptions options)
    {
        var stopwatch = Stopwatch.StartNew();
        var timeoutSeconds = Math.Max(1, options.SessionStartTimeoutSeconds);

        while (!File.Exists(readyPath))
        {
            if (ForceStopRequested)
            {
                _logger.LogWarning("CODESYS session {Key} is force-stopped while starting", _key);
                await DiscardProcessAsync(process);
                ThrowIfForceStoppedWhileStarting();
            }

            if (!IsRunning(process))
            {
                await DrainOutputAsync(process);
                return false;
            }

            if (stopwatch.Elapsed.TotalSeconds > timeoutSeconds)
            {
                _logger.LogWarning("CODESYS session {Key} was not ready after {Timeout}s; killing it", _key, timeoutSeconds);
                await DiscardProcessAsync(process);
                throw new ScriptExecutionException(
                    HostScript,
                    $"CODESYS was not ready {timeoutSeconds}s after it was started (Codesys:SessionStartTimeoutSeconds) and was " +
                    "terminated. No script ran; the next request starts it again.",
                    stderr: OutputTail());
            }

            await Task.Delay(PollInterval);
        }

        _logger.LogInformation("CODESYS session {Key} is ready after {Elapsed:0.0}s", _key, stopwatch.Elapsed.TotalSeconds);
        return true;
    }

    private void ThrowIfForceStoppedWhileStarting()
    {
        if (ForceStopRequested)
        {
            throw new ScriptExecutionException(
                HostScript,
                "The CODESYS session was force-stopped by the user while CODESYS was starting. No script ran.",
                stderr: OutputTail());
        }
    }

    // The process can be gone before its last output lines, which say why, have been read.
    private static async Task DrainOutputAsync(Process process)
    {
        try
        {
            using var grace = new CancellationTokenSource(TimeSpan.FromSeconds(2));
            await process.WaitForExitAsync(grace.Token);
        }
        catch (Exception ex) when (ex is OperationCanceledException or InvalidOperationException)
        {
            // Still held open by a child process, or disposed by a server shutdown.
        }
    }

    private async Task EnqueueAsync(string id, object request)
    {
        var temp = Path.Combine(_queueDirectory!, id + ".tmp");
        await File.WriteAllTextAsync(temp, JsonSerializer.Serialize(request), Utf8NoBom);
        File.Move(temp, Path.Combine(_queueDirectory!, id + ".req.json"));
    }

    private void OnOutput(string? line, bool isError)
    {
        if (line is null)
            return;

        lock (_outputTail)
        {
            _outputTail.Enqueue(line);
            while (_outputTail.Count > OutputTailLines)
                _outputTail.Dequeue();

            if (isError && !string.IsNullOrWhiteSpace(line))
            {
                _errorTail.Enqueue(line.Trim());
                while (_errorTail.Count > ErrorTailLines)
                    _errorTail.Dequeue();
            }
        }

        if (string.IsNullOrWhiteSpace(line))
            return;

        if (isError)
            _logger.LogWarning("[session {Key}:stderr] {Line}", _key, line);
        else
            _logger.LogInformation("[session {Key}] {Line}", _key, line);
    }

    private string OutputTail()
    {
        lock (_outputTail)
            return string.Join(Environment.NewLine, _outputTail);
    }

    /// <summary>The last lines CODESYS wrote to stderr, as one line for an error message.</summary>
    private string LastErrorOutput()
    {
        lock (_outputTail)
            return string.Join(' ', _errorTail);
    }

    private static bool TryWithdraw(string queuedPath, string requestPath)
    {
        try
        {
            // Atomic with respect to the host's own rename: exactly one of the two wins.
            File.Move(queuedPath, requestPath);
            return true;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private void ResetQueueDirectory(string directory)
    {
        Directory.CreateDirectory(directory);

        foreach (var stale in Directory.EnumerateFiles(directory))
            TryDelete(stale);
    }

    private void TryDelete(string path)
    {
        try
        {
            File.Delete(path);
        }
        catch (Exception ex)
        {
            _logger.LogDebug(ex, "Could not delete queue file {Path}", path);
        }
    }

    private static int? ExitCodeOf(Process process)
    {
        try
        {
            return process.ExitCode;
        }
        catch (InvalidOperationException)
        {
            return null;   // already disposed by a server shutdown
        }
    }

    private static bool IsRunning(Process? process)
    {
        try
        {
            return process is not null && !process.HasExited;
        }
        catch (InvalidOperationException)
        {
            return false;
        }
    }

    /// <summary>Kills a host that is of no use any more, so the next request starts a new one.</summary>
    private async Task DiscardProcessAsync(Process process)
    {
        await KillAsync(process);
        if (ReferenceEquals(_process, process))
            _process = null;
        process.Dispose();
    }

    // Waits for the process to be gone: until then it holds the project file locked.
    private async Task KillAsync(Process process)
    {
        try
        {
            if (!IsRunning(process))
                return;

            process.Kill(entireProcessTree: true);
            using var grace = new CancellationTokenSource(KillGracePeriod);
            await process.WaitForExitAsync(grace.Token);
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "Failed to kill the CODESYS session");
        }
    }
}
