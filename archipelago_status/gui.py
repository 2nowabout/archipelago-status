"""Tracker tab for the standard Archipelago client window."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .client import StatusContext


def build_status_manager():
    from kivy.clock import Clock
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.widget import Widget
    from kvui import GameManager

    class TrackerPage(BoxLayout):
        def __init__(self, ctx: "StatusContext", **kwargs) -> None:
            super().__init__(orientation="vertical", **kwargs)
            self.ctx = ctx
            self._signature = None
            self.header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(36))
            self.players_label = _header_label("Players: 0")
            self.checks_label = _header_label("Checks: 0/0")
            self.deaths_label = _header_label("Deaths: 0")
            self.header.add_widget(self.players_label)
            self.header.add_widget(self.checks_label)
            self.header.add_widget(self.deaths_label)
            self.add_widget(self.header)
            self.add_widget(_divider())
            from kivy.uix.gridlayout import GridLayout
            from kivy.uix.scrollview import ScrollView

            self.rows = GridLayout(cols=1, spacing=dp(4), padding=dp(8), size_hint_y=None)
            self.rows.bind(minimum_height=self.rows.setter("height"))
            scroll = ScrollView()
            scroll.add_widget(self.rows)
            self.add_widget(scroll)
            Clock.schedule_interval(self.refresh, 0.4)

        def refresh(self, _dt) -> None:
            snapshot = self.ctx.board.snapshot()
            lines = _tracker_lines(self.ctx.status_message, snapshot)
            signature = tuple(lines)
            if signature == self._signature:
                return
            self._signature = signature
            overall = snapshot["overall"]
            self.players_label.text = f"Players: {len(snapshot['players'])}"
            self.checks_label.text = (
                f"Checks: {overall['checked']}/{overall['total']} ({overall['percent']:.1f}%)"
            )
            self.deaths_label.text = f"Deaths: {overall['deaths']}"
            from kivy.uix.label import Label

            self.rows.clear_widgets()
            for line in lines:
                label = Label(
                    text=line,
                    size_hint_y=None,
                    height=dp(24),
                    halign="left",
                    valign="middle",
                    color=(0.92, 0.93, 0.95, 1),
                )
                label.bind(size=lambda widget, _size: setattr(widget, "text_size", widget.size))
                self.rows.add_widget(label)

    class StatusManager(GameManager):
        base_title = "Archipelago Status"
        ctx: "StatusContext"

        def build(self):
            container = super().build()
            self.tracker_page = TrackerPage(self.ctx)
            self.tracker_tab = self.add_client_tab("Tracker", self.tracker_page)
            return container

    return StatusManager


def _header_label(text: str):
    try:
        from kivymd.uix.label import MDLabel

        return MDLabel(text=text, halign="center")
    except ImportError:
        from kivy.uix.label import Label

        return Label(text=text, halign="center")


def _divider() -> Widget:
    try:
        from kivy.metrics import dp
        from kivymd.uix.divider import MDDivider

        return MDDivider(size_hint_y=None, height=dp(1))
    except ImportError:
        from kivy.metrics import dp

        return Widget(size_hint_y=None, height=dp(1))


def _tracker_lines(message: str, snapshot: dict) -> list[str]:
    lines = [message]
    players = snapshot["players"]
    if not players:
        lines.append("Every player in the room is listed here after you connect.")
        return lines
    for player in players:
        presence = "Connected" if player["connected"] else "Offline"
        game = player["game"] or "Unknown game"
        lines.append(
            f"{player['name']}  {game}  {player['checked']}/{player['total']}  "
            f"{player['percent']:.1f}%  {presence}  {_death_label(player['deaths'])}"
        )
    return lines


def _death_label(value: int) -> str:
    deaths = int(value or 0)
    return "1 death" if deaths == 1 else f"{deaths} deaths"
