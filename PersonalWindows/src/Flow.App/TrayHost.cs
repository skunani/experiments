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
    private PopupWindow? _popup;
    private ShortcutIndex? _index;
    private ShortcutWatcher? _watcher;
    private DispatcherQueue? _uiQueue;

    public void Initialize()
    {
        _uiQueue = DispatcherQueue.GetForCurrentThread();
        _index = new ShortcutIndex();

        Func<string, string, Task> notifier = (title, body) =>
        {
            _uiQueue.TryEnqueue(() =>
            {
                _tray?.ShowNotification(title: title, message: body, icon: NotificationIcon.Info);
            });
            return Task.CompletedTask;
        };

        var registry = ActionRegistry.CreateDefault(notifier);
        var runner = new ShortcutRunner(registry);

        var vm = new PopupViewModel(_index, runner);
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
        };
        _tray.LeftClickCommand = new RelayCommandSimple(ShowPopup);
        _tray.ContextMenuMode = ContextMenuMode.SecondWindow;
        _tray.ContextFlyout = BuildContextFlyout();
        _tray.ForceCreate();

        _hook = new MouseHook();
        _hook.MiddleClicked += OnMiddleClick;
        _hook.Install();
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
