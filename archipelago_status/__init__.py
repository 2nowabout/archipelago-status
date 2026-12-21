"""Archipelago Status: a client-only APWorld for self-hosted rooms."""

from __future__ import annotations


def _register_world() -> None:
    try:
        from worlds.AutoWorld import World
    except ImportError:
        return

    class StatusWorld(World):
        """Hidden world so the launcher can load this APWorld the same way as Universal Tracker."""

        game = "Archipelago Status"
        hidden = True
        item_name_to_id = {}
        location_name_to_id = {}


def _register_launcher_component() -> None:
    try:
        from worlds.LauncherComponents import Component, Type, components, launch
    except ImportError:
        return

    def run_client(*args: str) -> None:
        from .client import launch_status_client

        launch(launch_status_client, name="Archipelago Status", args=args)

    if any(getattr(component, "display_name", None) == "Archipelago Status" for component in components):
        return

    components.append(
        Component(
            "Archipelago Status",
            func=run_client,
            component_type=Type.CLIENT,
            supports_uri=True,
            description="Open the standard client window and track every player's checks.",
        )
    )


_register_world()
_register_launcher_component()
