using Flow.Core.Manifest;

namespace Flow.App.Models;

public sealed class Shortcut
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public string? Description { get; init; }
    public string? Hotkey { get; init; }
    public List<string> Tags { get; init; } = new();
    public string? SourcePath { get; init; }
    public ShortcutSource Source { get; init; } = ShortcutSource.Local;
    public ShortcutManifest Manifest { get; init; } = new();

    public string DisplaySubtitle =>
        $"{Manifest.Steps.Count} step{(Manifest.Steps.Count == 1 ? "" : "s")} · " +
        (string.IsNullOrEmpty(Hotkey) ? Source.ToString() : Hotkey + " · " + Source);

    public static Shortcut FromManifest(ShortcutManifest manifest, string? path, ShortcutSource source)
        => new()
        {
            Id = string.IsNullOrWhiteSpace(manifest.Id) ? Guid.NewGuid().ToString("N") : manifest.Id,
            Name = string.IsNullOrWhiteSpace(manifest.Name) ? "(unnamed)" : manifest.Name,
            Description = manifest.Description,
            Hotkey = manifest.Hotkey,
            Tags = manifest.Tags,
            SourcePath = path,
            Source = source,
            Manifest = manifest,
        };
}

public enum ShortcutSource
{
    Builtin,
    Local,
    Team,
    Marketplace,
}
