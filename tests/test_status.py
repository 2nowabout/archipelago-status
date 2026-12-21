import unittest

from archipelago_status.status import StatusBoard, render_message


STATUS = """Player Status on team 0:
Aggy has 2 connections. (105/7039)
LobosNR has 0 connections. (10/319)
MrKravz has 1 connection and has finished. (132/132)
Parky has 1 connection and is ready. (3/263)
"""


class StatusBoardTests(unittest.TestCase):
    def test_roster_keeps_every_player_slot(self):
        board = StatusBoard()
        board.set_roster(
            [
                {"team": 0, "slot": 1, "alias": "Aggy", "name": "Aggy"},
                {"team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"},
                {"team": 0, "slot": 3, "alias": "MrKravz", "name": "MrKravz"},
            ],
            {
                "1": {"name": "Aggy", "game": "Pokemon Emerald", "type": 1},
                "2": {"name": "LobosNR", "game": "A Link to the Past", "type": 1},
                "3": {"name": "MrKravz", "game": "Super Metroid", "type": 1},
                "4": {"name": "Spectator", "game": "", "type": 0},
            },
        )
        self.assertEqual([player["name"] for player in board.snapshot()["players"]], ["Aggy", "LobosNR", "MrKravz"])

    def test_status_fills_counts_for_every_player(self):
        board = StatusBoard()
        board.set_roster(
            [
                {"team": 0, "slot": 1, "alias": "Aggy", "name": "Aggy"},
                {"team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"},
            ],
            {
                "1": {"name": "Aggy", "game": "Pokemon Emerald", "type": 1},
                "2": {"name": "LobosNR", "game": "A Link to the Past", "type": 1},
                "3": {"name": "MrKravz", "game": "Super Metroid", "type": 1},
                "4": {"name": "Parky", "game": "Ocarina of Time", "type": 1},
            },
        )
        self.assertTrue(board.apply_status_text(STATUS))
        snapshot = board.snapshot()
        by_name = {player["name"]: player for player in snapshot["players"]}
        self.assertEqual(set(by_name), {"Aggy", "LobosNR", "MrKravz", "Parky"})
        self.assertEqual(by_name["Aggy"]["checked"], 105)
        self.assertEqual(by_name["Aggy"]["total"], 7039)
        self.assertEqual(by_name["LobosNR"]["checked"], 10)
        self.assertFalse(by_name["LobosNR"]["connected"])
        self.assertTrue(by_name["MrKravz"]["finished"])
        self.assertTrue(by_name["Parky"]["ready"])
        self.assertEqual(snapshot["overall"]["checked"], 250)
        self.assertEqual(snapshot["overall"]["total"], 7753)

    def test_deaths_are_counted_per_player(self):
        board = StatusBoard()
        board.set_roster(
            [
                {"team": 0, "slot": 1, "alias": "Aggy", "name": "Aggy"},
                {"team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"},
            ],
            {
                "1": {"name": "Aggy", "game": "Pokemon Emerald", "type": 1},
                "2": {"name": "LobosNR", "game": "A Link to the Past", "type": 1},
            },
        )
        self.assertTrue(board.note_death("LobosNR", 10.5))
        self.assertFalse(board.note_death("LobosNR", 10.5))
        self.assertTrue(board.note_death("aggy", 11.0))
        board.set_roster(
            [
                {"team": 0, "slot": 1, "alias": "Aggy", "name": "Aggy"},
                {"team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"},
            ],
            {
                "1": {"name": "Aggy", "game": "Pokemon Emerald", "type": 1},
                "2": {"name": "LobosNR", "game": "A Link to the Past", "type": 1},
            },
        )
        by_name = {player["name"]: player for player in board.snapshot()["players"]}
        self.assertEqual(by_name["Aggy"]["deaths"], 1)
        self.assertEqual(by_name["LobosNR"]["deaths"], 1)
        self.assertEqual(board.snapshot()["overall"]["deaths"], 2)

    def test_later_checks_count_once_per_location(self):
        board = StatusBoard()
        board.set_roster(
            [{"team": 0, "slot": 2, "alias": "LobosNR", "name": "LobosNR"}],
            {"2": {"name": "LobosNR", "game": "A Link to the Past", "type": 1}},
        )
        board.apply_status_text("LobosNR has 1 connection. (10/319)")
        self.assertTrue(board.note_check(2, 50))
        self.assertFalse(board.note_check(2, 50))
        self.assertEqual(board.snapshot()["players"][0]["checked"], 11)

    def test_render_message_joins_parts(self):
        text = render_message([{"text": "Player Status on team 0:\n"}, {"type": "player_id", "text": "1"}], {1: "Aggy"})
        self.assertEqual(text, "Player Status on team 0:\nAggy")


if __name__ == "__main__":
    unittest.main()
