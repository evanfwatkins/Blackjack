import unittest

from hosted_game import (
    HostedGameError,
    HostedRound,
    TURN_TIMEOUT_SECONDS,
    initial_deal_animation_duration_ms,
)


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

    def ready_player(self, player_id: str, amount: int = 1_000) -> None:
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
        self.assertEqual(self.game.players[self.host_id]["balance_cents"], 99_000)
        self.assertEqual(self.game.players[self.guest_id]["balance_cents"], 99_000)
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

    def test_host_cannot_sit_out_round(self) -> None:
        with self.assertRaisesRegex(HostedGameError, "host cannot sit out"):
            self.game.act(self.host_id, "sit-out")
        self.assertEqual(self.game.players[self.host_id]["status"], "betting")

    def test_player_can_go_all_in_during_betting(self) -> None:
        self.game.act(self.host_id, "all-in")
        view = self.game.view_for(self.host_id)
        viewer = next(
            player for player in view["players"]
            if player["player_id"] == self.host_id
        )
        self.assertEqual(viewer["bet_cents"], 100_000)
        self.assertEqual(viewer["bet_chips"], {"100000": 1})

    def test_all_in_uses_max_valid_wager_below_odd_balance(self) -> None:
        self.game.players[self.host_id]["balance_cents"] = 102_500

        self.game.act(self.host_id, "all-in")

        self.assertEqual(self.game.players[self.host_id]["bet_cents"], 102_000)
        self.assertEqual(
            self.game.players[self.host_id]["bet_chips"], {"102000": 1}
        )

    def test_all_in_rejects_balance_below_minimum_wager(self) -> None:
        self.game.players[self.host_id]["balance_cents"] = 500

        with self.assertRaisesRegex(HostedGameError, "valid \\$10 wager"):
            self.game.act(self.host_id, "all-in")

    def test_donations_are_capped_and_can_restore_minimum_bet_balance(self) -> None:
        self.game.players[self.guest_id]["balance_cents"] = 0

        self.assertEqual(
            self.game.donate_to_player(self.host_id, self.guest_id), 500
        )
        self.assertEqual(self.game.players[self.host_id]["balance_cents"], 99_500)
        self.assertEqual(self.game.players[self.guest_id]["balance_cents"], 500)

        self.assertEqual(
            self.game.donate_to_player(self.host_id, self.guest_id), 500
        )
        self.assertEqual(self.game.players[self.guest_id]["balance_cents"], 1_000)
        with self.assertRaisesRegex(HostedGameError, "minimum bet"):
            self.game.donate_to_player(self.host_id, self.guest_id)

    def test_donation_cannot_leave_sender_below_locked_bet(self) -> None:
        self.game.players[self.host_id]["balance_cents"] = 1_000
        self.game.players[self.host_id]["bet_cents"] = 1_000
        self.game.players[self.host_id]["status"] = "ready"
        self.game.players[self.guest_id]["balance_cents"] = 0

        with self.assertRaisesRegex(HostedGameError, "cover your current bet"):
            self.game.donate_to_player(self.host_id, self.guest_id)

        self.assertEqual(self.game.players[self.host_id]["balance_cents"], 1_000)
        self.assertEqual(self.game.players[self.guest_id]["balance_cents"], 0)

    def test_bet_view_tracks_selected_and_submitted_chip_denominations(self) -> None:
        self.game.act(self.host_id, "bet", 500)
        self.game.act(self.host_id, "bet", 1_000)
        self.game.act(self.host_id, "bet", 500)

        pending_view = self.game.view_for(self.host_id)
        host_view = next(
            player for player in pending_view["players"]
            if player["player_id"] == self.host_id
        )
        self.assertEqual(host_view["bet_chips"], {"500": 2, "1000": 1})

        self.game.act(self.host_id, "ready")
        submitted_view = self.game.view_for(self.host_id)
        submitted_host = next(
            player for player in submitted_view["players"]
            if player["player_id"] == self.host_id
        )
        self.assertEqual(submitted_host["bet_chips"], {"500": 2, "1000": 1})

    def test_chip_cannot_make_max_bet_unfinishable(self) -> None:
        player = self.game.players[self.host_id]
        player["balance_cents"] = 98_500
        player["bet_cents"] = 98_000
        player["status"] = "betting"

        with self.assertRaisesRegex(HostedGameError, "too little balance"):
            self.game.act(self.host_id, "bet", 500)

        self.assertEqual(player["bet_cents"], 98_000)

    def test_ready_rejects_wager_not_in_ten_dollar_increments(self) -> None:
        self.game.act(self.host_id, "bet", 500)

        with self.assertRaisesRegex(HostedGameError, r"\$10 increments"):
            self.game.act(self.host_id, "ready")

        self.assertEqual(self.game.players[self.host_id]["status"], "betting")

    def test_player_can_bet_one_thousand_dollars(self) -> None:
        self.game.act(self.host_id, "bet", 100_000)

        self.assertEqual(
            self.game.players[self.host_id]["bet_cents"],
            100_000,
        )

    def test_player_can_clear_an_unsubmitted_bet(self) -> None:
        self.game.act(self.host_id, "bet", 1_000)
        self.game.act(self.host_id, "clear-bet")

        view = self.game.view_for(self.host_id)
        viewer = next(
            player for player in view["players"]
            if player["player_id"] == self.host_id
        )
        self.assertEqual(viewer["bet_cents"], 0)
        self.assertEqual(viewer["bet_chips"], {})

        self.game.act(self.host_id, "bet", 1_000)
        self.game.act(self.host_id, "ready")
        with self.assertRaisesRegex(HostedGameError, "locked in"):
            self.game.act(self.host_id, "clear-bet")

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
        self.assertFalse(self.game.auto_stand_if_due())
        self.now += initial_deal_animation_duration_ms(1) / 1000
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
        view = self.game.view_for(self.host_id)
        self.assertFalse(view["dealer_hidden"])
        self.assertEqual(view["players"][0]["hand_bets_cents"], [1_000])


if __name__ == "__main__":
    unittest.main()
