"""Stealth init scripts injected into every browser context.

These patch the most common signals quick-commerce sites use to detect
headless / automated Chromium:

  * `navigator.webdriver` (Playwright sets this to `true` by default)
  * `window.chrome` runtime presence
  * `navigator.plugins.length` (headless reports 0)
  * `navigator.languages` (default is `['en-US']` only)
  * `WebGLRenderingContext.prototype.getParameter` (vendor / renderer)

Cited from `iamvikkuarya/QuickKart` and standard
playwright-stealth playbooks. Verify locally by running:

    python -c "import asyncio; from src.browser.session import demo_stealth; asyncio.run(demo_stealth())"

and confirming bot.sannysoft.com shows mostly-green checks.
"""

from __future__ import annotations

# Single-string init script — runs in every page before any other script.
STEALTH_INIT_JS = r"""
// 1. Hide the webdriver flag
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });

// 2. Pretend to have a normal plugin list
Object.defineProperty(navigator, 'plugins', {
  get: () => [
    { name: 'Chrome PDF Plugin' },
    { name: 'Chrome PDF Viewer' },
    { name: 'Native Client' }
  ],
});

// 3. Indian-English first
Object.defineProperty(navigator, 'languages', { get: () => ['en-IN', 'en-US', 'en'] });

// 4. Make `window.chrome` look real
if (!window.chrome) {
  Object.defineProperty(window, 'chrome', {
    value: { runtime: {} },
    writable: true,
    configurable: true,
  });
}

// 5. Patch the WebGL vendor/renderer to common Intel values
const getParameter = WebGLRenderingContext.prototype.getParameter;
WebGLRenderingContext.prototype.getParameter = function (parameter) {
  if (parameter === 37445) return 'Intel Inc.';                 // UNMASKED_VENDOR_WEBGL
  if (parameter === 37446) return 'Intel Iris OpenGL Engine';   // UNMASKED_RENDERER_WEBGL
  return getParameter.call(this, parameter);
};

// 6. Permissions.query should not unmask headless on notification check
if (navigator.permissions && navigator.permissions.query) {
  const origQuery = navigator.permissions.query.bind(navigator.permissions);
  navigator.permissions.query = (parameters) =>
    parameters && parameters.name === 'notifications'
      ? Promise.resolve({ state: Notification.permission })
      : origQuery(parameters);
}
"""
