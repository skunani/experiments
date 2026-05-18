using System.Diagnostics;

namespace Flow.Core.Actions;

/// <summary>
/// Minimal built-in action set for v0.1 prototype.
/// Production: split each action into its own file with permission scopes.
/// </summary>
public sealed class OsRunAction : IAction
{
    public string Name => "os.run";

    public Task<ActionResult> ExecuteAsync(ActionContext ctx, CancellationToken ct = default)
    {
        var path = ctx.Inputs.GetValueOrDefault("path") as string;
        var args = ctx.Inputs.GetValueOrDefault("args") as string ?? string.Empty;
        if (string.IsNullOrWhiteSpace(path))
            return Task.FromResult(ActionResult.Fail("'path' is required."));

        try
        {
            var psi = new ProcessStartInfo(path, args) { UseShellExecute = true };
            Process.Start(psi);
            return Task.FromResult(ActionResult.Ok($"Launched {path}"));
        }
        catch (Exception ex)
        {
            return Task.FromResult(ActionResult.Fail(ex.Message));
        }
    }
}

public sealed class WebOpenAction : IAction
{
    public string Name => "web.open";

    public Task<ActionResult> ExecuteAsync(ActionContext ctx, CancellationToken ct = default)
    {
        var url = ctx.Inputs.GetValueOrDefault("url") as string;
        if (string.IsNullOrWhiteSpace(url))
            return Task.FromResult(ActionResult.Fail("'url' is required."));

        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            return Task.FromResult(ActionResult.Ok($"Opened {url}"));
        }
        catch (Exception ex)
        {
            return Task.FromResult(ActionResult.Fail(ex.Message));
        }
    }
}

public sealed class UiToastAction : IAction
{
    public string Name => "ui.toast";
    public Func<string, string, Task>? Notifier { get; set; }

    public async Task<ActionResult> ExecuteAsync(ActionContext ctx, CancellationToken ct = default)
    {
        var title = ctx.Inputs.GetValueOrDefault("title") as string ?? "Flow";
        var body = ctx.Inputs.GetValueOrDefault("body") as string ?? string.Empty;
        if (Notifier is not null) await Notifier(title, body);
        return ActionResult.Ok();
    }
}

public static class ActionRegistry
{
    public static Dictionary<string, IAction> CreateDefault(Func<string, string, Task>? notifier = null)
    {
        var toast = new UiToastAction { Notifier = notifier };
        return new()
        {
            [toast.Name] = toast,
            ["os.run"] = new OsRunAction(),
            ["web.open"] = new WebOpenAction(),
        };
    }
}
