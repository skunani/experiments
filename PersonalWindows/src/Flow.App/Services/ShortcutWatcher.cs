using System.IO;
using Flow.App.Models;
using Flow.Core.Manifest;
using Microsoft.UI.Dispatching;

namespace Flow.App.Services;

/// <summary>
/// Watches one or more folders for *.flow.yaml manifests and re-indexes them.
/// Marshals updates back to the UI thread via the captured DispatcherQueue.
/// </summary>
public sealed class ShortcutWatcher : IDisposable
{
    private readonly ShortcutIndex _index;
    private readonly DispatcherQueue _uiQueue;
    private readonly List<(string Path, ShortcutSource Source)> _sources = new();
    private readonly List<FileSystemWatcher> _watchers = new();
    private readonly System.Threading.Timer _debounce;
    private readonly object _lock = new();

    public ShortcutWatcher(ShortcutIndex index, DispatcherQueue uiQueue)
    {
        _index = index;
        _uiQueue = uiQueue;
        _debounce = new System.Threading.Timer(_ => Refresh(), null, Timeout.Infinite, Timeout.Infinite);
    }

    public void AddSource(string folder, ShortcutSource source)
    {
        Directory.CreateDirectory(folder);
        _sources.Add((folder, source));
        var w = new FileSystemWatcher(folder, "*.flow.yaml")
        {
            IncludeSubdirectories = true,
            EnableRaisingEvents = true,
            NotifyFilter = NotifyFilters.FileName | NotifyFilters.LastWrite | NotifyFilters.CreationTime
        };
        w.Created += (_, _) => Schedule();
        w.Changed += (_, _) => Schedule();
        w.Deleted += (_, _) => Schedule();
        w.Renamed += (_, _) => Schedule();
        _watchers.Add(w);
    }

    public void Refresh()
    {
        lock (_lock)
        {
            var items = new List<Shortcut>();
            foreach (var (path, source) in _sources)
                foreach (var m in ManifestLoader.LoadAll(path))
                    items.Add(Shortcut.FromManifest(m, path, source));

            _uiQueue.TryEnqueue(() => _index.Replace(items));
        }
    }

    private void Schedule() => _debounce.Change(150, Timeout.Infinite);

    public void Dispose()
    {
        foreach (var w in _watchers) w.Dispose();
        _debounce.Dispose();
    }
}
