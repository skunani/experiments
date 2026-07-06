using System.Runtime.InteropServices;

namespace Flow.App.Hooks;

/// <summary>
/// Registers system-wide keyboard hotkeys and raises <see cref="HotkeyPressed"/> when one fires.
/// A dedicated background thread owns the registrations and runs the message loop; since the
/// hotkeys are registered with a NULL window handle, WM_HOTKEY is posted directly to that
/// thread's message queue. Callers are responsible for marshaling onto the UI thread.
/// </summary>
public sealed class HotkeyManager : IDisposable
{
    private readonly object _lock = new();
    private readonly List<(int Id, uint Modifiers, uint VirtualKey)> _desired = new();
    private readonly ManualResetEventSlim _ready = new(false);
    private Thread? _thread;
    private uint _threadId;
    private bool _disposed;

    /// <summary>Raised (on the hotkey thread) with the id supplied to <see cref="SetHotkeys"/>.</summary>
    public event Action<int>? HotkeyPressed;

    /// <summary>Optional diagnostic sink invoked with human-readable status messages.</summary>
    public Action<string>? Logger { get; set; }

    public void Start()
    {
        if (_thread is not null) return;

        _thread = new Thread(RunMessageLoop)
        {
            IsBackground = true,
            Name = "Flow.HotkeyManager",
        };
        _thread.SetApartmentState(ApartmentState.STA);
        _thread.Start();
    }

    /// <summary>
    /// Replaces the full set of registered hotkeys. Safe to call at any time (e.g. after the
    /// shortcut index is refreshed). Silently skips entries that fail to register (for example
    /// when another application already owns the combination).
    /// </summary>
    public void SetHotkeys(IEnumerable<(int Id, uint Modifiers, uint VirtualKey)> hotkeys)
    {
        lock (_lock)
        {
            _desired.Clear();
            _desired.AddRange(hotkeys);
        }

        if (_ready.IsSet && _threadId != 0)
            Win32.PostThreadMessage(_threadId, Win32.WM_APP, IntPtr.Zero, IntPtr.Zero);
    }

    private void RunMessageLoop()
    {
        _threadId = Win32.GetCurrentThreadId();

        // Force the OS to create this thread's message queue so PostThreadMessage from other
        // threads is not lost, then signal that we are ready to receive registration requests.
        Win32.PeekMessage(out _, IntPtr.Zero, Win32.WM_APP, Win32.WM_APP, 0 /* PM_NOREMOVE */);
        _ready.Set();
        ApplyRegistrations();

        while (!_disposed)
        {
            var ret = Win32.GetMessage(out var msg, IntPtr.Zero, 0, 0);
            if (ret <= 0) // 0 = WM_QUIT, -1 = error
                break;

            if (msg.message == Win32.WM_HOTKEY)
            {
                var id = msg.wParam.ToInt32();
                try { HotkeyPressed?.Invoke(id); }
                catch { /* never let a handler tear down the message loop */ }
            }
            else if (msg.message == Win32.WM_APP)
            {
                ApplyRegistrations();
            }
        }

        UnregisterAll();
    }

    private readonly HashSet<int> _registered = new();

    private void ApplyRegistrations()
    {
        UnregisterAll();

        List<(int Id, uint Modifiers, uint VirtualKey)> snapshot;
        lock (_lock)
            snapshot = new List<(int, uint, uint)>(_desired);

        foreach (var (id, mods, vk) in snapshot)
        {
            if (Win32.RegisterHotKey(IntPtr.Zero, id, mods, vk))
            {
                _registered.Add(id);
                Logger?.Invoke($"RegisterHotKey OK id={id} mods=0x{mods:X} vk=0x{vk:X}");
            }
            else
            {
                var err = Marshal.GetLastWin32Error();
                Logger?.Invoke($"RegisterHotKey FAILED id={id} mods=0x{mods:X} vk=0x{vk:X} win32err={err}");
            }
        }
    }

    private void UnregisterAll()
    {
        foreach (var id in _registered)
            Win32.UnregisterHotKey(IntPtr.Zero, id);
        _registered.Clear();
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;

        if (_threadId != 0)
            Win32.PostThreadMessage(_threadId, Win32.WM_QUIT, IntPtr.Zero, IntPtr.Zero);

        _thread?.Join(TimeSpan.FromSeconds(2));
        _thread = null;
        _ready.Dispose();
    }
}
