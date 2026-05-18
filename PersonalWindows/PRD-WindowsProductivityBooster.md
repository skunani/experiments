# Product Requirements Document
# Flow — Shortcut Launcher for Windows

**Status:** Draft v0.2
**Author:** Sandeep Kunani
**Last updated:** 2026-05-15
**Codename:** *Flow*
**Tagline:** *Click once. Do anything. Share everything.*

> **v0.2 changes:** Repositioned from a built-in Windows feature to a **lightweight, hidden Windows extension app**. New invocation model (middle-mouse click). New focus on **user-authored shortcuts**, **runtime discovery**, and **peer-to-peer sharing**. Added detailed analysis of authoring engines (declarative manifests vs PowerShell vs Python vs others) and a recommended tech stack.

---

## 1. Executive Summary

**Flow** is a hidden Windows companion app that lives in the system tray and appears instantly on **middle-mouse-button click** (rebindable). The popup shows a personalized list of **shortcuts** the user (or their team) has created — each one a single-action wrapper around a multi-step Windows task — and runs the chosen shortcut with one click.

Three pillars make Flow different:

1. **Runtime discovery** — Flow scans local folders, OneDrive, and team shares for `.flow` shortcut files at startup and on-the-fly. New shortcuts appear without restarting the app.
2. **Multi-tier authoring** — Users build shortcuts via a visual builder (most users), PowerShell (power users), or Python/Node (advanced) — all wrapped in a safe, signable, sandboxable manifest format.
3. **Frictionless sharing** — Any shortcut can be shared via email, link, QR code, or a public marketplace. Recipients see a clear preview of what it does and what permissions it needs before installing.

Flow is **not** an OS replacement, **not** a Power Automate competitor, and **not** an enterprise RPA tool. It is a **personal & team productivity layer** — the missing link between "I do this 10 times a day" and "I never think about it again."

---

## 2. Problem Statement

### 2.1 The friction tax
Common Windows tasks require disproportionate effort:

| Task | Clicks today | Time |
|---|---|---|
| Switch default audio output | 3–5 | ~6s |
| Connect to a known WiFi network | 4 | ~8s |
| Change display scaling on dock | 6+ | ~20s |
| Find a recent file across drives | 5–10 | ~30s |
| Take a screenshot, annotate, send to a chat | 8+ | ~45s |
| Extract a zip and open the contents | 4 | ~10s |
| Toggle a VPN | 5+ | ~15s |
| Change default browser | 6+ | ~30s |

### 2.2 The personal-automation gap
- **AutoHotkey / PowerShell scripts** are powerful but exclude 95% of users.
- **Power Automate Desktop** is enterprise-grade and heavyweight.
- **PowerToys Run** launches apps, not multi-step workflows.
- **There is no consumer-grade, shareable shortcut format** for Windows — the equivalent of iOS Shortcuts or Apple Shortcuts community sites.
- **Knowledge sharing is broken**: when a teammate solves a 12-click problem with a script, they email it as a `.ps1` attachment that nobody else trusts or knows how to run.

### 2.3 Why now
- LLMs make NL → action mapping reliable for shortcut authoring.
- WebView2 + .NET 8 + WinUI 3 enable a fast, modern, native-feel popup at single-digit MB footprint.
- Copilot+ PCs ship NPUs that make on-device intent inference free at the margin.
- Apple Shortcuts has proved that mainstream users *will* author and share automations if the UX is right.

---

## 3. Vision & Goals

### 3.1 Vision
> Every Windows user has a **personal library** of one-click shortcuts for the things they do most. They build shortcuts in seconds, run them in milliseconds, and share them like links. Flow is the runtime, the editor, and the marketplace.

### 3.2 Goals (12-month horizon)
| # | Goal | Metric |
|---|---|---|
| G1 | Drive shortcut authoring | Median 8+ user-authored shortcuts per active user by month 6 |
| G2 | Drive daily use | ≥ 10 shortcut invocations per active user per day |
| G3 | Drive sharing | ≥ 25% of active users share at least one shortcut per month |
| G4 | Performance | < 80 ms from middle-click to popup visible (p95) |
| G5 | Trust | Zero unauthorized destructive shortcut executions; 100% of shared shortcuts inspectable before install |
| G6 | Distribution | 1M installs in year 1 (winget + Microsoft Store + direct) |

### 3.3 Non-goals (v1)
- Enterprise RPA / unattended automation.
- macOS / Linux parity (Windows-first by design).
- Replacing PowerShell, Python, or AutoHotkey — Flow *embeds* and *augments* them.
- Cloud execution (all execution is local on the user's PC).

---

## 4. Target Users & Personas

**Priya — "The Power Knowledge Worker"** (PM)
- Wants 1-click "Status update" that screenshots her board, drafts the weekly Teams message, and posts it.

**Rahul — "The Developer"**
- Already writes PowerShell; wants a UI to invoke them, parameterize them, and share them with his team.

**Ananya — "The Creator"**
- Wants visual workflows: "Resize all selected images → upload to Drive → copy link → paste into client email".

**Arjun — "The IT Helper"** *(new)*
- Builds shortcuts for his team ("Setup new dev machine", "Reset Outlook profile") and shares them company-wide.

---

## 5. Success Metrics

### 5.1 North-star metric
**Active Shortcuts Run per User per Day (ASR/UD)** — target **10+** by month 6.

### 5.2 Supporting metrics
| Category | Metric | Target |
|---|---|---|
| Adoption | WAU / installed base | ≥ 60% |
| Authoring | % users who created ≥ 1 shortcut in week 1 | ≥ 50% |
| Authoring | Median shortcuts authored per user | ≥ 8 by month 6 |
| Sharing | % users who shared ≥ 1 shortcut in month | ≥ 25% |
| Sharing | Median imports per shared shortcut | ≥ 3 |
| Quality | Shortcut execution success rate | ≥ 98% |
| Performance | p95 popup-open latency | ≤ 80 ms |
| Performance | p95 shortcut-execution start | ≤ 150 ms |
| Trust | Destructive action errors | 0 incidents |
| Satisfaction | NPS among weekly actives | ≥ +40 |

---

## 6. Product Concept

### 6.1 The hidden app
- Installs silently into `%LOCALAPPDATA%\Programs\Flow\` and `%LOCALAPPDATA%\Flow\` for data.
- Lives in the **system tray** with a discreet icon. No taskbar entry. No window until invoked.
- Auto-starts at login (toggleable).
- Runs at < 50 MB RAM idle.

### 6.2 The popup
- **Trigger:** Middle-mouse-button click (default), rebindable to any combo (e.g., `Win+Space`, `Ctrl+Middle-click`).
- **Position:** Anchored at the cursor, repositioned to stay on-screen.
- **Look:** Compact rounded card, ~480×560 px, Fluent-styled, frosted-glass background, dismisses on focus loss or `Esc`.
- **Layout (top to bottom):**
  1. **Search bar** — fuzzy filter across name, description, tags.
  2. **Suggested for now** — 1–3 contextual suggestions based on foreground app, selection, time.
  3. **Pinned shortcuts** — user-pinned grid (drag to reorder).
  4. **Recently used** — last 5.
  5. **All shortcuts** — categorized list with collapsible groups (My / Team / Marketplace).
  6. **Footer actions** — `+ New shortcut`, `Import`, `Settings`.

### 6.3 Shortcut card (each row)
```
┌──────────────────────────────────────────────┐
│ [icon]  Resize images & upload                │
│         3 steps · 2 params · Shared by you    │
│         [▶ Run]  [✎ Edit]  [↗ Share]  [⋯]    │
└──────────────────────────────────────────────┘
```

### 6.4 Runtime discovery
- Watches: `%LOCALAPPDATA%\Flow\Shortcuts\`, `%USERPROFILE%\OneDrive\Flow\`, and any folders the user adds (e.g., `\\team-share\flow\`).
- Picks up `.flow` files instantly via `FileSystemWatcher` and reflects in popup without restart.
- New shortcuts surface a tray notification: *"Arjun shared 'Setup new laptop' — review & enable?"*.

### 6.5 Invocation alternatives
- **Middle-mouse click** (primary, configurable).
- **Global hotkey** (`Win+Space` rebind option).
- **Tray icon click**.
- **Per-shortcut hotkeys** (e.g., `Ctrl+Alt+R` directly runs "Resize images").
- **Right-click** on a file/folder → "Run with Flow…" (Smart Context Menu integration).
- **CLI**: `flow run "shortcut name" --param1 value` for use in scripts/scheduled tasks.

### 6.6 Authoring
- **Visual builder** (default): drag-and-drop steps from a 100+ action library; live preview.
- **Code mode**: PowerShell / Python / JavaScript editor with IntelliSense, live console.
- **Record mode**: perform the task once; Flow captures it via UI Automation; user reviews & saves.
- **Natural language**: type *"resize all selected images to 1080p, save as jpg, copy paths"* → Flow drafts the shortcut for review.

### 6.7 Sharing
- Per-shortcut **Share** button → choose:
  - **Email** — generates a `.flow` attachment + a short body explaining what it does.
  - **Link** — uploads to Flow cloud (or user's own gist/repo) and copies a `flow://import?id=...` URL.
  - **QR code** — scannable for cross-device.
  - **Marketplace** — publish publicly with rating, version, comments.
  - **Export file** — saves a `.flow` to disk.
- Recipients see a **preview dialog** before install:
  - What it does (steps in plain English).
  - What permissions it needs (file system, network, clipboard, etc.).
  - Who signed it (Authenticode + optional account-based identity).
  - Diff vs. local copy if updating.

---

## 7. Feature Breakdown

### 7.1 Discover & Run
- Tray-resident process; popup on middle-click.
- Fuzzy search + keyboard nav.
- Contextual suggestions based on foreground app/selection/time.
- One-click run with parameter prompt if needed.
- Inline run history & status.

### 7.2 Author
- Visual builder with the action library (file ops, web/HTTP, clipboard, OCR, screenshot, audio/display toggles, Office/Teams/Outlook, GitHub, OneDrive, etc.).
- Multi-engine code editor (PS / Python / JS).
- UIA-based recorder.
- LLM-assisted drafting from natural language.
- Parameter declaration (text, file, contact, number, date, choice).
- Test-run sandbox with mock inputs.

### 7.3 Share & Discover
- One-click share via email / link / QR / file / marketplace.
- Preview-before-install dialog with permissions and step list.
- Versioning + auto-update opt-in for shared shortcuts.
- Marketplace with categories, search, ratings, comments, install counts.

### 7.4 Smart Suggestions (optional, opt-in)
- Detects repeated multi-click patterns (≥ 3× in 7 days) → suggests *"Save this as a shortcut?"*.
- Suggests existing shortcuts contextually (foreground app, file type, time).

### 7.5 Quick Toggles (preinstalled shortcuts)
- 20+ built-in shortcuts ship with Flow: switch audio device, toggle WiFi, set focus mode, switch display profile, screenshot region & share, etc.
- Serves as both immediate value and as authoring examples.

---

## 8. Shortcut Authoring Engine — Decision

> The user explicitly asked: *"does PowerShell or Python script make sense, or any other powerful way?"* This section evaluates options and recommends a hybrid.

### 8.1 Evaluation criteria
1. **Power** — can it do anything Windows lets users do?
2. **Safety** — sandboxable, signable, inspectable?
3. **Shareability** — can a recipient run it without installing a runtime?
4. **Performance** — cold-start latency, throughput.
5. **Authoring UX** — accessible to non-developers?
6. **Pre-installed on Windows?**

### 8.2 Comparison

| Approach | Power | Safety | Shareability | Perf | UX | Preinstalled |
|---|---|---|---|---|---|---|
| **Declarative manifest (YAML/JSON + action library)** | Med | **High** (typed actions, sandboxed) | **High** (one file, no runtime) | **High** | **High** (visual builder) | N/A (Flow ships it) |
| **PowerShell** | **High** | Med (script execution) | Med (`.ps1` is scary; execution policy) | Med (~500ms cold start; mitigatable by hosting PS in-proc) | Low–Med | **Yes** (PS 5.1 + PS 7) |
| **Python** | **High** | Med | Low (needs Python install + deps) | Med | Med | No |
| **JavaScript / Node** | **High** | Med | Low (needs Node) | Med–High | Med | No |
| **AutoHotkey v2** | High (Windows-only) | Med | Low (needs AHK + niche language) | **High** | Low | No |
| **C# scripting (Roslyn)** | **High** | **High** (sandboxable) | Med (needs .NET, usually present) | **High** (compiled) | Low | Yes (.NET runtime, often) |
| **WebAssembly** | Med | **Highest** | High | High | Low | No |

### 8.3 Recommended hybrid — three tiers

**Tier 1 — Declarative Recipe (default for ~80% of shortcuts)**
- Each shortcut = a YAML manifest (`shortcut.yaml`) declaring metadata, parameters, and a sequence/DAG of typed actions from Flow's action library (file ops, HTTP, clipboard, screenshot, OCR, audio, display, Office, Teams, Outlook, OneDrive, GitHub, etc.).
- Authored via the **visual builder**; advanced users can hand-edit YAML.
- Sandboxed by Flow's permission broker; no arbitrary code execution.
- Trivially shareable (single file, no runtime needed beyond Flow itself).
- AI-authorable from natural language.

**Tier 2 — PowerShell (power users)**
- Embedded via `System.Management.Automation` (PowerShell hosted in-process, not a subprocess) — this collapses the 500 ms cold-start and gives Flow full control over execution scope, permissions, and output capture.
- Pre-installed on every Windows machine → zero install footprint for recipients.
- Step type: `script.powershell` with parameter binding and structured output.
- Runs under a constrained runspace (no `Invoke-Expression` of remote code without explicit permission).

**Tier 3 — Python / Node (advanced, optional)**
- Bundled embedded interpreters: **Python embeddable distribution** (~25 MB, zip) and **Node.js Single Executable Application (SEA)** (~50 MB).
- Installed on demand the first time a Python/Node shortcut runs ("This shortcut needs Python — download 25 MB? [Yes]").
- Step types: `script.python` and `script.node`.
- Sandboxed via Job Objects + restricted tokens; FS / network access governed by manifest permissions.

**Tier 4 — UI Automation (recorder)**
- Record once, replay forever. Captured as semantic UIA selector steps in the same manifest.
- Combinable with other tiers within one shortcut.

### 8.4 Why this hybrid wins
- **Mainstream users** never see code — they get visual + AI-drafted shortcuts.
- **Power users** get PowerShell with zero install on the recipient side.
- **Specialist workflows** can still use Python/Node when needed.
- **Sharing stays safe** — every shortcut, regardless of tier, is wrapped in the same signable/inspectable manifest with declared permissions.

### 8.5 Manifest format (illustrative)

```yaml
schema: flow.shortcut/v1
id: com.priya.resize-and-upload
name: Resize images & upload
description: Resize selected images to 1080p, upload to Drive, copy share links.
icon: assets/icon.png
version: 1.2.0
author:
  name: Priya
  signature: <Authenticode hash>
hotkey: Ctrl+Alt+R
permissions:
  - filesystem.read: ["${input.files}"]
  - filesystem.write: ["${env.tempDir}"]
  - network.https: ["drive.google.com"]
  - clipboard.write
parameters:
  - name: files
    type: file[]
    source: selection
  - name: maxWidth
    type: number
    default: 1920
steps:
  - id: resize
    action: image.resize
    inputs:
      files: ${input.files}
      maxWidth: ${input.maxWidth}
      format: jpg
    outputs: [resized]
  - id: upload
    action: gdrive.upload
    inputs:
      files: ${steps.resize.resized}
      folder: "Shared/Images"
    outputs: [links]
  - id: copy
    action: clipboard.set
    inputs:
      text: ${steps.upload.links | join("\n")}
  - id: notify
    action: ui.toast
    inputs:
      title: Done
      body: Uploaded ${input.files.length} image(s); link copied.
```

---

## 9. Sharing & Distribution

### 9.1 The `.flow` package format
A **signed zip** containing:
- `manifest.yaml` (schema-validated)
- `assets/` (icons, sample data)
- `scripts/` (any embedded PS/Python/JS files)
- `signature.json` (Authenticode hash + optional account identity)
- `readme.md` (auto-generated human description)

### 9.2 Sharing channels
| Channel | UX | Best for |
|---|---|---|
| **Email** | One-click attaches `.flow` + writes a templated body | Ad-hoc 1:1 sharing |
| **Link** | Uploads to Flow cloud (or user's GitHub gist) → returns `flow://import?id=...` URL | Posting in chat / docs |
| **QR code** | On-screen QR for cross-device install (phone → PC, PC → PC) | In-person sharing |
| **File export** | Saves `.flow` to disk | Air-gapped / archival |
| **Marketplace** | Public publish with rating, comments, install count | Community discovery |
| **Team library** | Folder synced via OneDrive/SharePoint that all team members watch | Internal team distribution |

### 9.3 Install / preview UX
On opening a `.flow`:
1. Preview dialog shows:
   - Shortcut name, icon, version, author.
   - Plain-English step list.
   - Required permissions (file system paths, network domains, etc.).
   - Signature verification status (✅ verified / ⚠ unsigned).
2. Three actions: **Install**, **Test run** (sandboxed), **Cancel**.
3. Installed shortcut shows a 🌐 *Imported from Arjun* badge in the popup.
4. Auto-update notifications when the original author publishes a new version.

### 9.4 Trust model
- All shortcuts run with **least-privilege**: only the permissions declared in the manifest, prompted on first run.
- Unsigned shortcuts run in a **stricter sandbox** by default (no FS write outside Flow's data dir, no network).
- Enterprise GPO can:
  - Restrict installs to **signed** shortcuts only.
  - Restrict to **allowlisted publishers**.
  - Disable the marketplace.
  - Force a corporate team library as the only source.

---

## 10. Recommended Tech Stack

### 10.1 Stack overview

| Layer | Choice | Rationale |
|---|---|---|
| **App framework** | **WinUI 3 + .NET 8 (C#)** | Native Windows-11 Fluent look; modern XAML; great P/Invoke; AOT compilable |
| **Embedded web for rich UI** | **WebView2** | Marketplace, shortcut detail pages, action library docs |
| **Tray + global hooks** | Win32 (`Shell_NotifyIcon`, `SetWindowsHookEx WH_MOUSE_LL`) via P/Invoke | Standard, fast, low-level |
| **Local storage** | **SQLite** (via `Microsoft.Data.Sqlite`) + filesystem (`%LOCALAPPDATA%\Flow\`) | Robust, zero-server, FTS5 for shortcut search |
| **Action runtime** | Custom **Action Graph engine** in C# | Type-safe; sandboxable; uniform across tiers |
| **PowerShell tier** | `System.Management.Automation` (PS hosted in-process) | Zero-install on recipients; no subprocess overhead |
| **Python tier** | **Python embeddable zip** bundled on demand (~25 MB) | Light, isolated, no global Python required |
| **Node tier** | **Node.js SEA** (Single Executable Application) bundled on demand | One file; isolated |
| **Recorder** | **UI Automation (UIA)** via `System.Windows.Automation` | Semantic, resilient, accessibility-friendly |
| **Search index** | **SQLite FTS5** | Sub-50ms fuzzy across thousands of shortcuts |
| **Auto-update** | **Velopack** (modern Squirrel successor) | Delta updates, code-signed |
| **Installer** | **MSIX** primary; **winget** publish; **direct EXE** secondary | MSIX = clean install/uninstall; Store-ready |
| **Code signing** | **Authenticode (EV cert)** | Required for SmartScreen reputation |
| **Optional cloud (sharing/marketplace)** | **Azure Functions + Blob Storage + Cosmos DB** | Cheap, serverless, scales |
| **AI assist (NL → manifest)** | **ONNX Runtime + Phi-class SLM** on-device (Copilot+ PCs); fallback to Azure OpenAI | Private by default; cloud only when needed |
| **Telemetry** | **OpenTelemetry → Application Insights** (opt-in) | Standard, GDPR-friendly |

### 10.2 Why WinUI 3 + .NET (not Electron/Tauri)
- **Native Windows feel** — Fluent, acrylic, Mica match Windows 11 out of the box. Critical for an OS-extension product.
- **Performance** — sub-80 ms popup is achievable; Electron typically can't.
- **Footprint** — < 50 MB resident vs. Electron's 200 MB+.
- **Win32 interop** — global mouse hooks, tray, foreground window introspection, COM, UIA: all first-class via P/Invoke.
- **PowerShell hosting** — `System.Management.Automation` is the native, in-proc PS host — Tier 2 becomes effectively free.
- **NPU / on-device AI** — Windows Copilot Runtime APIs (Phi Silica) are .NET-friendly.
- **Distribution** — MSIX + winget + Microsoft Store are the modern Windows distribution rails; .NET is first-class.

### 10.3 Considered & rejected
| Option | Why not |
|---|---|
| **Electron** | Heavy, web-feel, bad for tray-resident extension; popup latency risk |
| **Tauri (Rust + WebView2)** | Excellent fit on paper, but the team velocity hit on Rust + smaller .NET-quality tooling for Windows-specific APIs outweighs the binary-size win. Reconsider for v2 if cross-platform demand emerges. |
| **WPF only** | Workable fallback, but loses the modern Fluent look and NPU-friendly modern APIs |
| **C++ / Win32 native** | Highest performance ceiling, but slowest to build a quality cross-functional UI |
| **Pure web (PWA)** | Cannot do global hooks, tray, or PS hosting |

### 10.4 Reference architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  Tray host (WinUI 3 / .NET 8) — always running, < 50 MB         │
│  • Global mouse hook (WH_MOUSE_LL)                              │
│  • Hotkey registrar (RegisterHotKey)                            │
│  • FileSystemWatcher → Shortcut Index                           │
│  • Tray icon + notifications                                    │
└──────────┬─────────────────────────────────┬────────────────────┘
           │                                 │
┌──────────▼──────────┐         ┌────────────▼─────────────────┐
│  Popup UI (WinUI3   │         │  Shortcut Index (SQLite +    │
│  + WebView2 panes)  │         │  FTS5)                       │
│  • Search           │         │  • Manifests metadata        │
│  • Suggestions      │         │  • Tags, hotkeys, sources    │
│  • Run / Edit / Share│        │  • Run history               │
└──────────┬──────────┘         └────────────┬─────────────────┘
           │                                 │
┌──────────▼─────────────────────────────────▼────────────────────┐
│  Action Graph Runtime (C#)                                      │
│  • Plan compiler · Permission broker · Executor · Undo log      │
└──────────┬─────────────────────────────────┬────────────────────┘
           │                                 │
┌──────────▼──────────┐         ┌────────────▼─────────────────┐
│ Built-in Skills     │         │ Script Engines               │
│ (file, http, clip,  │         │ • PS host (in-proc)          │
│ ocr, audio, display,│         │ • Python (embedded, on-demand)│
│ office, teams, …)   │         │ • Node SEA (on-demand)       │
└─────────────────────┘         └──────────────────────────────┘
                    │                      │
            ┌───────▼──────────────────────▼──────┐
            │ Authoring Surfaces                  │
            │ • Visual builder                    │
            │ • Code editor (Monaco)              │
            │ • Recorder (UIA)                    │
            │ • NL → manifest (Phi Silica/Azure)  │
            └─────────────────────────────────────┘
                              │
                  ┌───────────▼────────────┐
                  │ Sharing & Marketplace  │
                  │ Azure Functions +      │
                  │ Blob + Cosmos          │
                  └────────────────────────┘
```

### 10.5 Performance budget
| Operation | p95 budget |
|---|---|
| Middle-click → popup visible | 80 ms |
| Search index query (10k shortcuts) | 30 ms |
| Declarative shortcut start | 50 ms |
| PowerShell shortcut start (in-proc) | 150 ms |
| Python shortcut start (warm interpreter) | 250 ms |
| `.flow` install (preview → installed) | 500 ms |
| Memory idle | < 50 MB |
| Memory active popup | < 150 MB |

---

## 11. Privacy, Security & Trust

| Area | Commitment |
|---|---|
| Personal data | Stays on-device by default. No telemetry of shortcut content. |
| Cloud sharing | Opt-in. Anonymous share links possible; signed-in optional. |
| Recording | Per-app block list; visible recording indicator; UIA password fields filtered. |
| Destructive actions | Confirm + 3 s undo for delete/send/install verbs. |
| Permissions | Manifest-declared, enforced at runtime, prompted on first run. |
| Sandboxing | Job Objects + restricted tokens for script tiers; FS/network gated by manifest. |
| Signing | EV Authenticode for the app; per-shortcut Authenticode + optional account identity. |
| Enterprise | Full GPO / Intune control: disable marketplace, force signed-only, allowlist publishers, force corporate library. |
| Audit | Every executed shortcut logged locally; user-visible activity log; exportable. |

---

## 12. Accessibility, i18n, Performance

- Full keyboard navigation; screen-reader narration for popup, builder, preview.
- High-contrast and reduced-motion variants.
- Voice input for the search box.
- Launch locales: en-US, en-GB, en-IN, hi-IN, ja-JP, de-DE, fr-FR, es-ES, pt-BR, zh-CN.
- Performance budget per §10.5.

---

## 13. Roadmap (phased; no dates)

### Phase 0 — Foundation
- WinUI 3 shell, tray host, mouse hook, FileSystemWatcher, SQLite index.
- Action Graph runtime + permission broker.
- 20 built-in skills + 20 preinstalled shortcuts.
- Declarative manifest (Tier 1) end-to-end.

### Phase 1 — MVP
- Popup UI with search, run, recently-used, pinned.
- Visual builder for declarative shortcuts.
- PowerShell tier (in-proc).
- Local export/import of `.flow` files.
- MSIX installer + winget listing.

### Phase 2 — Authoring depth
- Code editor (Monaco) for PS / Python / Node.
- UIA recorder.
- NL → manifest drafting (on-device Phi Silica + cloud fallback).
- Per-shortcut hotkeys and CLI runner.

### Phase 3 — Sharing
- `.flow` signing + preview-before-install dialog.
- Email / link / QR sharing flows.
- Team library (OneDrive/SharePoint folder sync).

### Phase 4 — Marketplace
- Public marketplace (publish, search, rate, comment).
- Auto-update for installed shared shortcuts.
- Author profiles + signed identity.

### Phase 5 — Smart layer
- Pattern detection → "Save as shortcut?" suggestions.
- Contextual suggestions based on app/selection/time.
- Quick Toggles surface.
- Microsoft Store distribution + enterprise GPO/Intune controls.

---

## 14. Risks

| # | Risk | Sev | Mitigation |
|---|---|---|---|
| R1 | Middle-click conflicts (browser tab close, Linux paste muscle memory) | High | Configurable trigger; ship with `Win+Space` as alternative; per-app exclusion list (e.g., browsers) |
| R2 | Shortcut malware via sharing | **High** | Signed manifests, permission preview, sandboxed scripts, marketplace review, enterprise allowlists |
| R3 | PowerShell execution policy / AV friction | Med | In-proc hosting bypasses common policy issues; AV-vendor outreach; EV-signed binaries |
| R4 | Recorder brittleness across app updates | Med | Semantic UIA selectors, fallback heuristics, broken-step warnings, repair UI |
| R5 | Popup latency regressions | Med | Performance budget gates in CI; perf telemetry alerts |
| R6 | Sharing privacy leaks (shortcut contains hardcoded secrets) | Med | Pre-share scan for secrets (regex + entropy); warn before publish |
| R7 | Enterprise adoption blockers | High | GPO/Intune from MVP; air-gapped mode; admin audit logs; private team library |
| R8 | Python/Node bundling bloat | Low | On-demand install; per-language opt-in; aggressive caching |
| R9 | Marketplace moderation cost | Med | Automated scans + user reports + tiered review (signed authors fast-tracked) |

---

## 15. Open Questions

1. **Default trigger:** middle-click everywhere, or middle-click + modifier (e.g., `Win+Middle`) to avoid browser conflicts?
2. **Distribution:** free + open-source, free closed-source, or freemium (free local, paid marketplace + sync)?
3. **Marketplace identity:** GitHub/Microsoft account login required to publish, or anonymous allowed?
4. **PowerShell version:** require PS 7+ (modern, cross-version) or support PS 5.1 (always present)?
5. **Cloud sharing host:** Microsoft-hosted backend, or BYO-storage (point at user's gist/OneDrive)?
6. **Auto-execute** of accepted suggestions: per-shortcut opt-in, or per-category?
7. **Mobile companion** for receiving shared shortcuts via QR / link — in v1 or later?
8. **Pricing for enterprise / Intune SKU** — free, M365 entitlement, or standalone?

---

## 16. Appendix

### 16.1 Competitive landscape
| Product | Strength | Gap Flow fills |
|---|---|---|
| **Apple Shortcuts** | Mainstream UX, sharing, marketplace | No Windows equivalent |
| **Raycast** (macOS) | Best-in-class command palette + extensions | Mac-only; Windows alternative needed |
| **PowerToys Run** | App launching | No multi-step workflows; no sharing |
| **AutoHotkey** | Powerful Windows scripting | Niche language; no UI; no sharing standard |
| **Power Automate Desktop** | Enterprise-grade RPA | Heavyweight; not consumer-friendly; not shareable casually |
| **Stream Deck** (Elgato) | Hardware-button shortcuts | Requires hardware; software-only need |
| **Alfred** (macOS) | Workflows + sharing | Mac-only |
| **RoutineHub** | Apple Shortcuts community marketplace | No Windows equivalent |
| **Tasker / MacroDroid** | Android automation + sharing | Mobile-only; the Windows desktop has nothing comparable |

### 16.2 Glossary
- **Shortcut** — a saved Action Plan with metadata, parameters, and a hotkey/icon, runnable with one click.
- **Manifest** — the YAML descriptor of a shortcut.
- **`.flow` file** — signed zip package of a shortcut for sharing.
- **Action Graph** — typed sequence/DAG of executable steps.
- **Skill / Action** — a single capability (e.g., `image.resize`).
- **Tier 1/2/3** — declarative / PowerShell / Python+Node authoring tiers.
- **Tray host** — the always-running Flow process.
- **Popup** — the on-demand shortcut launcher window.

---

*End of document.*
