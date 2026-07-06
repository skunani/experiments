using Flow.App.Hooks;
using Microsoft.UI;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Text;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Graphics;
using Windows.UI;
using WinRT.Interop;

namespace Flow.App.Views;

/// <summary>
/// A lightweight, code-only in-app toast. Reliable for unpackaged apps where the OS
/// notification stack (Windows App SDK AppNotifications / Shell_NotifyIcon balloons)
/// requires package identity that this app does not have. Appears bottom-right, never
/// steals focus, and auto-dismisses.
/// </summary>
public sealed class ToastWindow : Window
{
    private const int WindowWidth = 360;
    private const int WindowHeight = 108;
    private const int MarginPx = 12;

    private readonly AppWindow _appWindow;
    private readonly OverlappedPresenter _presenter;
    private readonly IntPtr _hwnd;
    private readonly TextBlock _titleBlock;
    private readonly TextBlock _bodyBlock;
    private readonly DispatcherQueue _queue;
    private readonly DispatcherQueueTimer _dismissTimer;

    public ToastWindow()
    {
        _queue = DispatcherQueue.GetForCurrentThread();

        _titleBlock = new TextBlock
        {
            FontWeight = FontWeights.SemiBold,
            FontSize = 14,
            TextWrapping = TextWrapping.Wrap,
            MaxLines = 1,
            TextTrimming = TextTrimming.CharacterEllipsis,
            Foreground = new SolidColorBrush(Colors.White),
        };
        _bodyBlock = new TextBlock
        {
            FontSize = 12,
            TextWrapping = TextWrapping.Wrap,
            MaxLines = 3,
            TextTrimming = TextTrimming.CharacterEllipsis,
            Margin = new Thickness(0, 4, 0, 0),
            Foreground = new SolidColorBrush(Color.FromArgb(0xCC, 0xFF, 0xFF, 0xFF)),
        };

        var stack = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
        stack.Children.Add(_titleBlock);
        stack.Children.Add(_bodyBlock);

        var border = new Border
        {
            Background = new SolidColorBrush(Color.FromArgb(0xFF, 0x25, 0x25, 0x25)),
            BorderBrush = new SolidColorBrush(Color.FromArgb(0x33, 0xFF, 0xFF, 0xFF)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(16, 12, 16, 12),
            Child = stack,
        };

        this.Content = border;
        this.SystemBackdrop = new MicaBackdrop();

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

        _dismissTimer = _queue.CreateTimer();
        _dismissTimer.IsRepeating = false;
        _dismissTimer.Tick += (_, _) => _appWindow.Hide();

        _appWindow.Hide();
    }

    /// <summary>Shows (or refreshes) the toast with the given text. Thread-safe.</summary>
    public void Show(string title, string body, TimeSpan? duration = null)
    {
        _queue.TryEnqueue(() =>
        {
            _titleBlock.Text = title;
            _bodyBlock.Text = body;

            var area = DisplayArea.GetFromWindowId(
                Win32Interop.GetWindowIdFromWindow(_hwnd), DisplayAreaFallback.Primary);
            var work = area.WorkArea;
            var x = work.X + work.Width - WindowWidth - MarginPx;
            var y = work.Y + work.Height - WindowHeight - MarginPx;
            _appWindow.Move(new PointInt32(x, y));

            _appWindow.Show(activateWindow: true);
            this.Activate();

            _dismissTimer.Interval = duration ?? TimeSpan.FromSeconds(4);
            _dismissTimer.Start();
        });
    }
}
