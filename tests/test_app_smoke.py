import json
import unittest
from unittest.mock import patch

from dash import no_update
from app import (
    BET_DENOMINATIONS_CENTS,
    CARD_DEAL_INTERVAL_MS,
    CARD_FLIP_DURATION_MS,
    CHIP_COLORS,
    LAST_UPDATED_DATE,
    _hosted_card_animation_delays,
    _is_remove_player_click,
    _hosted_controls,
    _hosted_lobby_controls,
    _hosted_player_seats,
    _table,
    app,
    lobby_manager,
    refresh_hosted_game_view,
)


def callback_outputs(callback: dict) -> list:
    outputs = callback["output"]
    if isinstance(outputs, (list, tuple)):
        return list(outputs)
    return [outputs]
from blackjack import new_game_state
from lobbies import LobbyError


class HostedCardAnimationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view = {
            "round_number": 1,
            "dealer": [{"rank": "10", "suit": "♠"}],
            "dealer_hidden": True,
            "players": [
                {
                    "player_id": "host",
                    "hands": [[
                        {"rank": "A", "suit": "♥"},
                        {"rank": "8", "suit": "♦"},
                    ]],
                },
                {
                    "player_id": "guest",
                    "hands": [[
                        {"rank": "K", "suit": "♣"},
                        {"rank": "7", "suit": "♠"},
                    ]],
                },
            ],
        }

    def test_initial_deal_staggers_cards_in_blackjack_order(self) -> None:
        dealer_delays, reveal_delays, player_delays, snapshot = (
            _hosted_card_animation_delays(self.view, None)
        )

        self.assertEqual(
            player_delays,
            {
                "host": {
                    0: {
                        0: 0,
                        1: 2 * CARD_DEAL_INTERVAL_MS,
                    }
                },
                "guest": {
                    0: {
                        0: CARD_DEAL_INTERVAL_MS,
                        1: 3 * CARD_DEAL_INTERVAL_MS,
                    }
                },
            },
        )
        self.assertEqual(
            dealer_delays,
            {
                0: 4 * CARD_DEAL_INTERVAL_MS,
                1: 5 * CARD_DEAL_INTERVAL_MS,
            },
        )
        self.assertEqual(reveal_delays, {})
        self.assertIsNone(snapshot["dealer_cards"][1])

    def test_new_cards_and_dealer_hole_card_reveal_are_animated(self) -> None:
        _, _, _, snapshot = _hosted_card_animation_delays(self.view, None)
        self.view["players"][0]["hands"][0].append(
            {"rank": "2", "suit": "♣"}
        )
        _, _, player_delays, hit_snapshot = _hosted_card_animation_delays(
            self.view, snapshot
        )
        self.assertEqual(player_delays["host"][0], {2: 0})

        self.view["dealer_hidden"] = False
        self.view["dealer"].extend([
            {"rank": "9", "suit": "♥"},
            {"rank": "3", "suit": "♣"},
        ])
        dealer_delays, reveal_delays, _, _ = _hosted_card_animation_delays(
            self.view, hit_snapshot
        )
        self.assertEqual(reveal_delays, {1: 0})
        self.assertEqual(dealer_delays, {2: CARD_FLIP_DURATION_MS})


class DashSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app.server.test_client()

    def test_mode_picker_shows_latest_commit_date_below_kicker(self) -> None:
        mode_screen = next(
            child
            for child in app.layout.children
            if getattr(child, "id", None) == "start-screen"
        )
        version_label = mode_screen.children[0].children[1]
        self.assertEqual(
            version_label.children,
            "Latest version update: {}".format(LAST_UPDATED_DATE),
        )
        self.assertEqual(version_label.style["fontSize"], "10px")

    def test_hosted_refresh_skips_unchanged_game_components_but_updates_chat(self) -> None:
        view = {
            "code": "ABC234",
            "lobby_revision": 5,
            "revision": 2,
            "round_number": 1,
            "phase": "betting",
            "message": "Choose a bet.",
            "dealer": [],
            "dealer_hidden": False,
            "dealer_total": 0,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 100_000,
                    "bet_cents": 0,
                    "bet_chips": {},
                    "hands": [],
                    "hand_bets_cents": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                }
            ],
            "current_player_id": None,
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "viewer_history": [],
            "chat": [],
            "chat_revision": 0,
        }
        session = {"code": "ABC234", "player_token": "token"}
        with patch.object(lobby_manager, "get_game_view", return_value=view):
            first = refresh_hosted_game_view(
                0, session, False, 0, None, None, None, None
            )
            snapshot = first[-3]
            unchanged = refresh_hosted_game_view(
                1,
                session,
                False,
                0,
                view["lobby_revision"],
                snapshot,
                None,
                None,
            )
            self.assertIs(unchanged[4], no_update)
            self.assertIs(unchanged[5], no_update)
            self.assertIs(unchanged[9], no_update)

            chat_view = {
                **view,
                "lobby_revision": 6,
                "chat_revision": 1,
                "chat": [
                    {
                        "id": 1,
                        "player_id": "guest",
                        "name": "Guest",
                        "message": "Hi",
                    }
                ],
            }
            with patch.object(
                lobby_manager, "get_game_view", return_value=chat_view
            ):
                chat_update = refresh_hosted_game_view(
                    2, session, False, 0, 5, snapshot, None, None
                )

        self.assertIs(chat_update[4], no_update)
        self.assertIs(chat_update[5], no_update)
        self.assertEqual(chat_update[9][0].children[1].children, "Hi")
        self.assertEqual(chat_update[10], "1")

    def test_hosted_turn_controls_wait_until_initial_deal_animation_finishes(self) -> None:
        view = {
            "code": "ABC234",
            "lobby_revision": 5,
            "revision": 2,
            "round_number": 1,
            "phase": "playing",
            "message": "Players take turns.",
            "dealer": [{"rank": "6", "suit": "♠"}],
            "dealer_hidden": True,
            "dealer_total": 6,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "playing",
                    "balance_cents": 99_000,
                    "bet_cents": 1_000,
                    "bet_chips": {"1000": 1},
                    "hands": [[
                        {"rank": "A", "suit": "♥"},
                        {"rank": "9", "suit": "♦"},
                    ]],
                    "hand_bets_cents": [1_000],
                    "hand_statuses": ["playing"],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                }
            ],
            "current_player_id": "host",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "viewer_history": [],
            "chat": [],
            "chat_revision": 0,
        }
        session = {"code": "ABC234", "player_token": "token"}

        with patch.object(lobby_manager, "get_game_view", return_value=view):
            with patch(
                "app.time.time",
                side_effect=[1000, 1000, 1000, 1005, 1005],
            ):
                dealing = refresh_hosted_game_view(
                    0, session, False, 0, None, None, None, None
                )
                ready = refresh_hosted_game_view(
                    1,
                    session,
                    False,
                    0,
                    view["lobby_revision"],
                    dealing[-3],
                    dealing[-2],
                    dealing[-1],
                )

        self.assertEqual(dealing[2], "Dealing cards...")
        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in dealing[3].children
            ],
            [
                ("Total —", "0ms"),
                ("Total 6", "{}ms".format(2 * CARD_DEAL_INTERVAL_MS + CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(dealing[6], [])
        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in dealing[5][0].children[2].children[0].children[0].children.children
            ],
            [
                ("Hand: —", "0ms"),
                ("Hand: 11", "{}ms".format(CARD_FLIP_DURATION_MS)),
                ("Hand: 20", "{}ms".format(CARD_DEAL_INTERVAL_MS + CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(ready[2], "Host has the turn. Act within 30 seconds.")
        self.assertEqual(ready[3], "Total 6")
        self.assertEqual(
            ready[5][0].children[2].children[0].children[0].children,
            "Hand: 20",
        )
        self.assertEqual(
            [button.id["action"] for button in ready[6]],
            ["hit", "stand"],
        )

    def test_hosted_round_results_wait_for_final_card_reveal(self) -> None:
        player = {
            "player_id": "host",
            "name": "Host",
            "status": "finished",
            "balance_cents": 101_000,
            "bet_cents": 1_000,
            "bet_chips": {"1000": 1},
            "hands": [[
                {"rank": "A", "suit": "♥"},
                {"rank": "9", "suit": "♦"},
            ]],
            "hand_bets_cents": [1_000],
            "hand_statuses": ["stood"],
            "hand_outcomes": ["win"],
            "active_hand_index": 0,
            "has_split": False,
        }
        previous_view = {
            "round_number": 1,
            "revision": 2,
            "dealer": [{"rank": "6", "suit": "♠"}],
            "dealer_hidden": True,
            "players": [{**player, "status": "playing", "hand_outcomes": []}],
        }
        _, _, _, previous_snapshot = _hosted_card_animation_delays(
            previous_view, None
        )
        view = {
            "code": "ABC234",
            "lobby_revision": 6,
            "revision": 3,
            "round_number": 1,
            "phase": "finished",
            "message": "Round complete.",
            "dealer": [
                {"rank": "6", "suit": "♠"},
                {"rank": "9", "suit": "♥"},
            ],
            "dealer_hidden": False,
            "dealer_total": 15,
            "players": [player],
            "current_player_id": None,
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "viewer_history": [
                {"player": "20", "dealer": "15", "result": "win"}
            ],
            "chat": [],
            "chat_revision": 0,
        }
        session = {"code": "ABC234", "player_token": "token"}

        with patch.object(lobby_manager, "get_game_view", return_value=view):
            with patch("app.time.time", side_effect=[1000, 1000, 1002]):
                pending = refresh_hosted_game_view(
                    0, session, False, 0, 5, previous_snapshot, None, None
                )
                revealed = refresh_hosted_game_view(
                    1,
                    session,
                    False,
                    0,
                    6,
                    pending[-3],
                    pending[-2],
                    pending[-1],
                )

        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in pending[3].children
            ],
            [
                ("Total 6", "0ms"),
                ("Total 15", "{}ms".format(CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(
            pending[5][0].children[2].children[0].children[0].children,
            "Hand: 20",
        )
        self.assertEqual(len(pending[5][0].children), 3)
        self.assertEqual(pending[6], [])
        self.assertIs(pending[7], no_update)
        self.assertEqual(revealed[3], "Total 15")
        self.assertEqual(
            revealed[5][0].children[3].children[0].children,
            "Win! +$10",
        )
        self.assertEqual(
            revealed[7].children[1].children[0].children[0].children,
            "20",
        )

    def test_hosted_scores_increment_card_by_card_on_deal_hit_and_dealer_draw(self) -> None:
        base_player = {
            "player_id": "host",
            "name": "Host",
            "status": "playing",
            "balance_cents": 99_000,
            "bet_cents": 1_000,
            "bet_chips": {"1000": 1},
            "hands": [[
                {"rank": "7", "suit": "♠"},
                {"rank": "7", "suit": "♥"},
            ]],
            "hand_bets_cents": [1_000],
            "hand_statuses": ["playing"],
            "hand_outcomes": [],
            "active_hand_index": 0,
            "has_split": False,
        }
        deal_view = {
            "code": "ABC234",
            "lobby_revision": 5,
            "revision": 2,
            "round_number": 1,
            "phase": "playing",
            "message": "Players take turns.",
            "dealer": [{"rank": "6", "suit": "♠"}],
            "dealer_hidden": True,
            "dealer_total": 6,
            "players": [base_player],
            "current_player_id": "host",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "viewer_history": [],
            "chat": [],
            "chat_revision": 0,
        }
        hit_view = {
            **deal_view,
            "lobby_revision": 6,
            "revision": 3,
            "players": [
                {
                    **base_player,
                    "hands": [[
                        {"rank": "7", "suit": "♠"},
                        {"rank": "7", "suit": "♥"},
                        {"rank": "3", "suit": "♦"},
                    ]],
                }
            ],
        }
        finish_view = {
            **hit_view,
            "lobby_revision": 7,
            "revision": 4,
            "phase": "finished",
            "message": "Round complete.",
            "dealer": [
                {"rank": "6", "suit": "♠"},
                {"rank": "10", "suit": "♣"},
                {"rank": "2", "suit": "♥"},
            ],
            "dealer_hidden": False,
            "dealer_total": 18,
            "current_player_id": None,
            "players": [
                {
                    **base_player,
                    "status": "finished",
                    "hands": [[
                        {"rank": "7", "suit": "♠"},
                        {"rank": "7", "suit": "♥"},
                        {"rank": "3", "suit": "♦"},
                        {"rank": "4", "suit": "♣"},
                    ]],
                    "hand_statuses": ["stood"],
                    "hand_outcomes": ["win"],
                }
            ],
        }
        session = {"code": "ABC234", "player_token": "token"}

        with patch.object(
            lobby_manager,
            "get_game_view",
            side_effect=[deal_view, hit_view, finish_view],
        ):
            with patch(
                "app.time.time",
                side_effect=[1000, 1000, 1000, 1005, 1005, 1010, 1010],
            ):
                dealt = refresh_hosted_game_view(
                    0, session, False, 0, None, None, None, None
                )
                hit = refresh_hosted_game_view(
                    1,
                    session,
                    False,
                    0,
                    5,
                    dealt[-3],
                    None,
                    None,
                )
                finished = refresh_hosted_game_view(
                    2,
                    session,
                    False,
                    0,
                    6,
                    hit[-3],
                    None,
                    None,
                )

        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in dealt[5][0].children[2].children[0].children[0].children.children
            ],
            [
                ("Hand: —", "0ms"),
                ("Hand: 7", "{}ms".format(CARD_FLIP_DURATION_MS)),
                ("Hand: 14", "{}ms".format(CARD_DEAL_INTERVAL_MS + CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in hit[5][0].children[2].children[0].children[0].children.children
            ],
            [
                ("Hand: 14", "0ms"),
                ("Hand: 17", "{}ms".format(CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(hit[3], "Total 6")

        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in finished[5][0].children[2].children[0].children[0].children.children
            ],
            [
                ("Hand: 17", "0ms"),
                ("Hand: 21", "{}ms".format(CARD_FLIP_DURATION_MS)),
            ],
        )
        self.assertEqual(
            [
                (step.children, step.style["animationDelay"])
                for step in finished[3].children
            ],
            [
                ("Total 6", "0ms"),
                ("Total 16", "{}ms".format(CARD_DEAL_INTERVAL_MS + CARD_FLIP_DURATION_MS)),
                ("Total 18", "{}ms".format(CARD_DEAL_INTERVAL_MS + 2 * CARD_FLIP_DURATION_MS)),
            ],
        )

    def test_hosted_betting_controls_are_inside_the_player_seat(self) -> None:
        view = {
            "phase": "betting",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 100_000,
                    "bet_cents": 1_500,
                    "bet_chips": {"500": 1, "1000": 1},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
                {
                    "player_id": "guest",
                    "name": "Guest",
                    "status": "betting",
                    "balance_cents": 100_000,
                    "bet_cents": 0,
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        seats = _hosted_player_seats(view)
        seat_control_groups = seats[0].children[3].children
        bet_buttons = seat_control_groups[0].children
        action_buttons = seat_control_groups[1].children
        lobby_controls = _hosted_lobby_controls(view)
        round_controls = _hosted_controls(view)

        seat_actions = [
            control.id["action"]
            for control in bet_buttons + action_buttons
            if hasattr(control, "id")
        ]
        lobby_actions = [control.id["action"] for control in lobby_controls]
        self.assertEqual(
            [button.children[0].children for button in bet_buttons[:2]],
            ["Bet", "Bet"],
        )
        self.assertEqual(bet_buttons[0].children[1].children, "$5")
        self.assertEqual(bet_buttons[-2].children[1].children, "$1,000")
        self.assertEqual(bet_buttons[-1].children[0].children, "All In")
        self.assertEqual(bet_buttons[-2].children[1].className, "hosted-chip small")
        wager_view = seats[0].children[1].children[1]
        chip_stack = wager_view.children[1]
        self.assertEqual(len(chip_stack.children), 2)
        self.assertEqual(
            [button.children for button in action_buttons[:2]],
            ["Bet", "Clear Bet"],
        )
        self.assertIn("all-in", seat_actions)
        self.assertIn("ready", seat_actions)
        self.assertNotIn("sit-out", seat_actions)
        self.assertIn("clear-bet", seat_actions)
        self.assertNotIn("deal", seat_actions)
        self.assertIn("leave", lobby_actions)
        self.assertIn("end", lobby_actions)
        self.assertEqual(round_controls, [])

        guest_view = {
            **view,
            "viewer_player_id": "guest",
            "viewer_is_host": False,
        }
        guest_seats = _hosted_player_seats(guest_view)
        guest_action_buttons = guest_seats[1].children[3].children[1].children
        self.assertEqual(
            [button.children for button in guest_action_buttons[:3]],
            ["Bet", "Clear Bet", "Sit Out"],
        )
        self.assertIn(
            "sit-out",
            [control.id["action"] for control in guest_action_buttons if hasattr(control, "id")],
        )

        submitted_view = {
            **view,
            "players": [
                {**player, "status": "ready", "bet_cents": 1_000}
                for player in view["players"]
            ],
        }
        submitted_seat = _hosted_player_seats(submitted_view)[0]
        submitted_controls = submitted_seat.children[3].children[0].children
        self.assertEqual(submitted_controls[-1].id["action"], "deal")

    def test_hosted_all_in_displays_max_bet_for_odd_balance(self) -> None:
        view = {
            "phase": "betting",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 2_500,
                    "bet_cents": 0,
                    "bet_chips": {},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        buttons = _hosted_player_seats(view)[0].children[3].children[0].children

        self.assertEqual(buttons[-1].children[0].children, "Max Bet")
        self.assertEqual(buttons[-1].children[1].children, "$20")

    def test_hosted_chips_use_layered_casino_chip_css_for_each_denomination(self) -> None:
        view = {
            "phase": "betting",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 2_500,
                    "bet_cents": 1_500,
                    "bet_chips": {"500": 1, "1000": 1},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        seats = _hosted_player_seats(view)
        bet_buttons = seats[0].children[3].children[0].children
        for button, amount in zip(bet_buttons, BET_DENOMINATIONS_CENTS):
            chip = button.children[1]
            self.assertEqual(chip.className, "hosted-chip small")
            self.assertEqual(chip.style["--chip-color"], CHIP_COLORS[amount])

        self.assertEqual(bet_buttons[-1].children[1].style["--chip-color"], "#59655f")

        wager_stack = seats[0].children[1].children[1].children[1]
        self.assertEqual(
            [stack.children[0].style["--chip-color"] for stack in wager_stack.children],
            [CHIP_COLORS[500], CHIP_COLORS[1000]],
        )

        self.assertIn("border: 8px dashed #ffffff;", app.index_string)
        self.assertIn("border-width: 6px; font-size: 10.5px;", app.index_string)
        self.assertIn(".hosted-chip::after", app.index_string)
        self.assertNotIn(".hosted-chip::before", app.index_string)
        self.assertIn("var(--chip-color, #59655f)", app.index_string)
        self.assertIn("isolation: isolate;", app.index_string)

    def test_hosted_chip_that_cannot_complete_wager_is_disabled(self) -> None:
        view = {
            "phase": "betting",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 98_500,
                    "bet_cents": 98_000,
                    "bet_chips": {"98000": 1},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        bet_buttons = _hosted_player_seats(view)[0].children[3].children[0].children

        self.assertTrue(bet_buttons[0].disabled)

    def test_other_players_see_bailout_prompt_for_broke_seat(self) -> None:
        view = {
            "phase": "betting",
            "viewer_player_id": "guest",
            "viewer_is_host": False,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "betting",
                    "balance_cents": 0,
                    "bet_cents": 0,
                    "bet_chips": {},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
                {
                    "player_id": "guest",
                    "name": "Guest",
                    "status": "betting",
                    "balance_cents": 10_000,
                    "bet_cents": 0,
                    "bet_chips": {},
                    "hands": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        host_seat = _hosted_player_seats(view)[0]
        prompt = next(
            child
            for child in host_seat.children
            if getattr(child, "className", "") == "secondary-button donation-prompt"
        )

        self.assertEqual(
            prompt.children,
            "Host is a broke boy. Send them $5?",
        )
        self.assertEqual(prompt.id["action"], "donate:host")

    def test_hosted_seats_show_animated_results_for_each_player(self) -> None:
        view = {
            "phase": "finished",
            "round_number": 2,
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": None,
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "finished",
                    "balance_cents": 101_000,
                    "bet_cents": 1_000,
                    "bet_chips": {"1000": 1},
                    "hands": [[{"rank": "10", "suit": "♠"}, {"rank": "9", "suit": "♥"}]],
                    "hand_bets_cents": [1_000],
                    "hand_statuses": ["stood"],
                    "hand_outcomes": ["win"],
                    "active_hand_index": 0,
                    "has_split": False,
                },
                {
                    "player_id": "guest",
                    "name": "Guest",
                    "status": "finished",
                    "balance_cents": 99_500,
                    "bet_cents": 500,
                    "bet_chips": {"500": 1},
                    "hands": [[{"rank": "10", "suit": "♣"}, {"rank": "8", "suit": "♦"}]],
                    "hand_bets_cents": [500],
                    "hand_statuses": ["stood"],
                    "hand_outcomes": ["loss"],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        seats = _hosted_player_seats(view)
        host_flash = seats[0].children[3].children[0]
        guest_flash = seats[1].children[3].children[0]

        self.assertEqual(host_flash.children, "Win! +$10")
        self.assertIn("hosted-outcome-win", host_flash.className)
        self.assertEqual(guest_flash.children, "Loss... -$5")
        self.assertIn("hosted-outcome-loss", guest_flash.className)

    def test_split_hand_labels_and_seat_highlight_persist(self) -> None:
        view = {
            "phase": "playing",
            "viewer_player_id": "host",
            "viewer_is_host": True,
            "current_player_id": "host",
            "players": [
                {
                    "player_id": "host",
                    "name": "Host",
                    "status": "playing",
                    "balance_cents": 98_000,
                    "bet_cents": 1_000,
                    "hands": [
                        [{"rank": "10", "suit": "♠"}, {"rank": "7", "suit": "♥"}],
                        [{"rank": "8", "suit": "♣"}, {"rank": "9", "suit": "♦"}],
                    ],
                    "hand_statuses": ["stood", "playing"],
                    "hand_outcomes": [],
                    "active_hand_index": 1,
                    "has_split": True,
                },
                {
                    "player_id": "guest",
                    "name": "Guest",
                    "status": "playing",
                    "balance_cents": 99_000,
                    "bet_cents": 1_000,
                    "hands": [[{"rank": "10", "suit": "♠"}, {"rank": "8", "suit": "♥"}]],
                    "hand_statuses": ["playing"],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                },
            ],
        }

        seats = _hosted_player_seats(view)
        host_hand_views = seats[0].children[2].children

        self.assertEqual(
            [hand.children[0].children for hand in host_hand_views],
            ["Hand 1: 17", "Hand 2: 17"],
        )
        self.assertEqual(
            [hand.className for hand in host_hand_views],
            ["split-hand-view", "split-hand-view active"],
        )

        view["current_player_id"] = "guest"
        view["players"][0]["status"] = "done"
        view["players"][0]["hand_statuses"] = ["stood", "stood"]
        seats = _hosted_player_seats(view)
        self.assertEqual(seats[0].className, "hosted-seat active")

    def trigger_callback(self, state: dict, changed_property: str) -> dict:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "game-state"
                for output in callback_outputs(value)
            )
        )
        changed_id = changed_property.rsplit(".", 1)[0]
        inputs = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": (
                    1 if item["id"] == changed_id
                    else [] if "ALL" in item["id"] else None
                ),
            }
            for item in callback["inputs"]
        ]
        states = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": state if item["id"] == "game-state" else None,
            }
            for item in callback["state"]
        ]
        outputs = []
        for output in callback["output"]:
            if (
                isinstance(output.component_id, dict)
                and output.component_id.get("type") == "bet-chip"
            ):
                outputs.append(
                    [
                        {
                            "id": {"type": "bet-chip", "value": amount},
                            "property": output.component_property,
                        }
                        for amount in (5, 10, 25, 50, 100, 500, 1000)
                    ]
                )
            else:
                outputs.append(
                    {
                        "id": output.component_id,
                        "property": output.component_property,
                    }
                )
        response = self.client.post(
            "/_dash-update-component",
            json={
                "output": callback_key,
                "outputs": outputs,
                "inputs": inputs,
                "state": states,
                "changedPropIds": [changed_property],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["response"]

    def test_solo_deal_rejects_non_ten_dollar_wager(self) -> None:
        state = new_game_state()
        state.update(
            {
                "balance_cents": 5_000,
                "bet_cents": 1_500,
                "table_chips": {"500": 1, "1000": 1},
                "wager_settled": False,
            }
        )

        result = self.trigger_callback(state, "deal-button.n_clicks")

        self.assertEqual(result["game-state"]["data"]["phase"], "ready")
        self.assertEqual(result["game-state"]["data"]["balance_cents"], 5_000)
        self.assertIn("$10 increments", result["game-state"]["data"]["message"])
        self.assertTrue(result["deal-button"]["disabled"])

    def test_solo_all_in_caps_to_max_valid_wager(self) -> None:
        state = new_game_state()
        state["balance_cents"] = 2_500

        result = self.trigger_callback(state, "all-in-button.n_clicks")

        self.assertEqual(result["game-state"]["data"]["bet_cents"], 2_000)
        self.assertEqual(
            result["game-state"]["data"]["table_chips"], {"2000": 1}
        )
        self.assertEqual(
            result["all-in-button"]["children"]["props"]["children"],
            "Max Bet $20",
        )

    def test_solo_chip_that_cannot_complete_wager_is_disabled(self) -> None:
        state = new_game_state()
        state.update(
            {
                "balance_cents": 98_500,
                "bet_cents": 98_000,
                "table_chips": {"98000": 1},
                "wager_settled": False,
            }
        )

        result = self.trigger_callback(state, "clear-history-button.n_clicks")
        chip_state = {
            json.loads(component_id)["value"]: props["disabled"]
            for component_id, props in result.items()
            if component_id.startswith('{"type":"bet-chip"')
        }

        self.assertTrue(chip_state[5])

    def test_solo_funding_is_available_below_minimum_wager(self) -> None:
        state = new_game_state()
        state["balance_cents"] = 500

        result = self.trigger_callback(state, "clear-history-button.n_clicks")

        self.assertEqual(result["balance-load-section"]["style"], {})
        self.assertTrue(result["all-in-button"]["disabled"])

    def trigger_navigation(self, changed_property: str) -> dict:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "start-screen"
                for output in callback_outputs(value)
            )
        )
        changed_id = changed_property.rsplit(".", 1)[0]
        inputs = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": 1 if item["id"] == changed_id else 0,
            }
            for item in callback["inputs"]
        ]
        outputs = [
            {"id": output.component_id, "property": output.component_property}
            for output in callback["output"]
        ]
        states = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": {"display": "none"},
            }
            for item in callback["state"]
        ]
        response = self.client.post(
            "/_dash-update-component",
            json={
                "output": callback_key,
                "outputs": outputs,
                "inputs": inputs,
                "state": states,
                "changedPropIds": [changed_property],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["response"]

    def trigger_lobby_action(
        self,
        client,
        changed_property: str,
        state_values: dict,
    ) -> dict:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "lobby-session"
                for output in callback_outputs(value)
            )
        )
        changed_id = changed_property.rsplit(".", 1)[0]
        inputs = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": (
                    []
                    if "ALL" in str(item["id"])
                    else 1 if item["id"] == changed_id else 0
                ),
            }
            for item in callback["inputs"]
        ]
        states = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": state_values.get(item["id"]),
            }
            for item in callback["state"]
        ]
        outputs = [
            {"id": output.component_id, "property": output.component_property}
            for output in callback["output"]
        ]
        response = client.post(
            "/_dash-update-component",
            json={
                "output": callback_key,
                "outputs": outputs,
                "inputs": inputs,
                "state": states,
                "changedPropIds": [changed_property],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["response"]

    def trigger_lobby_refresh(
        self,
        client,
        session: dict,
        previous_revision: dict = None,
    ) -> dict:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "lobby-code-display"
                for output in callback_outputs(value)
            )
        )
        inputs = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": 1 if item["id"] == "lobby-refresh" else session,
            }
            for item in callback["inputs"]
        ]
        outputs = [
            {"id": output.component_id, "property": output.component_property}
            for output in callback["output"]
        ]
        states = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": previous_revision,
            }
            for item in callback["state"]
        ]
        response = client.post(
            "/_dash-update-component",
            json={
                "output": callback_key,
                "outputs": outputs,
                "inputs": inputs,
                "state": states,
                "changedPropIds": ["lobby-refresh.n_intervals"],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["response"]

    def test_dash_routes_are_available(self) -> None:
        for path in ("/", "/_dash-layout", "/_dash-dependencies"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_start_screen_shows_solo_host_and_join_options(self) -> None:
        layout = self.client.get("/_dash-layout").get_json()
        components = {}

        def collect_components(node):
            if isinstance(node, dict):
                props = node.get("props", {})
                if isinstance(props.get("id"), str):
                    components[props["id"]] = props
                for value in node.values():
                    collect_components(value)
            elif isinstance(node, list):
                for value in node:
                    collect_components(value)

        collect_components(layout)

        self.assertIn("solo-play-button", components)
        self.assertIn("host-lobby-button", components)
        self.assertIn("join-lobby-button", components)
        self.assertEqual(components["game-screen"]["style"]["display"], "none")
        self.assertFalse(components["create-lobby-button"].get("disabled", False))
        self.assertFalse(components["join-lobby-submit"].get("disabled", False))

    def test_start_screen_navigation_opens_solo_or_lobby_setup(self) -> None:
        solo = self.trigger_navigation("solo-play-button.n_clicks")
        self.assertEqual(solo["start-screen"]["style"]["display"], "none")
        self.assertEqual(solo["game-screen"]["style"]["display"], "block")

        host = self.trigger_navigation("host-lobby-button.n_clicks")
        self.assertEqual(host["game-screen"]["style"]["display"], "none")
        self.assertEqual(
            host["host-lobby-panel"]["style"]["display"], "block"
        )
        self.assertEqual(host["join-lobby-panel"]["style"]["display"], "none")

        join = self.trigger_navigation("join-lobby-button.n_clicks")
        self.assertEqual(join["game-screen"]["style"]["display"], "none")
        self.assertEqual(join["host-lobby-panel"]["style"]["display"], "none")
        self.assertEqual(
            join["join-lobby-panel"]["style"]["display"], "block"
        )

    def test_create_and_join_show_the_same_waiting_room(self) -> None:
        host_result = self.trigger_lobby_action(
            self.client,
            "create-lobby-button.n_clicks",
            {"host-player-name": "Alice", "lobby-session": {}},
        )
        host_session = host_result["lobby-session"]["data"]

        def cleanup_lobby() -> None:
            try:
                lobby_manager.leave_lobby(
                    host_session["code"], host_session["player_token"]
                )
            except LobbyError:
                pass

        self.addCleanup(
            cleanup_lobby
        )

        guest_client = app.server.test_client()
        guest_result = self.trigger_lobby_action(
            guest_client,
            "join-lobby-submit.n_clicks",
            {
                "join-player-name": "Bob",
                "lobby-code-input": host_session["code"],
                "lobby-session": {},
            },
        )
        guest_session = guest_result["lobby-session"]["data"]

        host_view = self.trigger_lobby_refresh(self.client, host_session)
        guest_view = self.trigger_lobby_refresh(guest_client, guest_session)
        stable_host_view = self.trigger_lobby_refresh(
            self.client,
            host_session,
            host_view["lobby-view-revision"]["data"],
        )

        self.assertEqual(
            host_view["lobby-code-display"]["children"], host_session["code"]
        )
        self.assertEqual(
            guest_view["lobby-role-text"]["children"], "You joined this lobby"
        )
        self.assertEqual(
            host_view["host-lobby-controls"]["style"]["display"], "block"
        )
        self.assertEqual(
            guest_view["host-lobby-controls"]["style"]["display"], "none"
        )
        self.assertEqual(len(host_view["lobby-players"]["children"]), 2)
        self.assertNotIn("lobby-players", stable_host_view)

        guest_leave = self.trigger_lobby_action(
            guest_client,
            "leave-lobby-button.n_clicks",
            {"lobby-session": guest_session},
        )
        self.assertEqual(guest_leave["lobby-session"]["data"], {})

        host_end = self.trigger_lobby_action(
            self.client,
            "end-lobby-button.n_clicks",
            {"lobby-session": host_session},
        )
        self.assertEqual(host_end["lobby-session"]["data"], {})

    def test_remove_player_requires_a_positive_click_count(self) -> None:
        action = {"type": "remove-player", "player_id": "guest-id"}

        self.assertFalse(_is_remove_player_click(action, 0))
        self.assertTrue(_is_remove_player_click(action, 1))

    def test_blackjack_summary_appears_below_title_in_larger_type(self) -> None:
        summary = (
            "Try to beat the dealer by getting as close to 21 as possible "
            "without going over."
        )
        layout = self.client.get("/_dash-layout").get_json()

        def find_summary(node):
            if isinstance(node, dict):
                if node.get("props", {}).get("children") == summary:
                    return node["props"]
                for value in node.values():
                    match = find_summary(value)
                    if match is not None:
                        return match
            elif isinstance(node, list):
                for value in node:
                    match = find_summary(value)
                    if match is not None:
                        return match
            return None

        summary_props = find_summary(layout)

        self.assertIsNotNone(summary_props)
        self.assertEqual(summary_props["style"]["fontSize"], "14px")

    def test_add_funds_button_opens_picker_on_request(self) -> None:
        result = self.trigger_callback(
            new_game_state(), "add-funds-button.n_clicks"
        )

        self.assertEqual(result["question-modal"]["style"]["display"], "flex")
        self.assertEqual(
            result["funding-amount-panel"]["style"]["display"], "block"
        )

    def test_hosted_game_cannot_open_funding_or_questions(self) -> None:
        state = new_game_state(hosted=True, initial_balance_cents=5_000)
        state["question_open"] = True

        result = self.trigger_callback(state, "add-funds-button.n_clicks")

        self.assertEqual(result["game-state"]["data"]["balance_cents"], 5_000)
        self.assertFalse(result["game-state"]["data"]["funding_picker_open"])
        self.assertEqual(result["question-modal"]["style"]["display"], "none")
        self.assertEqual(
            result["funding-amount-panel"]["style"]["display"], "none"
        )
        self.assertEqual(result["question-panel"]["style"]["display"], "none")
        self.assertEqual(result["balance-loaders"]["style"]["display"], "none")

    def test_funding_picker_can_be_closed_and_reopened(self) -> None:
        state = new_game_state()
        state["funding_picker_open"] = True

        result = self.trigger_callback(
            state, "close-funding-picker.n_clicks"
        )

        self.assertEqual(result["question-modal"]["style"]["display"], "none")
        self.assertEqual(
            result["funding-amount-panel"]["style"]["display"], "none"
        )

        reopened = self.trigger_callback(
            result["game-state"]["data"], "add-funds-button.n_clicks"
        )
        self.assertEqual(reopened["question-modal"]["style"]["display"], "flex")
        self.assertEqual(
            reopened["funding-amount-panel"]["style"]["display"], "block"
        )

    def test_dealer_ready_callback_enables_player_actions(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [
                    {"rank": "10", "suit": "♠"},
                    {"rank": "7", "suit": "♥"},
                ],
                "dealer": [
                    {"rank": "6", "suit": "♣"},
                    {"rank": "K", "suit": "♦"},
                ],
                "dealer_deal_ready": False,
            }
        )
        result = self.trigger_callback(
            state, "dealer-deal-ready-timer.n_intervals"
        )
        self.assertTrue(result["game-state"]["data"]["dealer_deal_ready"])
        self.assertFalse(result["hit-button"]["disabled"])
        self.assertFalse(result["stand-button"]["disabled"])
        self.assertEqual(result["betting-panel"]["style"]["display"], "none")
        self.assertEqual(result["hit-button"]["style"]["background"], "#f28c28")
        self.assertEqual(result["stand-button"]["style"]["background"], "#f28c28")
        self.assertEqual(result["split-button"]["style"]["display"], "none")

    def test_split_button_appears_for_a_ready_opening_pair(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [
                    {"rank": "8", "suit": "♠"},
                    {"rank": "8", "suit": "♥"},
                ],
                "dealer": [
                    {"rank": "6", "suit": "♣"},
                    {"rank": "K", "suit": "♦"},
                ],
                "dealer_deal_ready": False,
                "balance_cents": 19000,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "wager_debited": True,
            }
        )

        result = self.trigger_callback(
            state, "dealer-deal-ready-timer.n_intervals"
        )

        self.assertEqual(result["split-button"]["style"]["display"], "inline-block")

    def test_dealing_with_split_testing_uses_the_testing_pair(self) -> None:
        state = new_game_state()
        state.update(
            {
                "balance_cents": 2000,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "shoe": (
                    [{"rank": "2", "suit": "♠"} for _ in range(13)]
                    + [
                        {"rank": "A", "suit": "♠"},
                        {"rank": "K", "suit": "♠"},
                        {"rank": "8", "suit": "♥"},
                        {"rank": "8", "suit": "♣"},
                    ]
                ),
                "split_testing_mode": True,
            }
        )

        result = self.trigger_callback(state, "deal-button.n_clicks")
        dealt_player = result["game-state"]["data"]["player"]

        self.assertEqual([item["rank"] for item in dealt_player], ["8", "8"])

    def test_split_testing_wager_cannot_leave_split_unaffordable(self) -> None:
        state = new_game_state()
        state.update(
            {
                "balance_cents": 1000,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "split_testing_mode": True,
            }
        )

        result = self.trigger_callback(state, "deal-button.n_clicks")
        updated_state = result["game-state"]["data"]

        self.assertEqual(updated_state["phase"], "ready")
        self.assertEqual(updated_state["player"], [])
        self.assertIn("two equal wagers", updated_state["message"])

    def test_split_button_appears_after_deal_animation_in_testing_mode(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [
                    {"rank": "8", "suit": "♠"},
                    {"rank": "8", "suit": "♥"},
                ],
                "dealer": [
                    {"rank": "6", "suit": "♣"},
                    {"rank": "K", "suit": "♦"},
                ],
                "dealer_deal_ready": False,
                "split_testing_mode": True,
                "balance_cents": 1000,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "wager_debited": True,
            }
        )

        result = self.trigger_callback(
            state, "dealer-deal-ready-timer.n_intervals"
        )

        self.assertEqual(
            result["split-button"]["style"]["display"], "inline-block"
        )
        self.assertTrue(result["hit-button"]["disabled"])
        self.assertTrue(result["stand-button"]["disabled"])

    def test_split_hand_labels_include_each_total_and_status(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [
                    {"rank": "9", "suit": "♠"},
                    {"rank": "7", "suit": "♥"},
                ],
                "split_hands": [
                    [
                        {"rank": "5", "suit": "♣"},
                        {"rank": "9", "suit": "♦"},
                    ]
                ],
                "active_hand_index": 0,
                "hand_statuses": ["playing", "playing"],
                "dealer": [
                    {"rank": "6", "suit": "♣"},
                    {"rank": "K", "suit": "♦"},
                ],
                "dealer_deal_ready": True,
            }
        )

        player_cards = _table(state)[1]
        labels = [
            hand.children[0].children for hand in player_cards.children
        ]

        self.assertEqual(
            labels,
            ["Hand One: 16 - Active", "Hand Two: 14 - Up next"],
        )

    def test_split_button_callback_charges_and_stores_both_hands(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [
                    {"rank": "8", "suit": "♠"},
                    {"rank": "8", "suit": "♥"},
                ],
                "dealer": [
                    {"rank": "6", "suit": "♣"},
                    {"rank": "K", "suit": "♦"},
                ],
                "shoe": [
                    {"rank": "3", "suit": "♠"},
                    {"rank": "2", "suit": "♠"},
                ],
                "dealer_deal_ready": True,
                "balance_cents": 19000,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "wager_debited": True,
            }
        )

        result = self.trigger_callback(state, "split-button.n_clicks")
        updated_state = result["game-state"]["data"]

        self.assertTrue(updated_state["has_split"])
        self.assertEqual(updated_state["balance_cents"], 18000)
        self.assertEqual(len(updated_state["player"]), 2)
        self.assertEqual(len(updated_state["split_hands"]), 1)


if __name__ == "__main__":
    unittest.main()
