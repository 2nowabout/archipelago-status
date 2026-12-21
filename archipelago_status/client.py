"""Archipelago Status client window, using the same CommonClient UI as other worlds."""

from __future__ import annotations

import asyncio
from argparse import Namespace

from .gui import build_status_manager
from .session import DEATH_KEY, DEFAULT_DEATH_STORE, load_death_record, save_death_record
from .status import StatusBoard, render_message


def launch_status_client(*args: str) -> None:
    import colorama
    from CommonClient import get_base_parser, handle_url_arg

    parser = get_base_parser(description="Show every player's checks for a self-hosted Archipelago room.")
    parser.add_argument("--name", default=None, help="Slot name to connect as.")
    parser.add_argument("url", nargs="?", help="Archipelago connection url")
    launch_args = handle_url_arg(parser.parse_args(args), parser=parser)
    colorama.just_fix_windows_console()
    asyncio.run(main(launch_args))
    colorama.deinit()


async def main(args: Namespace) -> None:
    from CommonClient import gui_enabled, server_loop

    if not gui_enabled:
        raise RuntimeError("Archipelago Status needs the client window.")

    if StatusContext is None:
        raise RuntimeError("Archipelago Status must be opened from the Archipelago launcher.")
    ctx = StatusContext(args.connect, args.password)
    ctx.auth = args.name
    ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
    ctx.run_gui()
    ctx.run_cli()
    await ctx.exit_event.wait()
    await ctx.shutdown()


def _context_class():
    from CommonClient import CommonContext, logger

    class StatusContext(CommonContext):
        tags = {"Tracker", "DeathLink"}
        game = ""
        items_handling = 0
        want_slot_data = False

        def __init__(self, server_address=None, password=None) -> None:
            super().__init__(server_address, password)
            self.board = StatusBoard()
            self.death_store = DEFAULT_DEATH_STORE
            self.status_message = "Enter the server address, then connect."
            self._awaiting_status = False
            self._status_ready = False

        def make_gui(self):
            return build_status_manager()

        async def server_auth(self, password_requested: bool = False) -> None:
            if password_requested and not self.password:
                await super().server_auth(password_requested)
            await self.get_username()
            await self.send_connect(game="")

        def on_package(self, cmd: str, args: dict) -> None:
            if cmd == "Connected":
                self._on_connected(args)
            elif cmd == "RoomUpdate" and (args.get("players") or args.get("slot_info")):
                self._refresh_roster(args.get("players"), args.get("slot_info"))
            elif cmd == "PrintJSON":
                self._on_print(args)
            elif cmd == "Bounced":
                self._on_bounce(args)
            elif cmd == "Retrieved":
                self._apply_server_deaths((args.get("keys") or {}).get(DEATH_KEY))
            elif cmd == "SetReply" and args.get("key") == DEATH_KEY:
                self._apply_server_deaths(args.get("value"))

        def _on_connected(self, args: dict) -> None:
            seed_name = self.server_seed_name or ""
            if seed_name and self.board.players and seed_name != getattr(self, "_loaded_seed", ""):
                self.board.clear_deaths()
            self._loaded_seed = seed_name
            self.board.clear_checks()
            self._status_ready = False
            self._awaiting_status = False
            self._refresh_roster(args.get("players"), args.get("slot_info") or self.slot_info)
            slot = int(args.get("slot") or 0)
            player = self.board.players.get(slot)
            if player:
                checked = args.get("checked_locations") or []
                missing = args.get("missing_locations") or []
                player.checked = len(checked)
                player.total = len(checked) + len(missing)
            self.board.apply_death_counts(load_death_record(self.death_store, seed_name, self.board))
            self.status_message = f"Connected as {self.auth}. Asking the server for every player's checks."
            asyncio.create_task(self._after_connect())

        async def _after_connect(self) -> None:
            try:
                await self.send_msgs(
                    [
                        {"cmd": "Get", "keys": [DEATH_KEY]},
                        {"cmd": "SetNotify", "keys": [DEATH_KEY]},
                    ]
                )
                await self._request_status()
            except Exception as exc:
                logger.exception(exc)
                self.status_message = str(exc)

        async def _request_status(self) -> None:
            if not self.server or self._awaiting_status:
                return
            self._awaiting_status = True
            await self.send_msgs([{"cmd": "Say", "text": "!status"}])
            asyncio.create_task(self._status_timeout())

        async def _status_timeout(self) -> None:
            await asyncio.sleep(6)
            if self._awaiting_status:
                self._awaiting_status = False
                self._status_ready = True
                if not any(player.total for player in self.board.players.values()):
                    self.status_message = "Connected, but the server did not return check counts for every player."

        def _on_print(self, args: dict) -> None:
            text = render_message(args.get("data") or [], self._slot_names())
            kind = args.get("type")
            if "Player Status on team" not in text:
                if kind == "ItemSend":
                    location, finder = _item_check(args.get("item"))
                    if location > 0 and finder:
                        if self._status_ready:
                            self.board.note_check(finder, location)
                            self._refresh_status_message()
                        else:
                            self.board.remember_check(finder, location)
                elif kind in {"Join", "Part"}:
                    slot = int(args.get("slot") or 0)
                    if slot:
                        self.board.note_presence(slot, kind == "Join")
                elif kind == "Goal":
                    slot = int(args.get("slot") or 0)
                    player = self.board.players.get(slot)
                    if player:
                        player.finished = True
                return
            self._awaiting_status = False
            self._status_ready = True
            self.board.apply_status_text(text)
            self._refresh_status_message()

        def _refresh_status_message(self) -> None:
            snapshot = self.board.snapshot()["overall"]
            self.status_message = (
                f"Connected. {snapshot['percent']:.1f}% "
                f"({snapshot['checked']}/{snapshot['total']}), "
                f"{_death_count(snapshot['deaths'])}."
            )

        def _on_bounce(self, args: dict) -> None:
            tags = args.get("tags") or []
            data = args.get("data") or {}
            if "DeathLink" not in tags or not isinstance(data, dict):
                return
            source = str(data.get("source") or "")
            when = data.get("time")
            try:
                stamp = float(when) if when is not None else None
            except (TypeError, ValueError):
                stamp = None
            if self.board.note_death(source, stamp):
                save_death_record(self.death_store, self.server_seed_name or "", self.board)

        def _apply_server_deaths(self, value) -> None:
            if not isinstance(value, dict):
                return
            seed = value.get("seed")
            if seed and self.server_seed_name and seed != self.server_seed_name:
                return
            counts = value.get("counts") or {}
            if not isinstance(counts, dict):
                return
            self.board.seen_deaths.update(str(stamp) for stamp in value.get("seen") or [])
            self.board.apply_death_counts({str(name): int(count) for name, count in counts.items()})
            save_death_record(self.death_store, self.server_seed_name or "", self.board)

        def _refresh_roster(self, players, slot_info) -> None:
            info = slot_info if slot_info is not None else self.slot_info
            roster = players
            if roster is None:
                roster = []
            self.board.set_roster(roster or [], info or {}, int(self.team or 0))

        def _slot_names(self) -> dict[int, str]:
            return {slot: player.name for slot, player in self.board.players.items()}

    return StatusContext


def _death_count(value: int) -> str:
    deaths = int(value or 0)
    return "1 death" if deaths == 1 else f"{deaths} deaths"


def _item_check(item) -> tuple[int, int]:
    if isinstance(item, dict):
        return int(item.get("location") or 0), int(item.get("player") or 0)
    location = getattr(item, "location", None)
    player = getattr(item, "player", None)
    if location is not None and player is not None:
        return int(location), int(player)
    if isinstance(item, (list, tuple)) and len(item) >= 3:
        return int(item[1]), int(item[2])
    return 0, 0


def __getattr__(name: str):
    if name == "StatusContext":
        return _context_class()
    raise AttributeError(name)


# Built on import only when Archipelago's client libraries are present, which is
# the case when the launcher starts this module.
try:
    StatusContext = _context_class()
except ImportError:
    StatusContext = None
