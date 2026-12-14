using System.ComponentModel;
using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

/// <summary>POST /tasks/update. Creates, changes or deletes one task.</summary>
public sealed class TaskUpdateRequest
{
    [Required(AllowEmptyStrings = false)]
    [Description("Task name, as task_config lists it.")]
    public string Task { get; set; } = string.Empty;

    [Description("Create the task when it does not exist.")]
    public bool Create { get; set; }

    [Description("Delete the task (the POUs it calls are kept). Cannot be combined with other changes.")]
    public bool Delete { get; set; }

    [RegularExpression("^(?i)(cyclic|freewheeling|event|external|status)$",
        ErrorMessage = "kind must be cyclic, freewheeling, event, external or status.")]
    [Description("Optional task kind: cyclic, freewheeling, event, external or status.")]
    public string? Kind { get; set; }

    [Description("Optional priority (0 is the highest; the range depends on the target, usually 0-31).")]
    public int? Priority { get; set; }

    [Description("Optional interval of a cyclic task, e.g. \"t#20ms\", or a number with intervalUnit.")]
    public string? Interval { get; set; }

    [Description("Optional unit for a plain-number interval: ms, us.")]
    public string? IntervalUnit { get; set; }

    [Description("Event task: the BOOL variable whose rising edge starts the task.")]
    public string? Event { get; set; }

    [Description("External event task: the external event's name.")]
    public string? ExternalEvent { get; set; }

    [Description("Optional watchdog settings.")]
    public TaskWatchdog? Watchdog { get; set; }

    [Description("Replace the task's POU calls with this list, in call order. An empty list removes every call (the task then runs nothing).")]
    public List<string>? Pous { get; set; }

    [Description("POUs to append to the task's calls.")]
    public List<string>? AddPous { get; set; }

    [Description("POUs to remove from the task's calls (the POUs themselves are kept).")]
    public List<string>? RemovePous { get; set; }

    [Description("Allow addPous to add a POU the task already calls (it then runs twice per cycle).")]
    public bool AllowDuplicates { get; set; }

    [Description("Optional application whose Task Configuration to change. Needed only when the project has several.")]
    public string? Application { get; set; }
}

public sealed class TaskWatchdog
{
    public bool? Enabled { get; set; }

    [Description("Watchdog time, e.g. \"t#100ms\" or a number with timeUnit.")]
    public string? Time { get; set; }

    public string? TimeUnit { get; set; }

    [Description("How many consecutive overruns trigger the watchdog.")]
    public string? Sensitivity { get; set; }
}

/// <summary>POST /variables/update. Edits single variables of a POU or GVL declaration.</summary>
public sealed class VariablesUpdateRequest
{
    [Required(AllowEmptyStrings = false)]
    [Description("GVL or POU name or path; \"Parent.Member\" for a method, action or property.")]
    public string Name { get; set; } = string.Empty;

    [Description("Variables to add. Each goes at the end of the first block of its kind with matching qualifiers; a new block is appended when there is none.")]
    public List<VariableAddition>? Add { get; set; }

    [Description("Variables to change: name plus the parts to change (type, initialValue, comment); omitted parts are kept, \"\" clears initialValue or comment.")]
    public List<VariableChange>? Update { get; set; }

    [Description("Names of variables to remove, with their line and its comment.")]
    public List<string>? Remove { get; set; }
}

public sealed class VariableAddition
{
    [Required(AllowEmptyStrings = false)]
    public string Name { get; set; } = string.Empty;

    [Required(AllowEmptyStrings = false)]
    public string Type { get; set; } = string.Empty;

    public string? InitialValue { get; set; }

    public string? Comment { get; set; }

    [Description("Block keyword: VAR (default for POUs), VAR_INPUT, VAR_OUTPUT, VAR_IN_OUT, VAR_TEMP, VAR_STAT, VAR_INST, VAR_GLOBAL (default for GVLs).")]
    public string? Block { get; set; }

    [Description("Optional block qualifiers: CONSTANT, RETAIN, PERSISTENT (e.g. \"RETAIN\", \"PERSISTENT RETAIN\").")]
    public string? Qualifiers { get; set; }
}

public sealed class VariableChange
{
    [Required(AllowEmptyStrings = false)]
    public string Name { get; set; } = string.Empty;

    public string? Type { get; set; }

    public string? InitialValue { get; set; }

    public string? Comment { get; set; }
}

/// <summary>POST /build-properties. Reads or sets build properties of an object or the project.</summary>
public sealed class BuildPropertiesRequest
{
    [Required(AllowEmptyStrings = false)]
    [Description("\"project\" for the project compiler defines (Project Settings > Compile options), or the name or path of an object as structure lists it: the application, a POU, GVL, folder, ...")]
    public string Target { get; set; } = string.Empty;

    [Description("Optional compiler defines, comma-separated (e.g. \"DNP3_LogErrors\"); \"\" clears them. Replaces the current list.")]
    public string? CompilerDefines { get; set; }

    [Description("Optional: exclude the object (and, for a folder, everything below it) from the build.")]
    public bool? ExcludeFromBuild { get; set; }

    [Description("Optional: the object is provided by the runtime (External).")]
    public bool? External { get; set; }

    [Description("Optional: always link the object, even when nothing calls it.")]
    public bool? LinkAlways { get; set; }

    [Description("Optional: enable system calls.")]
    public bool? EnableSystemCall { get; set; }

    public Dictionary<string, object> Changes()
    {
        var changes = new Dictionary<string, object>();
        if (CompilerDefines is not null) changes["compilerDefines"] = CompilerDefines.Trim();
        if (ExcludeFromBuild is not null) changes["excludeFromBuild"] = ExcludeFromBuild.Value;
        if (External is not null) changes["external"] = External.Value;
        if (LinkAlways is not null) changes["linkAlways"] = LinkAlways.Value;
        if (EnableSystemCall is not null) changes["enableSystemCall"] = EnableSystemCall.Value;
        return changes;
    }
}

/// <summary>POST /project/copy. Copies the project file within its folder.</summary>
public sealed class ProjectCopyRequest
{
    [Required(AllowEmptyStrings = false)]
    [Description("File name of the copy, without folder (it is written next to the project), e.g. \"MyProject_test\" or \"MyProject_test.project\".")]
    public string FileName { get; set; } = string.Empty;

    [Description("Replace an existing file of that name.")]
    public bool Overwrite { get; set; }
}
