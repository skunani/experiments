using System.Threading;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;

namespace Flow.App;

public partial class App : Application
{
    // Session-scoped names so only one Flow runs per interactive user session.
    private const string InstanceMutexName = "Flow.App.SingleInstance.7F3A2B10";
    private const string ExitRequestEventName = "Flow.App.ExitRequest.7F3A2B10";

    private Mutex? _instanceMutex;
    private EventWaitHandle? _exitRequest;
    private TrayHost? _trayHost;

    public App()
    {
        this.InitializeComponent();
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        if (!AcquireSingleInstanceOwnership())
        {
            // A previous instance is still running and would not step aside. Exit rather
            // than run as a second instance whose global hotkeys can never register.
            Exit();
            return;
        }

        WatchForTakeoverRequests();

        _trayHost = new TrayHost();
        _trayHost.Initialize();
    }

    /// <summary>
    /// Ensures exactly one Flow instance owns the tray icon and global hotkeys. If another
    /// instance is already running, it is asked to shut down (so a freshly built/launched copy
    /// always wins — important for the <c>dotnet run</c> dev loop) and this method waits for it
    /// to release ownership. Returns false only if the existing instance refuses to release.
    /// </summary>
    private bool AcquireSingleInstanceOwnership()
    {
        _exitRequest = new EventWaitHandle(false, EventResetMode.AutoReset, ExitRequestEventName);
        _instanceMutex = new Mutex(initiallyOwned: false, InstanceMutexName);

        try
        {
            if (_instanceMutex.WaitOne(0))
                return true; // no prior owner
        }
        catch (AbandonedMutexException)
        {
            return true; // previous owner crashed without releasing
        }

        // Ask the current owner to exit, then wait for it to release the mutex.
        _exitRequest.Set();
        try
        {
            if (_instanceMutex.WaitOne(TimeSpan.FromSeconds(5)))
                return true;
        }
        catch (AbandonedMutexException)
        {
            return true;
        }

        return false;
    }

    /// <summary>
    /// Runs a background waiter so that if a newer instance launches later, this one exits
    /// gracefully (unregistering hotkeys and disposing the tray icon) and hands over ownership.
    /// </summary>
    private void WatchForTakeoverRequests()
    {
        var uiQueue = DispatcherQueue.GetForCurrentThread();
        var thread = new Thread(() =>
        {
            _exitRequest!.WaitOne();
            uiQueue.TryEnqueue(() =>
            {
                _trayHost?.Dispose();
                try { _instanceMutex?.ReleaseMutex(); } catch { /* not owner / already released */ }
                Exit();
            });
        })
        {
            IsBackground = true,
            Name = "Flow.SingleInstanceWatcher",
        };
        thread.Start();
    }
}
