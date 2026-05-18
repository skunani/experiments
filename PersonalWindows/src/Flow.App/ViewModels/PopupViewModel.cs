using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Flow.App.Models;
using Flow.App.Services;

namespace Flow.App.ViewModels;

public partial class PopupViewModel : ObservableObject
{
    private readonly ShortcutIndex _index;
    private readonly ShortcutRunner _runner;

    public ObservableCollection<Shortcut> Filtered { get; } = new();

    [ObservableProperty]
    private string _query = string.Empty;

    [ObservableProperty]
    private Shortcut? _selected;

    [ObservableProperty]
    private string? _statusMessage;

    public PopupViewModel(ShortcutIndex index, ShortcutRunner runner)
    {
        _index = index;
        _runner = runner;
        _index.Shortcuts.CollectionChanged += (_, _) => ApplyFilter();
        ApplyFilter();
    }

    partial void OnQueryChanged(string value) => ApplyFilter();

    private void ApplyFilter()
    {
        Filtered.Clear();
        foreach (var s in _index.Search(Query))
            Filtered.Add(s);
        Selected = Filtered.FirstOrDefault();
    }

    [RelayCommand]
    public async Task RunAsync(Shortcut? shortcut)
    {
        var s = shortcut ?? Selected;
        if (s is null) return;

        StatusMessage = $"Running {s.Name}…";
        var ok = await _runner.RunAsync(s);
        StatusMessage = ok ? $"✓ {s.Name}" : $"✗ {s.Name} failed";
    }

    [RelayCommand]
    public void MoveSelection(int delta)
    {
        if (Filtered.Count == 0) return;
        var idx = Selected is null ? 0 : Filtered.IndexOf(Selected);
        idx = Math.Clamp(idx + delta, 0, Filtered.Count - 1);
        Selected = Filtered[idx];
    }
}
