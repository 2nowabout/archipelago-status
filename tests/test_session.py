import asyncio
import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from archipelago_status.session import StatusSession


GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

PLAYERS = [
    {"class": "NetworkPlayer", "team": 0, "slot": 1, "alias": "Aggy", "name": "Aggy"},
    {"class": "NetworkPlayer", "team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"},
    {"class": "NetworkPlayer", "team": 0, "slot": 3, "alias": "MrKravz", "name": "MrKravz"},
]
SLOT_INFO = {
    "1": {"class": "NetworkSlot", "name": "Aggy", "game": "Pokemon Emerald", "type": 1, "group_members": []},
    "2": {"class": "NetworkSlot", "name": "LobosNR", "game": "A Link to the Past", "type": 1, "group_members": []},
    "3": {"class": "NetworkSlot", "name": "MrKravz", "game": "Super Metroid", "type": 1, "group_members": []},
}
STATUS = (
    "Player Status on team 0:\n"
    "Aggy has 1 connection. (105/7039)\n"
    "LobosNR has 0 connections. (10/319)\n"
    "MrKravz has 1 connection. (0/132)"
)


class MockArchipelago:
    def __init__(self):
        self.server = None
        self.port = 0
        self.checks = {2: 10}
        self.tags = []
        self.store = {}
        self.send_deaths = True

    async def start(self):
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def close(self):
        self.server.close()
        await self.server.wait_closed()

    async def _handle(self, reader, writer):
        header = await reader.readuntil(b"\r\n\r\n")
        key = ""
        for line in header.decode("ascii").split("\r\n"):
            if line.lower().startswith("sec-websocket-key:"):
                key = line.split(":", 1)[1].strip()
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")
        writer.write(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                "\r\n"
            ).encode("ascii")
        )
        await writer.drain()
        await _send(writer, [{"cmd": "RoomInfo", "password": False, "seed_name": "TESTSEED"}])
        try:
            while True:
                raw = await _recv(reader)
                if raw is None:
                    break
                message = json.loads(raw)
                for packet in message:
                    if packet.get("cmd") == "Connect":
                        self.tags = packet.get("tags") or []
                        await _send(
                            writer,
                            [
                                {
                                    "cmd": "Connected",
                                    "team": 0,
                                    "slot": 1,
                                    "players": PLAYERS,
                                    "missing_locations": [1, 2, 3],
                                    "checked_locations": [4],
                                    "slot_info": SLOT_INFO,
                                }
                            ],
                        )
                    elif packet.get("cmd") == "Set":
                        value = packet.get("default")
                        for operation in packet.get("operations") or []:
                            if operation.get("operation") == "replace":
                                value = operation.get("value")
                        self.store[packet.get("key")] = value
                    elif packet.get("cmd") == "Get":
                        await _send(
                            writer,
                            [{"cmd": "Retrieved", "keys": {key: self.store.get(key) for key in packet.get("keys") or []}}],
                        )
                    elif packet.get("cmd") == "SetNotify":
                        pass
                    elif packet.get("cmd") == "Say" and packet.get("text") == "!status":
                        await _send(
                            writer,
                            [{"cmd": "PrintJSON", "type": "CommandResult", "data": [{"text": STATUS}]}],
                        )
                        await _send(
                            writer,
                            [
                                {
                                    "cmd": "PrintJSON",
                                    "type": "ItemSend",
                                    "item": {"item": 1, "location": 50, "player": 2, "flags": 0},
                                    "receiving": 1,
                                    "data": [{"text": "check"}],
                                }
                            ],
                        )
                        self.checks[2] = 11
                        if "DeathLink" in self.tags and self.send_deaths:
                            await _send(
                                writer,
                                [
                                    {
                                        "cmd": "Bounced",
                                        "tags": ["DeathLink"],
                                        "data": {
                                            "time": 100.0,
                                            "source": "LobosNR",
                                            "cause": "LobosNR died.",
                                        },
                                    }
                                ],
                            )
                            await _send(
                                writer,
                                [
                                    {
                                        "cmd": "Bounced",
                                        "tags": ["DeathLink"],
                                        "data": {
                                            "time": 100.0,
                                            "source": "LobosNR",
                                            "cause": "LobosNR died.",
                                        },
                                    }
                                ],
                            )
                            await _send(
                                writer,
                                [
                                    {
                                        "cmd": "Bounced",
                                        "tags": ["DeathLink"],
                                        "data": {"time": 140.0, "source": "MrKravz"},
                                    }
                                ],
                            )
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()


async def _recv(reader):
    header = await reader.readexactly(2)
    opcode = header[0] & 0x0F
    masked = bool(header[1] & 0x80)
    length = header[1] & 0x7F
    if length == 126:
        length = int.from_bytes(await reader.readexactly(2), "big")
    elif length == 127:
        length = int.from_bytes(await reader.readexactly(8), "big")
    mask = await reader.readexactly(4) if masked else b""
    payload = await reader.readexactly(length)
    if masked:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    if opcode == 0x8:
        return None
    return payload.decode("utf-8")


async def _send(writer, packets):
    payload = json.dumps(packets).encode("utf-8")
    header = bytearray([0x81])
    if len(payload) < 126:
        header.append(len(payload))
    else:
        header.append(126)
        header.extend(len(payload).to_bytes(2, "big"))
    writer.write(header + payload)
    await writer.drain()


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_connect_lists_every_player_not_only_the_local_slot(self):
        mock = MockArchipelago()
        await mock.start()
        store = Path(tempfile.mkdtemp()) / "deaths.json"
        session = StatusSession(death_store=store)
        try:
            await session.connect(f"127.0.0.1:{mock.port}", "Aggy")
            await asyncio.sleep(0.2)
            snapshot = session.snapshot()
            names = [player["name"] for player in snapshot["players"]]
            self.assertEqual(names, ["Aggy", "LobosNR", "MrKravz"])
            by_name = {player["name"]: player for player in snapshot["players"]}
            self.assertEqual(by_name["Aggy"]["total"], 7039)
            self.assertEqual(by_name["LobosNR"]["checked"], 11)
            self.assertEqual(by_name["LobosNR"]["total"], 319)
            self.assertEqual(by_name["MrKravz"]["total"], 132)
            self.assertEqual(snapshot["overall"]["total"], 7490)
            self.assertIn("DeathLink", mock.tags)
            self.assertEqual(by_name["Aggy"]["deaths"], 0)
            self.assertEqual(by_name["LobosNR"]["deaths"], 1)
            self.assertEqual(by_name["MrKravz"]["deaths"], 1)
            self.assertEqual(snapshot["overall"]["deaths"], 2)
            await session.disconnect()

            restarted = StatusSession(death_store=store)
            try:
                await restarted.connect(f"127.0.0.1:{mock.port}", "Aggy")
                await asyncio.sleep(0.2)
                restored = {player["name"]: player["deaths"] for player in restarted.snapshot()["players"]}
                self.assertEqual(restored["LobosNR"], 1)
                self.assertEqual(restored["MrKravz"], 1)
            finally:
                await restarted.disconnect()
        finally:
            await session.disconnect()
            await mock.close()

    async def test_server_counter_keeps_deaths_for_a_later_status_client(self):
        mock = MockArchipelago()
        await mock.start()
        store = Path(tempfile.mkdtemp()) / "deaths.json"
        counter = StatusSession(death_store=store, publish_deaths=True)
        viewer_store = Path(tempfile.mkdtemp()) / "viewer-deaths.json"
        viewer = StatusSession(death_store=viewer_store)
        try:
            await counter.connect(f"127.0.0.1:{mock.port}", "Aggy")
            await asyncio.sleep(0.2)
            self.assertEqual(mock.store["archipelago_status_deaths"]["counts"]["LobosNR"], 1)
            await counter.disconnect()
            mock.send_deaths = False
            await viewer.connect(f"127.0.0.1:{mock.port}", "Aggy")
            await asyncio.sleep(0.2)
            deaths = {player["name"]: player["deaths"] for player in viewer.snapshot()["players"]}
            self.assertEqual(deaths["LobosNR"], 1)
            self.assertEqual(deaths["MrKravz"], 1)
        finally:
            await viewer.disconnect()
            await counter.disconnect()
            await mock.close()


if __name__ == "__main__":
    unittest.main()
