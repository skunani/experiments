# Flow — Windows Productivity Booster (WinUI 3 starter)

Flow is a hidden tray app for Windows that pops up on **middle-mouse click** and gives you a searchable, runnable list of personal shortcuts. Shortcuts are authored as small `.flow.yaml` files that Flow discovers at runtime, and they can be shared with other people via simple file copy / email.

This repository contains:

- **`PRD-WindowsProductivityBooster.md`** — the v0.2 product spec (problem, personas, UX, sharing, tech, roadmap).
- **`src/Flow.App/`** — the WinUI 3 / .NET 10 desktop app (tray host, mouse hook, popup window, action runner).
- **`src/Flow.Core/`** — framework-agnostic core (manifest schema, action registry, built-in actions). Reusable for an MSIX install or a future CLI/server companion.
- **`samples/*.flow.yaml`** — three working shortcuts that the app loads on startup.

> **Status:** working WinUI 3 starter. Tray icon + middle-click hook + popup + sample shortcuts all run end-to-end. Smoke-tested at ~35 MB working set.

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| UI shell | **WinUI 3 (Windows App SDK 1.8)** | Modern Win11 look, Mica/Acrylic, AppWindow + OverlappedPresenter for chromeless borderless windows, fluent input model. |
| Runtime | **.NET 10 (windows10.0.19041.0)** | LTS, AOT-friendly, latest C# language features. |
| Tray icon | **H.NotifyIcon.WinUI 2.4.1** | The de-facto WinUI 3 port of Hardcodet.NotifyIcon. Supports `LeftClickCommand`, `ContextFlyout`, and avoids needing a hidden window for the icon. |
| MVVM | **CommunityToolkit.Mvvm 8.4.0** | `[ObservableProperty]` + `[RelayCommand]` source generators. |
| Manifest | **YamlDotNet 16.2.1** | Simple declarative schema for shortcuts. |
| Hooks | **Win32 P/Invoke** | `SetWindowsHookEx(WH_MOUSE_LL)` for the global middle-click trigger. |

The app is **unpackaged** (`<WindowsPackageType>None</WindowsPackageType>`), which means it runs as a normal `.exe` and uses the WindowsAppRuntime bootstrapper to find the installed runtime.

---

## Prerequisites

- Windows 10 19041+ or Windows 11
- **.NET 10 SDK** (`dotnet --version` → `10.x.x`)
- **Microsoft Windows App Runtime 1.8** installed (download from Microsoft, or use `winget install Microsoft.WindowsAppRuntime.1.8`)

---

## Build & run

```powershell
cd D:\repos\PersonalWindows
dotnet restore Flow.slnx
dotnet build Flow.slnx -c Debug
.\src\Flow.App\bin\Debug\net10.0-windows10.0.19041.0\Flow.exe
```

The app starts hidden in the system tray. Triggers:

- **Middle-mouse click anywhere on the desktop** → popup appears at the cursor.
- **Left-click the tray icon** → popup appears centered.
- **Right-click the tray icon** → "Show / Reload shortcuts / Exit" menu.
- Inside the popup: type to filter, ↑/↓ to move selection, Enter to run, Esc to dismiss.

---

## Authoring a shortcut

Drop a `*.flow.yaml` file into `%LOCALAPPDATA%\Flow\Shortcuts\` (or, for development, into `samples/` — the build copies them next to the EXE). The watcher picks up changes live.

```yaml
id: open-github
name: Open GitHub
description: Launches github.com in the default browser
keywords: [github, git, web]
action:
  type: web.open
  url: https://github.com
```

### Built-in actions (Tier 1 — declarative)

| `type` | Parameters | Notes |
|---|---|---|
| `ui.toast` | `message: string` | Shows the message in the popup status line. |
| `os.run` | `command: string`, `args?: string`, `workingDirectory?: string` | Launches a process. |
| `web.open` | `url: string` | Opens a URL via the default handler. |

Tier 2 (PowerShell host) and Tier 3 (Python/Node sandbox) are designed in the PRD and will be added after the starter stabilizes.

---

## Architecture (current)

```
TrayHost (owns lifetime)
├── TaskbarIcon (H.NotifyIcon.WinUI)        — tray UI
├── MouseHook   (WH_MOUSE_LL)                — global middle-click
├── ShortcutWatcher (FileSystemWatcher)      — live reload of *.flow.yaml
└── PopupWindow (WinUI 3 AppWindow)
    └── PopupViewModel  ──►  ShortcutRunner  ──►  ActionRegistry (Flow.Core)
```

Key WinUI 3 details:

- The popup uses `AppWindow` + `OverlappedPresenter` to be borderless, always-on-top, and hidden from Alt+Tab and the taskbar (`WS_EX_TOOLWINDOW`).
- `MicaBackdrop` provides the translucent Win11 background.
- All cross-thread work (mouse hook → UI, FileSystemWatcher → UI) is marshalled through a captured `DispatcherQueue`.

---

## Project layout

```
Flow.slnx
PRD-WindowsProductivityBooster.md
README.md
samples/
  hello-world.flow.yaml
  open-github.flow.yaml
  open-notepad.flow.yaml
src/
  Flow.App/                 # WinUI 3 application
    App.xaml(.cs)
    TrayHost.cs
    Hooks/                  # Win32 P/Invoke + low-level mouse hook
    Models/Shortcut.cs
    Services/               # ShortcutIndex, ShortcutRunner, ShortcutWatcher
    ViewModels/PopupViewModel.cs
    Views/PopupWindow.xaml(.cs)
  Flow.Core/                # framework-agnostic
    Manifest/               # ShortcutManifest, ManifestLoader (YAML)
    Actions/                # IAction, BuiltinActions, ActionRegistry
```

---

## Roadmap (next slices)

1. **PowerShell action host** — in-proc `System.Management.Automation` runspace pool with a sandboxed runspace per shortcut.
2. **Per-shortcut hotkeys** — `RegisterHotKey` with conflict detection and a parameter-prompt UI.
3. **`.flow` package format** — signed bundle of one or more shortcuts + assets, with an import-preview dialog showing exactly what each action will do.
4. **MSIX packaging** with auto-update via Velopack or the Microsoft Store.
5. **Settings page** — pick the trigger gesture (middle-click, side-button, hotkey), theme, and shortcut directories.

See the PRD for the full vision.
