using System.ComponentModel;
using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

/// <summary>POST /plc/log. Reads a PLC logger over the online connection.</summary>
public sealed class PlcLogRequest
{
    [Description("Optional logger name; default the PLC log (the device's Log page). The response lists the PLC's loggers.")]
    public string? Logger { get; set; }

    [Range(1, 5000)]
    [Description("Most entries to return, newest last (default 100, max 5000).")]
    public int? MaxEntries { get; set; }

    [RegularExpression("^(info|warning|error|exception)$", ErrorMessage = "minSeverity must be info, warning, error or exception.")]
    [Description("Optional lowest severity to return: info, warning, error or exception.")]
    public string? MinSeverity { get; set; }

    [Description("Optional text (case-insensitive) the entry text or component must contain.")]
    public string? Contains { get; set; }

    [Description("Map entries that report a code address (an exception's area and offset) to the POU and source line (default true).")]
    public bool MapExceptions { get; set; } = true;

    [Range(5, 600)]
    [Description("Optional timeout in seconds for connecting and reading (default 30).")]
    public int? TimeoutSeconds { get; set; }

    [Description("Optional application name. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /code-position. Maps a code address (exception area/offset) to source.</summary>
public sealed class CodePositionRequest
{
    [Description("Memory area of the code address, as the PLC reports it (e.g. 3). Decimal, 0x.. or 16#.. text.")]
    public string? Area { get; set; }

    [Description("Offset of the code address in that area, as the PLC reports it (e.g. 0x4D60C). Decimal, 0x.. or 16#.. text.")]
    public string? Offset { get; set; }

    [Description("Instead of area and offset: a text that contains them, e.g. a PLC log line ('... Area: 3, Offset: 0x4D60C').")]
    public string? Text { get; set; }

    [Description("Optional application name. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /libraries/types. Types of referenced libraries, compiled ones included.</summary>
public sealed class LibraryTypesRequest
{
    [Description("Optional library: its title (\"DNP3\"), title and version, or the full \"title, version (company)\" text.")]
    public string? Library { get; set; }

    [Description("Optional type name (\"AnalogInput\" or \"DNP3.AnalogInput\"): returns that type's members instead of the list.")]
    public string? Type { get; set; }

    [Description("Optional filter on type names for the list: a wildcard (\"*Input*\") or a substring.")]
    public string? Filter { get; set; }

    [Range(0, int.MaxValue)]
    [Description("List paging: index of the first type (use the previous nextOffset).")]
    public int? Offset { get; set; }

    [Range(1, 2000)]
    [Description("List paging: most types per call (default 200, max 2000).")]
    public int? MaxTypes { get; set; }

    [Description("Optional application name whose library references are used. Defaults to the active application.")]
    public string? Application { get; set; }
}

/// <summary>POST /dnp3/points. Lists DNP3 outstations and point arrays.</summary>
public sealed class Dnp3PointsRequest
{
    [Description("Optional POU, GVL or DUT (name or path) to look in. Default: every object whose declaration mentions DNP3.")]
    public string? Object { get; set; }

    [Description("Optional point array variable (e.g. \"anlgIns\") to list alone.")]
    public string? Variable { get; set; }

    [Description("Include each point's fields (default true). False lists only the arrays, groups, data models and outstations.")]
    public bool IncludePoints { get; set; } = true;
}

/// <summary>A DNP3 point, by its point number (the Number field) or its array index.</summary>
public class Dnp3PointSelector
{
    [Description("The point's DNP3 point number (its Number field).")]
    public int? Number { get; set; }

    [Description("Instead of number: the point's array index.")]
    public int? Index { get; set; }
}

/// <summary>Changes to one DNP3 point.</summary>
public sealed class Dnp3PointChange : Dnp3PointSelector
{
    [Description("Fields to set or add, name -> ST expression, e.g. {\"Description\": \"'Pump 1'\", \"EventClass\": \"DNP3.Constants.TMWDEFS_CLASS_MASK_TWO\"}.")]
    public Dictionary<string, string>? Fields { get; set; }

    [Description("Field names to remove from the point's initializer (they fall back to the type's default).")]
    public List<string>? RemoveFields { get; set; }
}

/// <summary>A new DNP3 point.</summary>
public sealed class Dnp3PointAddition
{
    [Required]
    [Description("The point's fields, name -> ST expression, e.g. {\"Description\": \"'Pump 1 running'\", \"Number\": \"12\", \"pValue\": \"ADR(GVL.xPump1)\"}. Without Number the next free number is used. library_types with the point type lists the fields.")]
    public Dictionary<string, string> Fields { get; set; } = new();
}

/// <summary>POST /dnp3/points/update. Adds, changes or removes points of one DNP3 point array.</summary>
public sealed class Dnp3PointUpdateRequest
{
    [Required(AllowEmptyStrings = false)]
    [Description("The point array variable, e.g. \"anlgIns\" (as dnp3_points lists it).")]
    public string Variable { get; set; } = "";

    [Description("Optional POU, GVL or DUT (name or path) that declares the array; needed only when the name is declared in several objects.")]
    public string? Object { get; set; }

    [Description("Points to append.")]
    public List<Dnp3PointAddition>? Add { get; set; }

    [Description("Points to change, each selected by number or index.")]
    public List<Dnp3PointChange>? Update { get; set; }

    [Description("Points to remove, each selected by number or index.")]
    public List<Dnp3PointSelector>? Remove { get; set; }
}
