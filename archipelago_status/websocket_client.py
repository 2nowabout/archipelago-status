"""Minimal WebSocket client using only the Python standard library."""

from __future__ import annotations

import asyncio
import base64
import os
import ssl
import struct
from urllib.parse import urlparse


class WebSocketError(Exception):
    pass


class WebSocketClient:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer
        self._closed = False

    @classmethod
    async def connect(cls, url: str, timeout: float = 10) -> "WebSocketClient":
        parsed = urlparse(url)
        if parsed.scheme not in {"ws", "wss"}:
            raise WebSocketError(f"Unsupported server URL: {url}")
        host = parsed.hostname
        if not host:
            raise WebSocketError(f"Server URL is missing a host: {url}")
        port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        ssl_context = ssl.create_default_context() if parsed.scheme == "wss" else None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port, ssl=ssl_context, server_hostname=host if ssl_context else None),
                timeout=timeout,
            )
        except Exception as exc:
            raise WebSocketError(f"Could not reach {host}:{port}: {exc}") from exc

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        writer.write(request.encode("ascii"))
        await writer.drain()
        try:
            header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=timeout)
        except Exception as exc:
            writer.close()
            raise WebSocketError(f"Server did not complete the WebSocket handshake: {exc}") from exc
        header_text = header_bytes.decode("iso-8859-1", errors="replace")
        status_line = header_text.split("\r\n", 1)[0]
        if " 101 " not in status_line:
            writer.close()
            raise WebSocketError(f"Server refused the WebSocket handshake: {status_line}")
        return cls(reader, writer)

    async def send(self, message: str) -> None:
        if self._closed:
            raise WebSocketError("WebSocket is closed")
        payload = message.encode("utf-8")
        await self._write_frame(0x1, payload)

    async def recv(self) -> str:
        fragments: list[bytes] = []
        message_opcode = None
        while True:
            fin, opcode, payload = await self._read_frame()
            if opcode == 0x8:
                self._closed = True
                raise WebSocketError("Server closed the connection")
            if opcode == 0x9:
                await self._write_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode in {0x1, 0x2}:
                message_opcode = opcode
                fragments = [payload]
            elif opcode == 0x0:
                fragments.append(payload)
            else:
                continue
            if fin:
                data = b"".join(fragments)
                if message_opcode == 0x1:
                    return data.decode("utf-8")
                return data.decode("utf-8", errors="replace")

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._write_frame(0x8, b"")
        except Exception:
            pass
        self._writer.close()
        try:
            await self._writer.wait_closed()
        except Exception:
            pass

    async def _write_frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray()
        header.append(0x80 | opcode)
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self._writer.write(header + masked)
        await self._writer.drain()

    async def _read_frame(self) -> tuple[bool, int, bytes]:
        header = await self._reader.readexactly(2)
        fin = bool(header[0] & 0x80)
        opcode = header[0] & 0x0F
        masked = bool(header[1] & 0x80)
        length = header[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", await self._reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await self._reader.readexactly(8))[0]
        mask = await self._reader.readexactly(4) if masked else b""
        payload = await self._reader.readexactly(length)
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return fin, opcode, payload
