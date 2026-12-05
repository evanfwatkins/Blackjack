import unittest

from lobbies import LOBBY_TTL_SECONDS, LobbyError, LobbyManager, MAX_PLAYERS


class LobbyManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 100.0
        self.manager = LobbyManager(clock=lambda: self.now)

    def create_host(self) -> dict:
        return self.manager.create_lobby("Host")

    def test_create_and_join_share_a_lobby_without_sharing_tokens(self) -> None:
        host = self.create_host()
        guest = self.manager.join_lobby(host["code"].lower(), "Guest")

        host_view = self.manager.get_lobby(host["code"], host["player_token"])
        guest_view = self.manager.get_lobby(host["code"], guest["player_token"])

        self.assertEqual(len(host_view["players"]), 2)
        self.assertTrue(host_view["is_host"])
        self.assertFalse(guest_view["is_host"])
        self.assertNotIn("player_token", host_view["players"][0])
        self.assertNotEqual(host["player_token"], guest["player_token"])

    def test_lobby_rejects_a_fifth_player(self) -> None:
        host = self.create_host()
        for index in range(MAX_PLAYERS - 1):
            self.manager.join_lobby(host["code"], "Guest {}".format(index))

        with self.assertRaisesRegex(LobbyError, "full"):
            self.manager.join_lobby(host["code"], "Too many")

    def test_only_host_can_remove_a_guest_and_host_can_end_lobby(self) -> None:
        host = self.create_host()
        guest = self.manager.join_lobby(host["code"], "Guest")
        another_guest = self.manager.join_lobby(host["code"], "Guest 2")

        with self.assertRaisesRegex(LobbyError, "Only the host"):
            self.manager.remove_player(
                host["code"], guest["player_token"], another_guest["player_id"]
            )

        self.manager.remove_player(
            host["code"], host["player_token"], another_guest["player_id"]
        )
        self.assertEqual(
            len(self.manager.get_lobby(host["code"], host["player_token"])["players"]),
            2,
        )
        self.manager.end_lobby(host["code"], host["player_token"])

        with self.assertRaisesRegex(LobbyError, "not found or expired"):
            self.manager.get_lobby(host["code"], host["player_token"])

    def test_host_departure_ends_lobby_and_guest_departure_only_removes_guest(self) -> None:
        host = self.create_host()
        guest = self.manager.join_lobby(host["code"], "Guest")

        self.assertFalse(self.manager.leave_lobby(host["code"], guest["player_token"]))
        self.assertEqual(
            len(self.manager.get_lobby(host["code"], host["player_token"])["players"]),
            1,
        )
        self.assertTrue(self.manager.leave_lobby(host["code"], host["player_token"]))

    def test_lobby_expires_twenty_minutes_after_creation(self) -> None:
        host = self.create_host()
        self.now += LOBBY_TTL_SECONDS

        with self.assertRaisesRegex(LobbyError, "not found or expired"):
            self.manager.get_lobby(host["code"], host["player_token"])

    def test_names_and_codes_are_validated(self) -> None:
        with self.assertRaisesRegex(LobbyError, "player name"):
            self.manager.create_lobby("  ")
        with self.assertRaisesRegex(LobbyError, "15 characters"):
            self.manager.create_lobby("A name that is too long")
        with self.assertRaisesRegex(LobbyError, "plain text"):
            self.manager.create_lobby("Bad\nName")
        with self.assertRaisesRegex(LobbyError, "six-character"):
            self.manager.join_lobby("bad", "Guest")

    def test_host_can_start_with_one_player_and_view_shared_game_state(self) -> None:
        host = self.create_host()

        self.manager.start_game(host["code"], host["player_token"])

        view = self.manager.get_game_view(host["code"], host["player_token"])
        self.assertEqual(view["phase"], "betting")
        self.assertTrue(view["is_host"])
        self.assertEqual(len(view["players"]), 1)

    def test_players_can_join_between_rounds_but_not_during_a_hand(self) -> None:
        host = self.create_host()
        self.manager.start_game(host["code"], host["player_token"])
        self.manager.game_action(
            host["code"], host["player_token"], "bet", amount_cents=500
        )
        self.manager.game_action(host["code"], host["player_token"], "ready")
        self.manager.deal_round(host["code"], host["player_token"])

        with self.assertRaisesRegex(LobbyError, "after the current hand"):
            self.manager.join_lobby(host["code"], "Late player")

    def test_stale_revisions_reject_duplicate_game_actions(self) -> None:
        host = self.create_host()
        self.manager.start_game(host["code"], host["player_token"])
        revision = self.manager.get_game_view(
            host["code"], host["player_token"]
        )["lobby_revision"]

        self.manager.game_action(
            host["code"],
            host["player_token"],
            "bet",
            amount_cents=500,
            expected_revision=revision,
        )
        with self.assertRaisesRegex(LobbyError, "out of date"):
            self.manager.game_action(
                host["code"],
                host["player_token"],
                "bet",
                amount_cents=500,
                expected_revision=revision,
            )


if __name__ == "__main__":
    unittest.main()