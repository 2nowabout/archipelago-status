"""Keep the death count on the server machine, even when the status page is closed."""

from __future__ import annotations

import argparse
import asyncio

from .session import SessionError, StatusSession


async def run_counter(server: str, slot: str, password: str = "") -> None:
    session = StatusSession(publish_deaths=True)
    await session.connect(server, slot, password)
    print(f"Death counter connected to {session.server} as {session.slot}.")
    print("Leave this running while the room is up. The status client reads the count from the server.")
    try:
        while True:
            await asyncio.sleep(5)
            if session.reconnecting:
                print(session.error)
            elif not session.connected and session.error:
                print(session.error)
    finally:
        await session.disconnect()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Keep Archipelago death counts on the server.")
    parser.add_argument("--server", required=True, help="Server address, for example 127.0.0.1:38281")
    parser.add_argument("--slot", required=True, help="Any slot name from the room")
    parser.add_argument("--password", default="", help="Room password, if the room has one")
    args = parser.parse_args(argv)
    try:
        asyncio.run(run_counter(args.server, args.slot, args.password))
    except SessionError as exc:
        raise SystemExit(str(exc)) from exc
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
