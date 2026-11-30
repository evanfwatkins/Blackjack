import unittest
from typing import Dict

from blackjack import (
    INITIAL_BALANCE_CENTS,
    clear_bet,
    clear_finished_hand,
    clear_round_history,
    commit_bet,
    hand_total,
    hand_totals_by_card,
    hit,
    load_balance,
    new_game_state,
    place_bet,
    reveal_round_result,
    settle_bet,
    stand,
    start_round,
)


def card(rank: str, suit: str = "♠") -> Dict[str, str]:
    return {"rank": rank, "suit": suit}


class HandTotalTests(unittest.TestCase):
    def test_ace_can_count_as_eleven_or_one(self) -> None:
        self.assertEqual(hand_total([card("A"), card("8")]), 19)
        self.assertEqual(hand_total([card("A"), card("8"), card("5")]), 14)

    def test_face_cards_count_as_ten(self) -> None:
        self.assertEqual(hand_total([card("K"), card("Q")]), 20)

    def test_totals_progress_as_each_card_is_added(self) -> None:
        self.assertEqual(
            hand_totals_by_card([card("2"), card("7"), card("A")]),
            [2, 9, 20],
        )
        self.assertEqual(
            hand_totals_by_card([card("A"), card("8"), card("5")]),
            [11, 19, 14],
        )


class RoundTests(unittest.TestCase):
    def test_initial_deal_uses_four_cards_and_preserves_shoe(self) -> None:
        shoe = [card(str(rank)) for rank in range(2, 18)]
        state = start_round(shoe)
        self.assertEqual(len(state["player"]), 2)
        self.assertEqual(len(state["dealer"]), 2)
        self.assertEqual(len(state["shoe"]), 12)

    def test_hit_busts_and_finishes_round(self) -> None:
        state = {
            "shoe": [card("K")],
            "player": [card("K"), card("8")],
            "dealer": [card("5"), card("6")],
            "phase": "playing",
            "result": None,
            "message": "",
        }
        hit(state)
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(state["result"], "loss")

    def test_stand_dealer_draws_until_at_least_seventeen(self) -> None:
        state = {
            "shoe": [card("2"), card("2")],
            "player": [card("10"), card("9")],
            "dealer": [card("10"), card("4")],
            "phase": "playing",
            "result": None,
            "message": "",
        }
        stand(state)
        self.assertEqual(hand_total(state["dealer"]), 18)
        self.assertEqual(state["result"], "win")

    def test_blackjack_finishes_on_deal(self) -> None:
        shoe = [card("2")] * 11 + [card("7"), card("9"), card("K"), card("A")]
        state = start_round(shoe)
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(state["result"], "win")

    def test_round_history_is_recorded_when_result_is_revealed_only_once(self) -> None:
        state = new_game_state()
        self.assertFalse(state["result_revealed"])
        self.assertEqual(state["round_history"], [])
        state.update(
            {
                "phase": "finished",
                "result": "win",
                "dealer": [card("10"), card("7")],
                "player": [card("9"), card("8")],
            }
        )

        reveal_round_result(state)
        reveal_round_result(state)

        self.assertTrue(state["result_revealed"])
        self.assertEqual(
            state["round_history"],
            [
                {
                    "dealer": "10♠, 7♠ (17)",
                    "player": "9♠, 8♠ (17)",
                    "result": "Win",
                }
            ],
        )

    def test_round_history_survives_starting_another_hand(self) -> None:
        bank_state = new_game_state()
        bank_state["round_history"].append(
            {"dealer": "K♠, 8♥ (18)", "player": "10♣, 7♦ (17)", "result": "Loss"}
        )
        shoe = [card("2")] * 11 + [card("7"), card("9"), card("K"), card("8")]

        next_state = start_round(shoe, bank_state)

        self.assertEqual(next_state["round_history"], bank_state["round_history"])

    def test_round_history_can_be_cleared(self) -> None:
        state = new_game_state()
        state["round_history"].append(
            {"dealer": "K♠ (10)", "player": "9♥ (9)", "result": "Win"}
        )

        clear_round_history(state)

        self.assertEqual(state["round_history"], [])

    def test_wager_settlement_waits_until_dealer_result_is_revealed(self) -> None:
        state = new_game_state()
        place_bet(state, 1000)
        commit_bet(state)
        state.update(
            {
                "phase": "playing",
                "shoe": [card("2"), card("2")],
                "player": [card("10"), card("9")],
                "dealer": [card("10"), card("4")],
            }
        )

        stand(state)

        self.assertEqual(state["result"], "win")
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS - 1000)
        self.assertEqual(state["bet_cents"], 1000)
        self.assertEqual(state["round_history"], [])

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS + 1000)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(len(state["round_history"]), 1)


class BettingTests(unittest.TestCase):
    def test_new_game_starts_with_two_hundred_dollars(self) -> None:
        self.assertEqual(new_game_state()["balance_cents"], 20_000)

    def test_loading_balance_adds_each_selected_amount(self) -> None:
        state = new_game_state()
        load_balance(state, 500)
        load_balance(state, 1000)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS + 1500)

    def test_chips_accumulate_without_deducting_until_deal(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        place_bet(state, 2500)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)
        self.assertEqual(state["bet_cents"], 3000)
        self.assertEqual(state["table_chips"], {"500": 1, "2500": 1})
        self.assertFalse(state["wager_settled"])
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)

    def test_clearing_undealt_bet_clears_chips_without_changing_balance(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        place_bet(state, 1000)
        clear_bet(state)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["table_chips"], {})
        self.assertTrue(state["wager_settled"])

    def test_chip_cannot_exceed_available_balance(self) -> None:
        state = new_game_state()
        state["balance_cents"] = 400
        place_bet(state, 200)
        place_bet(state, 500)
        self.assertEqual(state["balance_cents"], 400)
        self.assertEqual(state["bet_cents"], 200)
        self.assertIn("Not enough balance", state["message"])

    def test_bet_is_debited_on_deal_and_win_pays_profit_once(self) -> None:
        state = new_game_state()
        place_bet(state, 1000)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)
        commit_bet(state)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS - 1000)
        self.assertEqual(state["balance_flash"][-1]["amount_cents"], -1000)
        commit_bet(state)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS - 1000)
        state.update({"phase": "finished", "result": "win"})
        settle_bet(state)
        first_balance = state["balance_cents"]
        settle_bet(state)
        self.assertEqual(first_balance, INITIAL_BALANCE_CENTS + 1000)
        self.assertEqual(state["balance_cents"], first_balance)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["table_chips"], {})
        self.assertEqual(
            [flash["amount_cents"] for flash in state["balance_flash"]],
            [-1000, 1000],
        )

    def test_push_refunds_and_loss_keeps_the_stake(self) -> None:
        push_state = new_game_state()
        place_bet(push_state, 2500)
        commit_bet(push_state)
        push_state.update({"phase": "finished", "result": "push"})
        settle_bet(push_state)
        self.assertEqual(push_state["balance_cents"], INITIAL_BALANCE_CENTS)
        self.assertEqual(push_state["balance_flash"][-1]["amount_cents"], 2500)

        loss_state = new_game_state()
        place_bet(loss_state, 2500)
        commit_bet(loss_state)
        loss_state.update({"phase": "finished", "result": "loss"})
        settle_bet(loss_state)
        self.assertEqual(loss_state["balance_cents"], INITIAL_BALANCE_CENTS - 2500)
        self.assertEqual(loss_state["balance_flash"][-1]["amount_cents"], -2500)
        self.assertEqual(loss_state["bet_cents"], 0)
        self.assertEqual(loss_state["table_chips"], {})

    def test_natural_blackjack_pays_three_to_two(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        commit_bet(state)
        state.update(
            {"phase": "finished", "result": "win", "player_blackjack": True}
        )
        settle_bet(state)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS + 750)
        self.assertEqual(
            [flash["amount_cents"] for flash in state["balance_flash"]],
            [-500, 750],
        )

    def test_chips_and_bet_remain_through_hand_until_settlement(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        commit_bet(state)
        shoe = [card("2")] * 11 + [card("7"), card("9"), card("K"), card("8")]
        state = start_round(shoe, state)
        self.assertEqual(state["table_chips"], {"500": 1})
        self.assertEqual(state["bet_cents"], 500)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS - 500)
        stand(state)
        reveal_round_result(state)
        self.assertEqual(state["table_chips"], {})
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)
        self.assertTrue(state["wager_settled"])

    def test_new_wager_replaces_settled_table_chips(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        commit_bet(state)
        state.update({"phase": "finished", "result": "loss"})
        settle_bet(state)
        clear_finished_hand(state)
        place_bet(state, 1000)
        self.assertEqual(state["bet_cents"], 1000)
        self.assertEqual(state["table_chips"], {"1000": 1})
        self.assertEqual(state["phase"], "ready")
        self.assertEqual(state["player"], [])

    def test_finished_cards_remain_until_explicit_cleanup(self) -> None:
        state = new_game_state()
        state.update(
            {
                "phase": "finished",
                "result": "loss",
                "player": [card("10"), card("8")],
                "dealer": [card("K"), card("9")],
            }
        )
        place_bet(state, 500)
        self.assertEqual(len(state["player"]), 2)
        self.assertEqual(len(state["dealer"]), 2)
        self.assertEqual(state["phase"], "finished")

        state["cards_exiting"] = True
        clear_finished_hand(state)
        self.assertEqual(state["player"], [])
        self.assertEqual(state["dealer"], [])
        self.assertEqual(state["phase"], "ready")
        self.assertFalse(state["cards_exiting"])

    def test_bust_settles_wager_as_a_loss(self) -> None:
        state = new_game_state()
        place_bet(state, 500)
        commit_bet(state)
        state.update(
            {
                "phase": "playing",
                "shoe": [card("K")],
                "player": [card("K"), card("8")],
                "dealer": [card("5"), card("6")],
            }
        )
        hit(state)
        self.assertEqual(state["phase"], "finished")
        reveal_round_result(state)
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS - 500)
        self.assertTrue(state["wager_settled"])


if __name__ == "__main__":
    unittest.main()
