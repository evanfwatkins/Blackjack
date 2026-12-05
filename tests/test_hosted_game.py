import unittest

from hosted_game import HostedGameError, HostedRound, TURN_TIMEOUT_SECONDS


def card(rank: str, suit: str = "♠") -> dict:
    return {"rank": rank, "suit": suit}


class HostedRoundTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 100.0
        self.clock = lambda: self.now
        self.host_id = "host"
        self.guest_id = "guest"
        self.game = HostedRound(
            [
                {"player_id": self.host_id, "name": "Host", "is_host": True},
                {"player_id": self.guest_id, "name": "Guest", "is_host": False},
            ],
            clock=self.clock,
        )

    def ready_player(self, player_id: str, amount: int = 500) -> None:
        self.game.act(player_id, "bet", amount)
        self.game.act(player_id, "ready")

    def load_draws(self, cards: list) -> None:
        self.game.shoe = list(reversed(cards))

    def test_players_bet_independently_and_take_turns_against_one_dealer(self) -> None:
        self.ready_player(self.host_id)
        with self.assertRaisesRegex(HostedGameError, "(?i)each player"):
            self.game.deal(self.host_id)

        self.ready_player(self.guest_id)
        self.load_draws(
            [
                card("10"),
                card("9"),
                card("6", "♦"),
                card("7"),
                card("8"),
                card("10", "♦"),
                card("4", "♥"),
            ]
        )
        self.game.deal(self.host_id)

        self.assertEqual(self.game.current_player_id, self.host_id)
        self.assertEqual(len(self.game.dealer), 2)
        host_view = self.game.view_for(self.host_id)
        self.assertTrue(host_view["dealer_hidden"])
        self.assertEqual(len(host_view["dealer"]), 1)

        with self.assertRaisesRegex(HostedGameError, "not your turn"):
            self.game.act(self.guest_id, "stand")

        self.game.act(self.host_id, "stand")
        self.assertEqual(self.game.current_player_id, self.guest_id)
        self.game.act(self.guest_id, "stand")

        self.assertEqual(self.game.phase, "finished")
        self.assertEqual(self.game.dealer, [card("6", "♦"), card("10", "♦"), card("4", "♥")])
        self.assertEqual(self.game.players[self.host_id]["balance_cents"], 99_500)
        self.assertEqual(self.game.players[self.guest_id]["balance_cents"], 99_500)
        self.assertEqual(len(self.game.players[self.host_id]["history"]), 1)
        self.assertEqual(len(self.game.players[self.guest_id]["history"]), 1)

    def test_host_can_start_with_one_player_and_sit_out_is_not_dealt(self) -> None:
        self.game = HostedRound(
            [{"player_id": self.host_id, "name": "Host", "is_host": True}],
            clock=self.clock,
        )
        self.ready_player(self.host_id)
        self.load_draws(
            [
                card("10"),
                card("7"),
                card("8", "♦"),
                card("7", "♦"),
                card("10", "♥"),
            ]
        )
        self.game.deal(self.host_id)
        self.assertEqual(self.game.current_player_id, self.host_id)
        self.assertEqual(len(self.game.players[self.host_id]["hands"][0]), 2)

    def test_sit_out_allows_host_to_deal_active_players(self) -> None:
        self.ready_player(self.host_id)
        self.game.act(self.guest_id, "sit-out")
        self.load_draws(
            [
                card("10"),
                card("6", "♦"),
                card("7"),
                card("10", "♦"),
                card("4", "♥"),
            ]
        )
        self.game.deal(self.host_id)
        self.assertEqual(self.game.phase, "playing")
        self.assertEqual(self.game.players[self.guest_id]["status"], "sitting_out")
        self.assertEqual(self.game.players[self.guest_id]["hands"], [])

    def test_timeout_auto_stands_active_hand(self) -> None:
        self.game = HostedRound(
            [{"player_id": self.host_id, "name": "Host", "is_host": True}],
            clock=self.clock,
        )
        self.ready_player(self.host_id)
        self.load_draws(
            [
                card("10"),
                card("7"),
                card("6", "♦"),
                card("7", "♦"),
                card("10", "♥"),
                card("5", "♣"),
            ]
        )
        self.game.deal(self.host_id)
        self.now += TURN_TIMEOUT_SECONDS
        self.assertTrue(self.game.auto_stand_if_due())
        self.assertEqual(self.game.phase, "finished")
        self.assertIn("timed out", self.game.message.lower())

    def test_turn_timeout_resets_after_a_hit(self) -> None:
        self.game = HostedRound(
            [{"player_id": self.host_id, "name": "Host", "is_host": True}],
            clock=self.clock,
        )
        self.ready_player(self.host_id)
        self.load_draws(
            [
                card("5"),
                card("6", "♦"),
                card("8", "♦"),
                card("10", "♥"),
                card("2", "♣"),
            ]
        )
        self.game.deal(self.host_id)
        self.now += TURN_TIMEOUT_SECONDS - 1
        self.game.act(self.host_id, "hit")
        self.now += 2
        self.assertFalse(self.game.auto_stand_if_due())
        self.assertEqual(self.game.phase, "playing")

    def test_removing_the_current_player_advances_to_the_next_player(self) -> None:
        third_id = "third"
        self.game = HostedRound(
            [
                {"player_id": self.host_id, "name": "Host", "is_host": True},
                {"player_id": self.guest_id, "name": "Guest", "is_host": False},
                {"player_id": third_id, "name": "Third", "is_host": False},
            ],
            clock=self.clock,
        )
        for player_id in (self.host_id, self.guest_id, third_id):
            self.ready_player(player_id)
        self.load_draws(
            [
                card("10"),
                card("9", "♦"),
                card("8", "♥"),
                card("6", "♣"),
                card("7"),
                card("8"),
                card("9"),
                card("10", "♣"),
            ]
        )
        self.game.deal(self.host_id)
        self.game.act(self.host_id, "stand")
        self.assertEqual(self.game.current_player_id, self.guest_id)

        self.game.remove_player(self.guest_id)

        self.assertEqual(self.game.current_player_id, third_id)
        self.assertEqual(self.game.phase, "playing")

    def test_natural_blackjack_gets_three_to_two_and_reveals_dealer(self) -> None:
        self.game = HostedRound(
            [{"player_id": self.host_id, "name": "Host", "is_host": True}],
            clock=self.clock,
        )
        self.ready_player(self.host_id, 1_000)
        self.load_draws(
            [card("A"), card("9", "♦"), card("K"), card("10", "♦")]
        )
        self.game.deal(self.host_id)
        self.assertEqual(self.game.phase, "finished")
        self.assertEqual(self.game.players[self.host_id]["balance_cents"], 101_500)
        self.assertFalse(self.game.view_for(self.host_id)["dealer_hidden"])


if __name__ == "__main__":
    unittest.main()
