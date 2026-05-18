using YamlDotNet.Serialization;
using YamlDotNet.Serialization.NamingConventions;

namespace Flow.Core.Manifest;

/// <summary>
/// Declarative shortcut manifest. Loaded from a .flow.yaml file.
/// Schema version: flow.shortcut/v1
/// </summary>
public sealed class ShortcutManifest
{
    public string Schema { get; set; } = "flow.shortcut/v1";
    public string Id { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string? Description { get; set; }
    public string? Icon { get; set; }
    public string Version { get; set; } = "1.0.0";
    public string? Hotkey { get; set; }
    public List<string> Tags { get; set; } = new();
    public AuthorInfo? Author { get; set; }
    public List<string> Permissions { get; set; } = new();
    public List<ParameterDefinition> Parameters { get; set; } = new();
    public List<StepDefinition> Steps { get; set; } = new();

    public static ShortcutManifest FromYaml(string yaml)
    {
        var deserializer = new DeserializerBuilder()
            .WithNamingConvention(CamelCaseNamingConvention.Instance)
            .IgnoreUnmatchedProperties()
            .Build();
        return deserializer.Deserialize<ShortcutManifest>(yaml)
            ?? throw new InvalidOperationException("Manifest deserialized to null.");
    }

    public string ToYaml()
    {
        var serializer = new SerializerBuilder()
            .WithNamingConvention(CamelCaseNamingConvention.Instance)
            .Build();
        return serializer.Serialize(this);
    }
}

public sealed class AuthorInfo
{
    public string? Name { get; set; }
    public string? Signature { get; set; }
}

public sealed class ParameterDefinition
{
    public string Name { get; set; } = string.Empty;
    public string Type { get; set; } = "text";
    public string? Source { get; set; }
    public object? Default { get; set; }
}

public sealed class StepDefinition
{
    public string? Id { get; set; }
    public string Action { get; set; } = string.Empty;
    public Dictionary<string, object?> Inputs { get; set; } = new();
    public List<string> Outputs { get; set; } = new();
}
