"""CLI entrypoint for the grocery comparison agent.

Usage:
    python run.py --list "2L milk, 1kg atta, 6 eggs"
    python run.py --list-file shop.txt --portals zepto,instamart
    python run.py --list "milk" --review --no-clear-cart
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

from src import config
from src.llm.parse_list import parse_shopping_list
from src.orchestrator import ADAPTER_REGISTRY, run_comparison
from src.report import print_cli_report, save_html_report


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, show_path=False)],
    )
    # Quiet down playwright + httpx
    logging.getLogger("playwright").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def _read_list(args: argparse.Namespace) -> str:
    if args.list:
        return args.list
    if args.list_file:
        path = Path(args.list_file)
        if not path.exists():
            sys.exit(f"Shopping list file not found: {path}")
        return path.read_text(encoding="utf-8")
    sys.exit("Provide a shopping list with --list or --list-file.")


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="run.py",
        description="Compare grocery cart totals across Instamart, Zepto and BigBasket.",
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", help='Shopping list as text, e.g. "2L milk, 1kg atta"')
    g.add_argument("--list-file", help="Path to a text file with the shopping list")

    p.add_argument(
        "--portals",
        default=",".join(ADAPTER_REGISTRY),
        help=f"Comma-separated portals to compare (default: all). Choices: {','.join(ADAPTER_REGISTRY)}",
    )
    p.add_argument(
        "--pincode",
        help="Override DELIVERY_PINCODE from .env for this run",
    )
    p.add_argument(
        "--review",
        action="store_true",
        help="Ask for confirmation before adding each matched product to the cart",
    )
    p.add_argument(
        "--no-clear-cart",
        action="store_true",
        help="Don't empty existing carts before this run (totals will include leftover items)",
    )
    p.add_argument(
        "--headless",
        action="store_true",
        help="Run browsers headless. Only safe AFTER you've logged in once with a headed run.",
    )
    p.add_argument(
        "--channel",
        choices=["chromium", "chrome", "msedge", "chrome-beta", "msedge-beta"],
        help="Which browser binary to drive (overrides BROWSER_CHANNEL in .env). "
             "Default chromium is the Playwright-bundled build.",
    )
    p.add_argument(
        "--confidence-floor",
        type=float,
        default=0.5,
        help="Warn (don't skip) when LLM match confidence is below this. Default 0.5.",
    )
    p.add_argument(
        "--auto-close",
        action="store_true",
        help="Close browsers automatically when the run finishes. "
             "Default in headed mode is to keep them open until you press Enter "
             "(so you can inspect the carts and complete checkout).",
    )
    p.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip the post-setup search probe. Faster but if your login/location "
             "isn't really set, you'll get an empty cart.",
    )
    p.add_argument(
        "--debug-screenshots",
        action="store_true",
        help="Save a screenshot of every search-results page under reports/_latest/search_debug/. "
             "Use when searches return 0 results to see what the page actually looked like.",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    return p.parse_args()


async def _amain(args: argparse.Namespace, console: Console) -> int:
    if args.pincode:
        os.environ["DELIVERY_PINCODE"] = args.pincode
        config.DELIVERY_PINCODE = args.pincode  # in-memory override
    if args.channel:
        # "chromium" means "use Playwright's bundled build" → empty channel
        config.BROWSER_CHANNEL = "" if args.channel == "chromium" else args.channel

    raw_list = _read_list(args).strip()
    if not raw_list:
        console.print("[red]Empty shopping list.[/red]")
        return 2

    portal_names = [p.strip().lower() for p in args.portals.split(",") if p.strip()]
    portal_names = [p for p in portal_names if p not in config.SKIP_PORTALS]
    unknown = [p for p in portal_names if p not in ADAPTER_REGISTRY]
    if unknown:
        console.print(f"[red]Unknown portals: {unknown}. Known: {list(ADAPTER_REGISTRY)}[/red]")
        return 2
    if not portal_names:
        console.print("[red]No portals to run after applying SKIP_PORTALS.[/red]")
        return 2

    console.print(f"[bold]Parsing shopping list with {config.GH_MODELS_MODEL}…[/bold]")
    items = parse_shopping_list(raw_list)
    if not items:
        console.print("[red]Shopping list parsed to zero items. Try rewording it.[/red]")
        return 2
    console.print(f"  → {len(items)} items: " + ", ".join(f"{i.quantity:g}{i.unit} {i.name}" for i in items))

    console.print(f"\n[bold]Comparing portals: {', '.join(portal_names)}[/bold]")
    console.print(
        "  ⚠ The agent will add items to your cart on each portal. It will NOT place the order."
    )

    def _progress(portal: str, item) -> None:
        console.print(f"  [{portal}] searching for [italic]{item.raw}[/italic]…")

    # Decide if we should keep browsers open after the report.
    # Default: keep open in headed mode (you need them for checkout!),
    # auto-close in headless or if user explicitly asked.
    keep_open = not (args.auto_close or args.headless)

    # We own the SessionManager so we can pause before closing.
    session = None
    if keep_open:
        from src.browser.session import SessionManager
        session = await SessionManager(headless=args.headless).__aenter__()

    try:
        report = await run_comparison(
            items=items,
            portal_names=portal_names,
            headless=args.headless,
            do_clear_cart=not args.no_clear_cart,
            review=args.review,
            confidence_floor=args.confidence_floor,
            progress=_progress,
            session=session,
            debug_screenshots=args.debug_screenshots,
            skip_verify=args.skip_verify,
        )

        console.print()
        print_cli_report(report, console=console)

        out = save_html_report(report)
        console.print(f"\n[dim]HTML report: {out}[/dim]")

        if keep_open and session is not None:
            console.print(
                "\n[bold yellow]🟢 Browsers are still open.[/bold yellow] "
                f"Cheapest portal: [bold green]{report.cheapest_portal or '(none)'}[/bold green]. "
                "Open its cart tab and complete checkout.\n"
                "[dim]When you're done, press Enter HERE in the terminal to close all browsers...[/dim]"
            )
            await asyncio.to_thread(input)
    finally:
        if session is not None:
            try:
                await session.__aexit__(None, None, None)
            except Exception:
                pass

    return 0


def main() -> None:
    args = _parse_args()
    _setup_logging(args.verbose)
    console = Console()
    try:
        rc = asyncio.run(_amain(args, console))
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted. Browsers closed.[/yellow]")
        rc = 130
    except RuntimeError as exc:
        console.print(f"\n[red]Fatal: {exc}[/red]")
        rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
