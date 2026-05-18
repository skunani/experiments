"""Browser session manager.

Owns the Playwright lifecycle and one persistent BrowserContext per portal,
each storing cookies/local-storage under ``profiles/<portal>/`` so logins
survive between runs.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from src import config
from src.browser.stealth import STEALTH_INIT_JS

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Playwright

log = logging.getLogger("session")


# A modern, real-looking Windows Chrome UA.
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# Files Chromium / Edge create to enforce single-instance access to a profile.
# If a previous run was killed (Ctrl+C, power loss, debugger disconnect),
# these are left behind and prevent the next launch.
_LOCK_FILES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile")


def _clean_stale_locks(profile_dir: Path) -> list[str]:
    """Remove stale ProcessSingleton lock files from a profile directory.

    Safe to call when no Edge/Chromium instance is using the profile. Returns the
    names of files that were removed (for logging).
    """
    removed: list[str] = []
    for name in _LOCK_FILES:
        path = profile_dir / name
        if not path.exists() and not path.is_symlink():
            continue
        try:
            # On Windows the SingletonLock is sometimes a regular file holding
            # `<hostname>-<pid>`; on Linux/macOS it's a symlink. Either way,
            # unlink works.
            path.unlink()
            removed.append(name)
        except FileNotFoundError:
            pass
        except PermissionError:
            # If unlink fails with permission denied, the profile is likely
            # actively in use by another running browser. Surface that loudly.
            raise RuntimeError(
                f"Cannot remove {path} — the profile appears to be in use by "
                f"another browser process. Close any running Edge/Chrome windows "
                f"that were started by a previous agent run, then retry."
            )
    return removed


class SessionManager:
    """Async context manager that hands out per-portal BrowserContexts."""

    def __init__(
        self,
        *,
        headless: bool | None = None,
        proxy_for: set[str] | None = None,
        channel: str | None = None,
    ) -> None:
        self._pw: Playwright | None = None
        self._contexts: dict[str, BrowserContext] = {}
        self._headless = headless if headless is not None else config.HEADLESS
        self._channel = channel if channel is not None else config.BROWSER_CHANNEL
        # Portals that should route through BIGBASKET_PROXY when one is configured.
        self._proxy_for = proxy_for or {"bigbasket"}

    async def __aenter__(self) -> "SessionManager":
        from playwright.async_api import async_playwright
        self._pw = await async_playwright().start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close_all()
        if self._pw is not None:
            await self._pw.stop()
            self._pw = None

    async def get_context(self, portal: str) -> "BrowserContext":
        """Return a persistent BrowserContext for ``portal`` (cached)."""
        if portal in self._contexts:
            return self._contexts[portal]
        if self._pw is None:
            raise RuntimeError("SessionManager must be entered with `async with`.")

        profile_dir = config.PROFILES_DIR / portal
        profile_dir.mkdir(parents=True, exist_ok=True)

        # Remove stale lock files from a previously-killed run so Edge can start.
        removed = _clean_stale_locks(profile_dir)
        if removed:
            log.info("[%s] removed stale lock files: %s", portal, ", ".join(removed))

        proxy_cfg = None
        if config.BIGBASKET_PROXY and portal in self._proxy_for:
            proxy_cfg = {"server": config.BIGBASKET_PROXY}

        try:
            context = await self._pw.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                headless=self._headless,
                channel=self._channel or None,
                locale="en-IN",
                timezone_id="Asia/Kolkata",
                viewport={"width": 1366, "height": 800},
                user_agent=DESKTOP_UA,
                geolocation=(
                    {"latitude": config.DELIVERY_LAT, "longitude": config.DELIVERY_LNG}
                    if config.DELIVERY_LAT is not None and config.DELIVERY_LNG is not None
                    else None
                ),
                permissions=["geolocation"],
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-features=IsolateOrigins,site-per-process",
                ],
                proxy=proxy_cfg,
            )
        except Exception as exc:
            msg = str(exc)
            if "ProcessSingleton" in msg or "profile is already in use" in msg.lower():
                channel_label = self._channel or "Chromium"
                raise RuntimeError(
                    f"Could not launch {channel_label} for portal '{portal}' — the profile "
                    f"directory '{profile_dir}' is locked.\n\n"
                    f"This usually means a previous run's browser is still running, OR your "
                    f"everyday {channel_label} window is using the same profile.\n\n"
                    f"To fix:\n"
                    f"  1. Close ALL {channel_label} windows that the agent opened "
                    f"(they have a yellow 'controlled by automation' bar at the top).\n"
                    f"  2. If none are open, run:  Get-Process {(self._channel or 'msedge').replace('-', '')} | "
                    f"Where-Object {{$_.Path -like '*automation*' -or $_.MainWindowTitle -like '*controlled by*'}} | Stop-Process\n"
                    f"  3. Or simply delete '{profile_dir}' to start fresh "
                    f"(you'll lose the saved login)."
                ) from exc
            raise
        await context.add_init_script(STEALTH_INIT_JS)
        self._contexts[portal] = context
        return context

    async def close_all(self) -> None:
        for ctx in list(self._contexts.values()):
            try:
                await ctx.close()
            except Exception:
                pass
        self._contexts.clear()


async def interactive_login_pause(portal: str, prompt: str | None = None) -> None:
    """Block until the user presses Enter — used after opening a portal so
    they can finish OTP login on the first run.
    """
    msg = prompt or (
        f"\n  >>> Browser opened for {portal}. "
        f"Please log in and set delivery pincode {config.DELIVERY_PINCODE}, "
        f"then press Enter here to continue..."
    )
    print(msg)
    await asyncio.to_thread(input)


async def demo_stealth() -> None:  # pragma: no cover - manual smoke test
    """Smoke test: open bot.sannysoft.com under each context and pause.

    Run via:  python -c "import asyncio; from src.browser.session import demo_stealth; asyncio.run(demo_stealth())"
    """
    config.ensure_dirs()
    async with SessionManager(headless=False) as sm:
        ctx = await sm.get_context("smoketest")
        page = await ctx.new_page()
        await page.goto("https://bot.sannysoft.com/", wait_until="networkidle")
        print("Inspect the page; press Enter to close.")
        await asyncio.to_thread(input)
