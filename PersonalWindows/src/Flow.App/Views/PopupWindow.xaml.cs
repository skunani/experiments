using Flow.App.Hooks;
using Flow.App.ViewModels;
using Microsoft.UI;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Windows.Graphics;
using Windows.System;
using WinRT.Interop;

namespace Flow.App.Views;

public sealed partial class PopupWindow : Window
{
    private const int WindowWidth = 480;
    private const int WindowHeight = 560;

    private readonly PopupViewModel _vm;
    private readonly AppWindow _appWindow;
    private readonly OverlappedPresenter _presenter;
    private readonly IntPtr _hwnd;

    public PopupWindow(PopupViewModel vm)
    {
        this.InitializeComponent();
        _vm = vm;
        RootGrid.DataContext = _vm;

        _hwnd = WindowNative.GetWindowHandle(this);
        var windowId = Win32Interop.GetWindowIdFromWindow(_hwnd);
        _appWindow = AppWindow.GetFromWindowId(windowId);
        _appWindow.IsShownInSwitchers = false;

        _presenter = (OverlappedPresenter)_appWindow.Presenter;
        _presenter.SetBorderAndTitleBar(false, false);
        _presenter.IsAlwaysOnTop = true;
        _presenter.IsResizable = false;
        _presenter.IsMaximizable = false;
        _presenter.IsMinimizable = false;

        _appWindow.Resize(new SizeInt32(WindowWidth, WindowHeight));
        Win32.EnableToolWindowStyle(_hwnd);

        this.SystemBackdrop = new MicaBackdrop();
        this.Activated += OnActivated;
        RootGrid.KeyDown += OnRootKeyDown;

        // hidden until middle-click
        _appWindow.Hide();
    }

    public void ShowAtCursor()
    {
        if (!Win32.GetCursorPos(out var pt))
        {
            _appWindow.Show();
            this.Activate();
            return;
        }

        var area = DisplayArea.GetFromPoint(new PointInt32(pt.X, pt.Y), DisplayAreaFallback.Nearest);
        var work = area.WorkArea;

        var x = Math.Min(pt.X, work.X + work.Width - WindowWidth);
        var y = Math.Min(pt.Y, work.Y + work.Height - WindowHeight);
        x = Math.Max(x, work.X);
        y = Math.Max(y, work.Y);

        _appWindow.Move(new PointInt32(x, y));
        _appWindow.Show(activateWindow: true);
        this.Activate();

        SearchBox.Focus(FocusState.Programmatic);
        SearchBox.SelectAll();
    }

    public void HideWindow() => _appWindow.Hide();
    public bool IsVisible => _appWindow.IsVisible;

    private void OnActivated(object sender, WindowActivatedEventArgs args)
    {
        if (args.WindowActivationState == WindowActivationState.Deactivated)
            HideWindow();
    }

    private async void OnRootKeyDown(object sender, KeyRoutedEventArgs e)
    {
        switch (e.Key)
        {
            case VirtualKey.Escape:
                HideWindow();
                e.Handled = true;
                break;
            case VirtualKey.Down:
                _vm.MoveSelectionCommand.Execute(1);
                e.Handled = true;
                break;
            case VirtualKey.Up:
                _vm.MoveSelectionCommand.Execute(-1);
                e.Handled = true;
                break;
            case VirtualKey.Enter:
                if (_vm.Selected is not null)
                {
                    HideWindow();
                    await _vm.RunAsync(_vm.Selected);
                }
                e.Handled = true;
                break;
        }
    }

    private async void OnListDoubleTapped(object sender, Microsoft.UI.Xaml.Input.DoubleTappedRoutedEventArgs e)
    {
        if (_vm.Selected is null) return;
        HideWindow();
        await _vm.RunAsync(_vm.Selected);
    }
}
