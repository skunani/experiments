using System.IO;
using Flow.App.Hooks;
using Flow.App.Models;
using Flow.App.Services;
using Flow.App.ViewModels;
using Flow.App.Views;
using Flow.Core.Actions;
using H.NotifyIcon;
using H.NotifyIcon.Core;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Flow.App;

/// <summary>
/// Owns the tray icon, the global mouse hook, the shortcut index/watcher,
/// and the singleton popup window. Lifetime: process.
/// </summary>
public sealed class TrayHost : IDisposable
{
    private TaskbarIcon? _tray;
    private MouseHook? _hook;
    private HotkeyManager? _hotkeys;
    private readonly Dictionary<int, Shortcut> _hotkeyMap = new();
    private PopupWindow? _popup;
    private ShortcutIndex? _index;
    private ShortcutRunner? _runner;
    private ShortcutWatcher? _watcher;
    private DispatcherQueue? _uiQueue;
    private ToastWindow? _toast;

    public void Initialize()
    {
        _uiQueue = DispatcherQueue.GetForCurrentThread();
        _index = new ShortcutIndex();
        _toast = new ToastWindow();

        Func<string, string, Task> notifier = (title, body) =>
        {
            ShowNotification(title, body);
            return Task.CompletedTask;
        };

        var registry = ActionRegistry.CreateDefault(notifier);
        _runner = new ShortcutRunner(registry);

        var vm = new PopupViewModel(_index, _runner);
        _popup = new PopupWindow(vm);

        _watcher = new ShortcutWatcher(_index, _uiQueue);

        var localFolder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Flow", "Shortcuts");
        var bundledFolder = Path.Combine(AppContext.BaseDirectory, "Shortcuts");

        _watcher.AddSource(bundledFolder, ShortcutSource.Builtin);
        _watcher.AddSource(localFolder, ShortcutSource.Local);
        _watcher.Refresh();

        _tray = new TaskbarIcon
        {
            ToolTipText = "Flow — middle-click anywhere to open",
            Icon = LoadTrayIcon(),
        };
        _tray.LeftClickCommand = new RelayCommandSimple(ShowPopup);
        _tray.ContextMenuMode = ContextMenuMode.SecondWindow;
        _tray.ContextFlyout = BuildContextFlyout();
        _tray.ForceCreate();

        _hook = new MouseHook();
        _hook.MiddleClicked += OnMiddleClick;
        _hook.Install();

        // Global keyboard hotkeys: register whatever the index currently exposes, and
        // re-register whenever the shortcut set changes (watcher refresh, edits, etc.).
        _hotkeys = new HotkeyManager();
        _hotkeys.Logger = Log;
        _hotkeys.HotkeyPressed += OnHotkeyPressed;
        _hotkeys.Start();
        _index.Shortcuts.CollectionChanged += (_, _) => RegisterHotkeys();
        RegisterHotkeys();
    }

    private void RegisterHotkeys()
    {
        if (_hotkeys is null || _index is null) return;

        _hotkeyMap.Clear();
        var registrations = new List<(int Id, uint Modifiers, uint VirtualKey)>();
        var nextId = 1;

        foreach (var shortcut in _index.Shortcuts)
        {
            if (!HotkeyParser.TryParse(shortcut.Hotkey, out var mods, out var vk))
                continue;

            var id = nextId++;
            _hotkeyMap[id] = shortcut;
            registrations.Add((id, mods, vk));
        }

        _hotkeys.SetHotkeys(registrations);
    }

    private void OnHotkeyPressed(int id)
    {
        // Raised on the hotkey message-loop thread; marshal onto the UI thread to run.
        _uiQueue?.TryEnqueue(async () =>
        {
            if (_runner is null || !_hotkeyMap.TryGetValue(id, out var shortcut))
                return;

            await _runner.RunAsync(shortcut);
        });
    }

    private void ShowNotification(string title, string body)
    {
        try
        {
            _toast?.Show(title, body);
        }
        catch (Exception ex) { Log($"toast failed: {ex}"); }
    }

    private static System.Drawing.Icon LoadTrayIcon()
    {
        try
        {
            var exe = Environment.ProcessPath ?? System.Reflection.Assembly.GetEntryAssembly()?.Location;
            if (!string.IsNullOrEmpty(exe))
            {
                var icon = System.Drawing.Icon.ExtractAssociatedIcon(exe);
                if (icon is not null) return icon;
            }
        }
        catch (Exception ex) { Log($"LoadTrayIcon failed: {ex.Message}"); }

        return System.Drawing.SystemIcons.Application;
    }

    private static readonly string LogPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Flow", "flow.log");

    private static void Log(string message)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(LogPath)!);
            File.AppendAllText(LogPath, $"{DateTime.Now:HH:mm:ss.fff}  {message}{Environment.NewLine}");
        }
        catch { /* logging must never throw */ }
    }

    private MenuFlyout BuildContextFlyout()
    {
        var flyout = new MenuFlyout();

        var open = new MenuFlyoutItem { Text = "Open Flow" };
        open.Click += (_, _) => ShowPopup();

        var refresh = new MenuFlyoutItem { Text = "Refresh shortcuts" };
        refresh.Click += (_, _) => _watcher?.Refresh();

        var folder = new MenuFlyoutItem { Text = "Open shortcuts folder" };
        folder.Click += (_, _) =>
        {
            var path = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Flow", "Shortcuts");
            Directory.CreateDirectory(path);
            System.Diagnostics.Process.Start(
                new System.Diagnostics.ProcessStartInfo(path) { UseShellExecute = true });
        };

        var exit = new MenuFlyoutItem { Text = "Exit" };
        exit.Click += (_, _) =>
        {
            Dispose();
            Application.Current.Exit();
        };

        flyout.Items.Add(open);
        flyout.Items.Add(refresh);
        flyout.Items.Add(folder);
        flyout.Items.Add(new MenuFlyoutSeparator());
        flyout.Items.Add(exit);
        return flyout;
    }

    private void OnMiddleClick(int x, int y)
    {
        _uiQueue?.TryEnqueue(ShowPopup);
    }

    private void ShowPopup()
    {
        if (_popup is null) return;
        if (_popup.IsVisible) { _popup.HideWindow(); return; }
        _popup.ShowAtCursor();
    }

    public void Dispose()
    {
        _hook?.Dispose();
        _hotkeys?.Dispose();
        _tray?.Dispose();
        _watcher?.Dispose();
    }
}

/// <summary>Minimal ICommand implementation for tray button binding.</summary>
internal sealed class RelayCommandSimple : System.Windows.Input.ICommand
{
    private readonly Action _action;
    public RelayCommandSimple(Action action) => _action = action;
    public bool CanExecute(object? parameter) => true;
    public void Execute(object? parameter) => _action();
#pragma warning disable CS0067
    public event EventHandler? CanExecuteChanged;
#pragma warning restore CS0067
}
