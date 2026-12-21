"""Archipelago Status: a client-only APWorld for self-hosted rooms."""

from __future__ import annotations


def _register_launcher_component() -> None:
    try:
        from worlds.LauncherComponents import Component, Type, components, launch
    except ImportError:
        return

    def run_client(*args: str) -> None:
        from .app import launch_app

        launch(launch_app, name="Archipelago Status", args=args)

    if any(getattr(component, "display_name", None) == "Archipelago Status" for component in components):
        return

    components.append(
        Component(
            "Archipelago Status",
            func=run_client,
            component_type=Type.CLIENT,
            supports_uri=True,
        )
    )


_register_launcher_component()
