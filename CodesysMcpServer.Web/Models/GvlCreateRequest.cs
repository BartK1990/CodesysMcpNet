using System.ComponentModel.DataAnnotations;

namespace CodesysMcpServer.Web.Models;

/// <summary>POST /gvl/create. Acts on the project configured via the settings page.</summary>
public sealed class GvlCreateRequest
{
    [Required(AllowEmptyStrings = false)]
    public string Name { get; set; } = string.Empty;

    /// <summary>Optional project-relative folder path.</summary>
    public string? ParentPath { get; set; }

    /// <summary>Optional initial variables.</summary>
    public List<VariableDefinition>? Variables { get; set; }

    /// <summary>
    /// Add {attribute 'qualified_only'} (default true): the variables must then be accessed as
    /// GvlName.Variable. Set false to access them by their plain name.
    /// </summary>
    public bool QualifiedOnly { get; set; } = true;
}

public sealed class VariableDefinition
{
    [Required(AllowEmptyStrings = false)]
    public string Name { get; set; } = string.Empty;

    [Required(AllowEmptyStrings = false)]
    public string Type { get; set; } = string.Empty;

    /// <summary>Optional initial value, e.g. "0" or "TRUE".</summary>
    public string? InitialValue { get; set; }

    /// <summary>Optional trailing comment.</summary>
    public string? Comment { get; set; }
}
