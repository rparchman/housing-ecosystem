"""
Screenshot capture, driven through Playwright.

Playwright is imported LAZILY, inside the capture call. The rest of this
package - storyboard, captions, bundle assembly - is pure stdlib and must
stay runnable in CI, in a container without browsers, and on a machine where
nobody has run `playwright install`. Importing it at module scope would make
`build_bundle()` depend on a 300MB browser download.

Safety posture, in order of how badly each would go wrong:

1. Signs in with the seeded demo account only. A capture run clicks through
   real screens; pointing it at a production staff account would put real
   applicant names, addresses and offer amounts into promotional images.
2. Refuses non-localhost targets unless MEDIA_ALLOW_REMOTE is set.
3. Waits on a named element per step, never a fixed sleep - a fixed sleep is
   how automated capture pipelines end up shipping pictures of spinners.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import Settings, load_settings
from .flows import Flow, Step, get_flow

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


@dataclass
class CaptureResult:
    step_id: str
    path: str | None
    ok: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"step_id": self.step_id, "path": self.path, "ok": self.ok, "detail": self.detail}


class CaptureUnavailable(RuntimeError):
    """Playwright is not installed, or no browser has been downloaded."""


def _assert_target_allowed(settings: Settings) -> None:
    host = urlparse(settings.web_base_url).hostname or ""
    if host in LOCAL_HOSTS or settings.allow_remote_capture:
        return
    raise PermissionError(
        f"Refusing to capture against non-local host {host!r}. Screenshots taken "
        "against a real deployment can contain real applicant names and addresses. "
        "Set MEDIA_ALLOW_REMOTE=1 only if the target is a demo environment."
    )


def _login(page, settings: Settings) -> None:
    page.goto(f"{settings.web_base_url}/login", wait_until="networkidle")
    page.fill("input[type=email], input[name=email]", settings.demo_email)
    page.fill("input[type=password]", settings.demo_password)
    page.click("button[type=submit]")
    # Landing on any authenticated route is the signal; waiting for a
    # specific one couples capture to routing decisions.
    page.wait_for_url(lambda url: "/login" not in url, timeout=15_000)


def _apply_actions(page, step: Step) -> None:
    for action in step.actions:
        verb, *args = action
        if verb == "click":
            page.click(args[0])
        elif verb == "fill":
            page.fill(args[0], args[1])
        elif verb == "wait_ms":
            page.wait_for_timeout(int(args[0]))
        else:
            raise ValueError(f"Unknown capture action {verb!r} in step {step.id}")


def capture_flow(
    flow_key: str,
    settings: Settings | None = None,
    only_step: str | None = None,
) -> list[CaptureResult]:
    """
    Walk a flow, writing one PNG per step.

    Individual step failures are recorded and the run continues: one missing
    selector should not cost you the other seven shots, and a partial set
    with a clear reason beats an exception with none.
    """
    settings = settings or load_settings()
    flow: Flow = get_flow(flow_key)
    _assert_target_allowed(settings)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - depends on env
        raise CaptureUnavailable(
            "Playwright is not installed. `pip install playwright` then "
            "`playwright install chromium`."
        ) from exc

    output_dir = settings.output_dir / flow.key
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[CaptureResult] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": settings.viewport_width, "height": settings.viewport_height},
                device_scale_factor=settings.device_scale_factor,
            )
            page = context.new_page()

            if flow.role:
                _login(page, settings)

            for step in flow.steps:
                if only_step and step.id != only_step:
                    continue
                try:
                    # Theme is set the same way a user sets it, through the
                    # store's localStorage key - so captures exercise the
                    # real code path rather than a class toggle that could
                    # drift from it.
                    page.add_init_script(
                        "localStorage.setItem('housing_ecosystem_theme', %r)" % step.theme
                    )
                    page.goto(f"{settings.web_base_url}{step.path}", wait_until="networkidle")
                    _apply_actions(page, step)
                    page.wait_for_selector(step.wait_for, timeout=15_000)
                    destination = output_dir / f"{step.id}.png"
                    page.screenshot(path=str(destination), full_page=False)
                    results.append(CaptureResult(step.id, str(destination), True))
                    logger.info("captured %s -> %s", step.id, destination)
                except Exception as exc:
                    logger.warning("capture failed for %s: %s", step.id, exc)
                    results.append(CaptureResult(step.id, None, False, str(exc)))
        finally:
            browser.close()

    return results
