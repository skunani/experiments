using Flow.App.Models;
using Flow.Core.Actions;

namespace Flow.App.Services;

/// <summary>
/// Executes a shortcut by walking its manifest steps through the action registry.
/// Tier 1 (declarative). Tier 2/3 (PowerShell / Python / Node) plug in here later.
/// </summary>
public sealed class ShortcutRunner
{
    private readonly Dictionary<string, IAction> _actions;

    public ShortcutRunner(Dictionary<string, IAction> actions) => _actions = actions;

    public async Task<bool> RunAsync(Shortcut shortcut, CancellationToken ct = default)
    {
        var stepOutputs = new Dictionary<string, object?>();

        foreach (var step in shortcut.Manifest.Steps)
        {
            if (!_actions.TryGetValue(step.Action, out var action))
                return false; // unknown action; in production: report a typed error

            var ctx = new ActionContext { Inputs = step.Inputs, StepOutputs = stepOutputs };
            var result = await action.ExecuteAsync(ctx, ct);
            if (!result.Success) return false;

            if (!string.IsNullOrEmpty(step.Id))
                stepOutputs[step.Id] = result.Outputs;
        }
        return true;
    }
}
