using System.Collections.ObjectModel;
using Flow.App.Models;

namespace Flow.App.Services;

public sealed class ShortcutIndex
{
    private readonly ObservableCollection<Shortcut> _shortcuts = new();
    public ObservableCollection<Shortcut> Shortcuts => _shortcuts;

    public void Replace(IEnumerable<Shortcut> items)
    {
        _shortcuts.Clear();
        foreach (var s in items.OrderBy(s => s.Source).ThenBy(s => s.Name))
            _shortcuts.Add(s);
    }

    public IEnumerable<Shortcut> Search(string? query)
    {
        if (string.IsNullOrWhiteSpace(query)) return _shortcuts;
        var q = query.Trim();
        return _shortcuts.Where(s =>
            s.Name.Contains(q, StringComparison.OrdinalIgnoreCase) ||
            (s.Description?.Contains(q, StringComparison.OrdinalIgnoreCase) ?? false) ||
            s.Tags.Any(t => t.Contains(q, StringComparison.OrdinalIgnoreCase)));
    }
}
