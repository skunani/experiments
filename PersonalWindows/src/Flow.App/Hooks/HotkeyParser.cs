namespace Flow.App.Hooks;

/// <summary>
/// Parses human-readable hotkey strings such as "Ctrl+Alt+H" or "Win+Shift+F5"
/// into Win32 modifier flags and a virtual-key code.
/// </summary>
public static class HotkeyParser
{
    public static bool TryParse(string? hotkey, out uint modifiers, out uint virtualKey)
    {
        modifiers = 0;
        virtualKey = 0;

        if (string.IsNullOrWhiteSpace(hotkey))
            return false;

        var parts = hotkey.Split('+', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (parts.Length == 0)
            return false;

        var haveKey = false;
        foreach (var raw in parts)
        {
            var token = raw.ToUpperInvariant();
            switch (token)
            {
                case "CTRL":
                case "CONTROL":
                    modifiers |= Win32.MOD_CONTROL;
                    break;
                case "ALT":
                    modifiers |= Win32.MOD_ALT;
                    break;
                case "SHIFT":
                    modifiers |= Win32.MOD_SHIFT;
                    break;
                case "WIN":
                case "WINDOWS":
                case "META":
                case "SUPER":
                    modifiers |= Win32.MOD_WIN;
                    break;
                default:
                    if (haveKey || !TryParseKey(token, out virtualKey))
                        return false; // second key, or unrecognized key
                    haveKey = true;
                    break;
            }
        }

        if (!haveKey || modifiers == 0)
            return false; // require at least one modifier to be a valid global hotkey

        // Avoid auto-repeat spamming the shortcut while the key is held.
        modifiers |= Win32.MOD_NOREPEAT;
        return true;
    }

    private static bool TryParseKey(string token, out uint vk)
    {
        vk = 0;

        // Single letter A-Z or digit 0-9 map directly to their VK code.
        if (token.Length == 1)
        {
            var c = token[0];
            if (c is >= 'A' and <= 'Z' or >= '0' and <= '9')
            {
                vk = c;
                return true;
            }
        }

        // Function keys F1-F24 => VK_F1 (0x70) .. VK_F24 (0x87).
        if (token.Length >= 2 && token[0] == 'F' &&
            int.TryParse(token.AsSpan(1), out var fn) && fn is >= 1 and <= 24)
        {
            vk = (uint)(0x70 + (fn - 1));
            return true;
        }

        switch (token)
        {
            case "SPACE": vk = 0x20; return true;
            case "ENTER":
            case "RETURN": vk = 0x0D; return true;
            case "TAB": vk = 0x09; return true;
            case "ESC":
            case "ESCAPE": vk = 0x1B; return true;
            case "BACKSPACE":
            case "BACK": vk = 0x08; return true;
            case "DELETE":
            case "DEL": vk = 0x2E; return true;
            case "INSERT":
            case "INS": vk = 0x2D; return true;
            case "HOME": vk = 0x24; return true;
            case "END": vk = 0x23; return true;
            case "PAGEUP":
            case "PGUP": vk = 0x21; return true;
            case "PAGEDOWN":
            case "PGDN": vk = 0x22; return true;
            case "LEFT": vk = 0x25; return true;
            case "UP": vk = 0x26; return true;
            case "RIGHT": vk = 0x27; return true;
            case "DOWN": vk = 0x28; return true;
            default: return false;
        }
    }
}
