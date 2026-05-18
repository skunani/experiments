namespace Flow.Core.Manifest;

public static class ManifestLoader
{
    public static IEnumerable<ShortcutManifest> LoadAll(string folder)
    {
        if (!Directory.Exists(folder)) yield break;

        foreach (var file in Directory.EnumerateFiles(folder, "*.flow.yaml", SearchOption.AllDirectories))
        {
            ShortcutManifest? manifest = null;
            try
            {
                manifest = ShortcutManifest.FromYaml(File.ReadAllText(file));
            }
            catch
            {
                // TODO: Surface manifest validation errors via a diagnostics channel.
            }
            if (manifest is not null) yield return manifest;
        }
    }
}
