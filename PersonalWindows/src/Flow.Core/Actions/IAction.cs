namespace Flow.Core.Actions;

public interface IAction
{
    string Name { get; }
    Task<ActionResult> ExecuteAsync(ActionContext ctx, CancellationToken ct = default);
}

public sealed class ActionContext
{
    public Dictionary<string, object?> Inputs { get; init; } = new();
    public Dictionary<string, object?> StepOutputs { get; init; } = new();
}

public sealed class ActionResult
{
    public bool Success { get; init; }
    public string? Message { get; init; }
    public Dictionary<string, object?> Outputs { get; init; } = new();

    public static ActionResult Ok(string? msg = null, Dictionary<string, object?>? outputs = null)
        => new() { Success = true, Message = msg, Outputs = outputs ?? new() };
    public static ActionResult Fail(string msg) => new() { Success = false, Message = msg };
}
