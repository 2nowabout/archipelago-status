"""Open the Archipelago Status client window."""

from __future__ import annotations

from .client import launch_status_client


def launch_app(*args: str) -> None:
    launch_status_client(*args)
