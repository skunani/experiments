using Microsoft.UI.Xaml;

namespace Flow.App;

public partial class App : Application
{
    private TrayHost? _trayHost;

    public App()
    {
        this.InitializeComponent();
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _trayHost = new TrayHost();
        _trayHost.Initialize();
    }
}
