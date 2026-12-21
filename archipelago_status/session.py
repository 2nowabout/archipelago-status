"""Connect to an Archipelago server and keep the check board up to date."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from urllib.parse import urlparse

from .status import StatusBoard, render_message
from .websocket_client import WebSocketClient, WebSocketError


CLIENT_VERSION = {"class": "Version", "major": 0, "minor": 6, "build": 8}
STATUS_INTERVAL = 5.0
DEFAULT_DEATH_STORE = Path.home() / ".local" / "share" / "archipelago-status" / "deaths.json"
DEATH_KEY = "archipelago_status_deaths"


class SessionError(Exception):
    pass


def normalize_server(server: str) -> list[str]:
    value = server.strip()
    if not value:
        raise SessionError("Enter the server address.")
    if "://" not in value:
        host = value
        schemes = ["wss", "ws"] if _looks_public(host) else ["ws", "wss"]
        return [f"{scheme}://{host}" for scheme in schemes]
    parsed = urlparse(value)
    if parsed.scheme in {"ws", "wss"}:
        return [value]
    if parsed.scheme in {"http", "https"}:
        scheme = "wss" if parsed.scheme == "https" else "ws"
        return [f"{scheme}://{parsed.netloc}{parsed.path}"]
    raise SessionError("Server address must be host:port, ws://, or wss://.")


def parse_archipelago_uri(uri: str) -> dict[str, str]:
    text = uri.strip()
    if text.startswith("archipelago://"):
        text = text[len("archipelago://") :]
    slot = ""
    password = ""
    server = text
    if "@" in text:
        auth, server = text.rsplit("@", 1)
        if ":" in auth:
            slot, password = auth.split(":", 1)
        else:
            slot = auth
    return {"server": server, "slot": slot, "password": password}


def load_death_record(path: Path, seed_name: str, board: StatusBoard) -> dict[str, int]:
    if not seed_name or not path.is_file():
        return {}
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    record = stored.get(seed_name) or {}
    if isinstance(record, dict) and "counts" in record:
        board.seen_deaths.update(str(stamp) for stamp in record.get("seen") or [])
        counts = record.get("counts") or {}
    else:
        counts = record
    return {str(name): int(value) for name, value in counts.items()}


def save_death_record(path: Path, seed_name: str, board: StatusBoard) -> None:
    if not seed_name:
        return
    stored = {}
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stored = {}
    stored[seed_name] = {
        "counts": board.death_counts(),
        "seen": sorted(board.seen_deaths),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")


def _looks_public(host: str) -> bool:
    name = host.split(":", 1)[0].lower()
    return name not in {"localhost", "127.0.0.1", "::1"} and not name.startswith("192.168.") and not name.startswith("10.")


class StatusSession:
    def __init__(self, death_store: Path | None = None, publish_deaths: bool = False) -> None:
        self.board = StatusBoard()
        self.death_store = death_store or DEFAULT_DEATH_STORE
        self.publish_deaths = publish_deaths
        self.connected = False
        self.reconnecting = False
        self.server = ""
        self.slot = ""
        self._password = ""
        self._want_connection = False
        self._reconnect_task: asyncio.Task | None = None
        self.error = ""
        self.seed_name = ""
        self._socket: WebSocketClient | None = None
        self._task: asyncio.Task | None = None
        self._status_dirty = False
        self._awaiting_status = False
        self._status_ready = asyncio.Event()
        self._lock = asyncio.Lock()
        self._slot_info: dict = {}
        self._pending: list[dict] = []
        self.team = 0

    def snapshot(self) -> dict:
        board = self.board.snapshot()
        return {
            "connected": self.connected,
            "reconnecting": self.reconnecting,
            "server": self.server,
            "slot": self.slot,
            "seed_name": self.seed_name,
            "error": self.error,
            "players": board["players"],
            "overall": board["overall"],
        }

    async def connect(self, server: str, slot: str, password: str = "") -> None:
        slot = slot.strip()
        if not slot:
            raise SessionError("Enter the slot name to connect with.")
        await self.disconnect()
        self._want_connection = True
        self._password = password
        self.error = ""
        self.slot = slot
        last_error = "Could not connect."
        for url in normalize_server(server):
            try:
                await self._connect_url(url, slot, password)
                self.server = url
                return
            except Exception as exc:
                last_error = str(exc)
                await self._close_socket()
        self.connected = False
        self._want_connection = False
        self.error = last_error
        raise SessionError(last_error)

    async def disconnect(self) -> None:
        self._want_connection = False
        self.reconnecting = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            try:
                await self._reconnect_task
            except (asyncio.CancelledError, Exception):
                pass
            self._reconnect_task = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        await self._close_socket()
        self.connected = False

    async def _connect_url(self, url: str, slot: str, password: str) -> None:
        self._socket = await WebSocketClient.connect(url)
        room = await self._expect("RoomInfo")
        if room.get("password") and not password:
            raise SessionError("This room needs a password.")
        seed_name = str(room.get("seed_name") or "")
        if seed_name != self.seed_name:
            self.board.clear_deaths()
        self.seed_name = seed_name
        await self._send(
            [
                {
                    "cmd": "Connect",
                    "password": password or None,
                    "game": "",
                    "name": slot,
                    "uuid": str(uuid.uuid4()),
                    "version": CLIENT_VERSION,
                    "items_handling": 0,
                    "tags": ["Tracker", "DeathLink"],
                    "slot_data": False,
                }
            ]
        )
        connected = await self._expect("Connected", "ConnectionRefused")
        if connected.get("cmd") == "ConnectionRefused":
            errors = ", ".join(connected.get("errors") or ["connection refused"])
            raise SessionError(_explain_refusal(errors))
        self._apply_connected(connected)
        self.board.apply_death_counts(self._load_deaths())
        self.connected = True
        self.error = ""
        self._status_ready = asyncio.Event()
        self._task = asyncio.create_task(self._run())
        await self._sync_server_deaths()
        await self._request_status()
        try:
            await asyncio.wait_for(self._status_ready.wait(), timeout=8)
        except TimeoutError:
            self.error = "Connected, but the server did not return check counts for every player."

    async def _run(self) -> None:
        assert self._socket is not None
        refresher = asyncio.create_task(self._refresh_loop())
        try:
            while True:
                for packet in await self._next_packets():
                    await self._handle(packet)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.connected = False
            self.error = str(exc)
            if self._want_connection:
                self.reconnecting = True
                self.error = "Connection lost, reconnecting..."
                self._reconnect_task = asyncio.create_task(self._reconnect())
        finally:
            refresher.cancel()
            await self._close_socket()

    async def _reconnect(self) -> None:
        while self._want_connection and not self.connected:
            await asyncio.sleep(2)
            if not self._want_connection:
                return
            try:
                await self._connect_url(self.server, self.slot, self._password)
                self.reconnecting = False
                return
            except Exception as exc:
                self.connected = False
                self.reconnecting = True
                self.error = f"Reconnecting: {exc}"
                await self._close_socket()

    async def _refresh_loop(self) -> None:
        while self.connected:
            await asyncio.sleep(STATUS_INTERVAL)
            if self.connected:
                await self._request_status()

    async def _handle(self, packet: dict) -> None:
        cmd = packet.get("cmd")
        if cmd == "Connected":
            self._apply_connected(packet)
        elif cmd == "RoomUpdate" and (packet.get("players") or packet.get("slot_info")):
            if packet.get("slot_info"):
                self._slot_info = packet["slot_info"]
            self.board.set_roster(packet.get("players") or [], self._slot_info, self.team)
        elif cmd == "PrintJSON":
            await self._handle_print(packet)
        elif cmd == "Bounced":
            await self._handle_bounce(packet)
        elif cmd == "Retrieved":
            self._apply_server_deaths((packet.get("keys") or {}).get(DEATH_KEY))
        elif cmd == "SetReply" and packet.get("key") == DEATH_KEY:
            self._apply_server_deaths(packet.get("value"))

    async def _handle_print(self, packet: dict) -> None:
        kind = packet.get("type")
        text = render_message(packet.get("data") or [], self._slot_names())
        if "Player Status on team" in text:
            async with self._lock:
                self._awaiting_status = False
                if self._status_dirty:
                    self._status_dirty = False
                    await self._request_status()
                    return
                self.board.apply_status_text(text)
                self._status_ready.set()
            return
        if kind == "ItemSend":
            item = packet.get("item") or {}
            location = int(item.get("location") or 0)
            finder = int(item.get("player") or 0)
            if location > 0 and finder:
                self.board.note_check(finder)
                self._status_dirty = True
        elif kind in {"Release", "Collect", "Goal"}:
            self._status_dirty = True
            await self._request_status()

    async def _handle_bounce(self, packet: dict) -> None:
        tags = packet.get("tags") or []
        data = packet.get("data") or {}
        if "DeathLink" not in tags or not isinstance(data, dict):
            return
        source = str(data.get("source") or "")
        when = data.get("time")
        try:
            stamp = float(when) if when is not None else None
        except (TypeError, ValueError):
            stamp = None
        if self.board.note_death(source, stamp):
            self._save_deaths()
            await self._publish_deaths()

    async def _sync_server_deaths(self) -> None:
        await self._send(
            [
                {"cmd": "Get", "keys": [DEATH_KEY]},
                {"cmd": "SetNotify", "keys": [DEATH_KEY]},
            ]
        )
        if self.publish_deaths:
            await self._publish_deaths()

    async def _publish_deaths(self) -> None:
        if not self.publish_deaths or not self.seed_name or not self._socket:
            return
        await self._send(
            [
                {
                    "cmd": "Set",
                    "key": DEATH_KEY,
                    "default": {},
                    "want_reply": False,
                    "operations": [
                        {
                            "operation": "replace",
                            "value": {
                                "seed": self.seed_name,
                                "counts": self.board.death_counts(),
                                "seen": sorted(self.board.seen_deaths),
                            },
                        }
                    ],
                }
            ]
        )

    def _apply_server_deaths(self, value) -> None:
        if not isinstance(value, dict):
            return
        seed = value.get("seed")
        if seed and seed != self.seed_name:
            return
        counts = value.get("counts") or {}
        if not isinstance(counts, dict):
            return
        self.board.seen_deaths.update(str(stamp) for stamp in value.get("seen") or [])
        self.board.apply_death_counts({str(name): int(count) for name, count in counts.items()})
        self._save_deaths()

    def _load_deaths(self) -> dict[str, int]:
        return load_death_record(self.death_store, self.seed_name, self.board)

    def _save_deaths(self) -> None:
        save_death_record(self.death_store, self.seed_name, self.board)

    def _apply_connected(self, packet: dict) -> None:
        self._slot_info = packet.get("slot_info") or {}
        self.team = int(packet.get("team") or 0)
        self.board.set_roster(packet.get("players") or [], self._slot_info, self.team)
        team = self.team
        slot = int(packet.get("slot") or 0)
        checked = packet.get("checked_locations") or []
        missing = packet.get("missing_locations") or []
        player = self.board.players.get(slot)
        if player and int(packet.get("team") or 0) == team:
            player.checked = len(checked)
            player.total = len(checked) + len(missing)

    async def _request_status(self) -> None:
        if not self._socket or self._awaiting_status:
            return
        self._awaiting_status = True
        self._status_dirty = False
        await self._send([{"cmd": "Say", "text": "!status"}])
        asyncio.create_task(self._status_timeout())

    async def _status_timeout(self) -> None:
        await asyncio.sleep(6)
        if self._awaiting_status:
            self._awaiting_status = False

    async def _expect(self, *commands: str) -> dict:
        assert self._socket is not None
        deadline = asyncio.get_running_loop().time() + 10
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise SessionError("Timed out waiting for the Archipelago server.")
            packets = await asyncio.wait_for(self._next_packets(), timeout=remaining)
            for index, packet in enumerate(packets):
                if packet.get("cmd") in commands:
                    self._pending = packets[index + 1 :]
                    return dict(packet)
                else:
                    await self._handle(packet)

    async def _next_packets(self) -> list[dict]:
        if self._pending:
            packets = self._pending
            self._pending = []
            return packets
        assert self._socket is not None
        raw = await self._socket.recv()
        decoded = json.loads(raw)
        if not isinstance(decoded, list):
            raise SessionError("The server sent a packet this client could not read.")
        return decoded

    async def _send(self, packets: list[dict]) -> None:
        if not self._socket:
            raise SessionError("Not connected.")
        await self._socket.send(json.dumps(packets))

    async def _close_socket(self) -> None:
        if self._socket:
            await self._socket.close()
            self._socket = None

    def _slot_names(self) -> dict[int, str]:
        return {slot: player.name for slot, player in self.board.players.items()}


def _explain_refusal(errors: str) -> str:
    if "InvalidSlot" in errors:
        return "That slot name is not in this room."
    if "InvalidPassword" in errors:
        return "The room password is wrong."
    if "InvalidGame" in errors:
        return "The server rejected the tracker connection for that slot."
    if "IncompatibleVersion" in errors:
        return "This server is not compatible with the status client."
    return f"Server refused the connection: {errors}"
