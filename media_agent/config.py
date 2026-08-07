"""
Media agent configuration.

Same posture as the other agents in this repo: everything from the
environment, nothing hardcoded, and destructive-ish behaviour (writing image
files, calling a running app) gated behind explicit settings.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # The running web app the capture service drives. NOT the API - Playwright
    # navigates the user-facing UI, so this is Vite in dev or the built site
    # behind the ingress in a deployment.
    web_base_url: str
    # Where captured PNGs land.
    output_dir: Path
    # Demo credentials used for flows that need a session. These are the
    # seeded @example.invalid accounts, never real ones - a screenshot run
    # signs in and clicks around, and pointing it at a real staff account
    # would put real applicant names and addresses into promotional images.
    demo_email: str
    demo_password: str
    # Vertical device frame. Captures at the target aspect so the video
    # generator never has to crop and guess what matters in the shot.
    viewport_width: int
    viewport_height: int
    device_scale_factor: int
    # Refuse to capture against a non-local host unless explicitly allowed.
    allow_remote_capture: bool


def load_settings() -> Settings:
    return Settings(
        web_base_url=os.environ.get("MEDIA_WEB_BASE_URL", "http://localhost:5173"),
        output_dir=Path(os.environ.get("MEDIA_OUTPUT_DIR", "media_output")),
        demo_email=os.environ.get("MEDIA_DEMO_EMAIL", "director@example.invalid"),
        demo_password=os.environ.get("MEDIA_DEMO_PASSWORD", "demo1234"),
        viewport_width=int(os.environ.get("MEDIA_VIEWPORT_WIDTH", "1080")),
        viewport_height=int(os.environ.get("MEDIA_VIEWPORT_HEIGHT", "1920")),
        device_scale_factor=int(os.environ.get("MEDIA_DEVICE_SCALE", "1")),
        allow_remote_capture=os.environ.get("MEDIA_ALLOW_REMOTE", "").lower()
        in ("1", "true", "yes"),
    )
