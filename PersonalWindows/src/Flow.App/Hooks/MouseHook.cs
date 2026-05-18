using System.Runtime.InteropServices;

namespace Flow.App.Hooks;

/// <summary>
/// Low-level (system-wide) mouse hook. Raises <see cref="MiddleClicked"/> when the user
/// presses the middle mouse button anywhere in the OS.
/// Callers are responsible for marshaling onto the UI thread (via DispatcherQueue).
/// </summary>
public sealed class MouseHook : IDisposable
{
    private IntPtr _hookId = IntPtr.Zero;
    private Win32.LowLevelMouseProc? _proc;

    public event Action<int, int>? MiddleClicked;

    public void Install()
    {
        if (_hookId != IntPtr.Zero) return;

        _proc = HookCallback; // delegate must remain rooted to avoid GC
        var hMod = Win32.GetModuleHandle(null);
        _hookId = Win32.SetWindowsHookEx(Win32.WH_MOUSE_LL, _proc, hMod, 0);

        if (_hookId == IntPtr.Zero)
            throw new InvalidOperationException("Failed to install low-level mouse hook.");
    }

    public void Uninstall()
    {
        if (_hookId == IntPtr.Zero) return;
        Win32.UnhookWindowsHookEx(_hookId);
        _hookId = IntPtr.Zero;
        _proc = null;
    }

    private IntPtr HookCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0 && wParam.ToInt32() == Win32.WM_MBUTTONDOWN)
        {
            var data = Marshal.PtrToStructure<Win32.MSLLHOOKSTRUCT>(lParam);
            try { MiddleClicked?.Invoke(data.pt.X, data.pt.Y); }
            catch { /* swallow — must keep the hook chain alive */ }
        }
        return Win32.CallNextHookEx(_hookId, nCode, wParam, lParam);
    }

    public void Dispose() => Uninstall();
}
