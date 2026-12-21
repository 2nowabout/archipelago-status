"""Parse Archipelago !status replies and keep per-slot check counts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


STATUS_LINE = re.compile(
    r"^(?P<name>.+) has (?P<connections>\d+) connections?"
    r"(?: \d+ of which are tagged .+)?"
    r"(?P<state> and has finished\.| and is ready\.|\.) "
    r"\((?P<checked>\d+)/(?P<total>\d+)\)$"
)
STATUS_HEADER = re.compile(r"^Player Status on team \d+:$")


@dataclass
class PlayerChecks:
    slot: int
    name: str
    team: int = 0
    game: str = ""
    checked: int = 0
    total: int = 0
    connections: int = 0
    deaths: int = 0
    finished: bool = False
    ready: bool = False

    @property
    def percent(self) -> float:
        if self.total <= 0:
            return 0.0
        return round(self.checked / self.total * 100, 1)

    def as_dict(self) -> dict:
        return {
            "team": self.team,
            "slot": self.slot,
            "name": self.name,
            "game": self.game,
            "checked": self.checked,
            "total": self.total,
            "percent": self.percent,
            "connections": self.connections,
            "connected": self.connections > 0,
            "deaths": self.deaths,
            "finished": self.finished,
            "ready": self.ready,
        }


@dataclass
class StatusBoard:
    players: dict[int, PlayerChecks] = field(default_factory=dict)
    names: dict[str, int] = field(default_factory=dict)
    seen_deaths: set[str] = field(default_factory=set)
    seen_checks: set[tuple[int, int]] = field(default_factory=set)

    def set_roster(self, players: list, slot_info: dict, team: int = 0) -> None:
        """Keep every player slot on this team, including people who are offline."""
        by_slot: dict[int, tuple[str, str]] = {}
        for raw in players or []:
            player_team, slot, display, original = _player_fields(raw)
            if player_team != team:
                continue
            by_slot[slot] = (display, original)

        slots = set(by_slot)
        for key in slot_info or {}:
            slots.add(int(key))

        roster: dict[int, PlayerChecks] = {}
        names: dict[str, int] = {}
        for slot in sorted(slots):
            info_name, game, slot_type = _slot_fields(_lookup(slot_info, slot))
            if slot_type != 1:
                continue
            display, original = by_slot.get(slot, ("", ""))
            name = display or info_name or original or f"Player {slot}"
            previous = self.players.get(slot)
            roster[slot] = PlayerChecks(
                slot=slot,
                name=name,
                team=team,
                game=str(game or (previous.game if previous else "")),
                checked=previous.checked if previous else 0,
                total=previous.total if previous else 0,
                connections=previous.connections if previous else 0,
                deaths=previous.deaths if previous else 0,
                finished=previous.finished if previous else False,
                ready=previous.ready if previous else False,
            )
            for label in {name, display, original, info_name}:
                if label:
                    names[str(label)] = slot
        self.players = roster
        self.names = names

    def apply_status_text(self, text: str) -> bool:
        updated = False
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or STATUS_HEADER.match(line):
                continue
            match = STATUS_LINE.match(line)
            if not match:
                continue
            reported = match.group("name")
            slot = self.names.get(reported)
            if slot is None:
                slot = next((known for label, known in self.names.items() if label.casefold() == reported.casefold()), None)
            if slot is None:
                slot = self._slot_for_unknown_name(reported)
            player = self.players.get(slot) if slot is not None else None
            if player is None:
                continue
            player.checked = int(match.group("checked"))
            player.total = int(match.group("total"))
            player.connections = int(match.group("connections"))
            state = match.group("state")
            player.finished = state == " and has finished."
            player.ready = state == " and is ready."
            updated = True
        return updated

    def note_death(self, source: str, when: float | None = None) -> bool:
        name = (source or "").strip()
        if not name:
            return False
        stamp = f"{name.casefold()}|{when}" if when is not None else ""
        if stamp and stamp in self.seen_deaths:
            return False
        slot = self._slot_for_name(name)
        if slot is None:
            slot = self._slot_for_unknown_name(name)
        player = self.players.get(slot) if slot is not None else None
        if player is None:
            return False
        player.deaths += 1
        if stamp:
            self.seen_deaths.add(stamp)
        return True

    def death_counts(self) -> dict[str, int]:
        return {player.name: player.deaths for player in self.players.values() if player.deaths}

    def apply_death_counts(self, counts: dict[str, int]) -> None:
        for name, deaths in counts.items():
            slot = self._slot_for_name(name)
            if slot is None:
                continue
            self.players[slot].deaths = max(self.players[slot].deaths, int(deaths))

    def clear_deaths(self) -> None:
        for player in self.players.values():
            player.deaths = 0
        self.seen_deaths.clear()

    def note_check(self, slot: int, location: int | None = None) -> bool:
        player = self.players.get(slot)
        if player is None:
            return False
        if location is not None:
            key = (slot, location)
            if key in self.seen_checks:
                return False
            self.seen_checks.add(key)
        player.checked += 1
        if player.total and player.checked > player.total:
            player.checked = player.total
        return True

    def remember_check(self, slot: int, location: int) -> None:
        if location > 0:
            self.seen_checks.add((slot, location))

    def clear_checks(self) -> None:
        self.seen_checks.clear()

    def note_presence(self, slot: int, connected: bool) -> None:
        player = self.players.get(slot)
        if player is None:
            return
        if connected:
            player.connections = max(player.connections, 1)
        else:
            player.connections = 0

    def snapshot(self) -> dict:
        players = [self.players[slot].as_dict() for slot in sorted(self.players)]
        checked = sum(player["checked"] for player in players)
        total = sum(player["total"] for player in players)
        deaths = sum(player["deaths"] for player in players)
        percent = round(checked / total * 100, 1) if total else 0.0
        return {
            "players": players,
            "overall": {"checked": checked, "total": total, "percent": percent, "deaths": deaths},
        }

    def _slot_for_name(self, name: str) -> int | None:
        slot = self.names.get(name)
        if slot is not None:
            return slot
        folded = name.casefold()
        for label, known in self.names.items():
            if label.casefold() == folded:
                return known
        return None

    def _slot_for_unknown_name(self, name: str) -> int | None:
        slot = len(self.players) + 1
        while slot in self.players:
            slot += 1
        self.players[slot] = PlayerChecks(slot=slot, name=name)
        self.names[name] = slot
        return slot


def _lookup(mapping: dict, slot: int):
    if not mapping:
        return {}
    if slot in mapping:
        return mapping[slot]
    return mapping.get(str(slot), {})


def _player_fields(player) -> tuple[int, int, str, str]:
    if isinstance(player, dict):
        name = str(player.get("name") or "")
        alias = str(player.get("alias") or name)
        return int(player.get("team") or 0), int(player["slot"]), alias, name
    team, slot, alias, name = player[0], player[1], player[2], player[3]
    return int(team), int(slot), str(alias or name), str(name)


def _slot_fields(info) -> tuple[str, str, int]:
    if isinstance(info, dict):
        return str(info.get("name") or ""), str(info.get("game") or ""), int(info.get("type", 1))
    name = getattr(info, "name", None)
    game = getattr(info, "game", None)
    slot_type = getattr(info, "type", None)
    if name is not None or game is not None or slot_type is not None:
        return str(name or ""), str(game or ""), int(1 if slot_type is None else slot_type)
    if isinstance(info, (list, tuple)) and len(info) >= 3:
        return str(info[0] or ""), str(info[1] or ""), int(info[2])
    return "", "", 1


def render_message(parts: list[dict], slot_names: dict[int, str] | None = None) -> str:
    names = slot_names or {}
    chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            chunks.append(str(part))
            continue
        kind = part.get("type") or "text"
        text = part.get("text") or ""
        if kind == "player_id":
            try:
                chunks.append(names.get(int(text), text))
            except ValueError:
                chunks.append(text)
        else:
            chunks.append(text)
    return "".join(chunks)
