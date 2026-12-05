import unittest
from typing import Dict
from unittest.mock import patch

from blackjack import (
    INITIAL_BALANCE_CENTS,
    FUNDING_AMOUNTS,
    FUNDING_QUESTIONS,
    answer_funding_question,
    can_hit_or_stand,
    can_add_bet_chip_cents,
    can_split_hand,
    clear_bet,
    clear_finished_hand,
    clear_round_history,
    close_learning_summary,
    commit_bet,
    hand_total,
    hand_totals_by_card,
    hit,
    is_valid_wager_cents,
    load_balance,
    max_valid_wager_cents,
    new_game_state,
    open_funding_picker,
    player_hands,
    place_all_in,
    place_bet,
    reveal_round_result,
    settle_bet,
    split_hand,
    stand,
    start_round,
)

FUNDED_BALANCE_CENTS = 20_000


def card(rank: str, suit: str = "♠") -> Dict[str, str]:
    return {"rank": rank, "suit": suit}


def funded_game_state() -> dict:
    state = new_game_state()
    state["balance_cents"] = FUNDED_BALANCE_CENTS
    state["funding_picker_open"] = False
    return state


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
        self.assertEqual(state["bet_cents"], 0)

    def test_split_testing_deals_a_pair_and_requires_splitting_first(self) -> None:
        bank_state = funded_game_state()
        bank_state.update(
            {
                "bet_cents": 1000,
                "wager_debited": True,
                "wager_settled": False,
                "balance_cents": FUNDED_BALANCE_CENTS - 1000,
            }
        )
        shoe = (
            [card("2")] * 13
            + [card("A"), card("K"), card("8", "♥"), card("8", "♣")]
        )

        state = start_round(shoe, bank_state, split_testing=True)

        self.assertEqual([item["rank"] for item in state["player"]], ["8", "8"])
        self.assertEqual(state["phase"], "playing")
        self.assertTrue(state["split_testing_mode"])
        self.assertFalse(can_hit_or_stand(state))
        state["dealer_deal_ready"] = True
        player_before_split = list(state["player"])
        hit(state)
        stand(state)
        self.assertEqual(state["player"], player_before_split)
        self.assertTrue(can_split_hand(state))

        split_hand(state)

        self.assertTrue(can_hit_or_stand(state))

    def test_split_testing_reshuffles_if_no_pair_of_eights_remains(self) -> None:
        fresh_shoe = [card("8", "♥"), card("8", "♣")] + [card("2")] * 15
        with patch("blackjack.new_shoe", return_value=fresh_shoe):
            state = start_round([card("2")] * 15, split_testing=True)

        self.assertEqual([item["rank"] for item in state["player"]], ["8", "8"])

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

    def test_round_reshuffles_if_dealer_runs_out_of_cards(self) -> None:
        state = start_round([card("2")] * 15)
        state["dealer_deal_ready"] = True
        for _ in range(8):
            hit(state)

        with patch("blackjack.new_shoe", return_value=[card("2")] * 52):
            stand(state)

        self.assertEqual(state["phase"], "finished")
        self.assertEqual(hand_total(state["dealer"]), 18)
        self.assertEqual(len(state["shoe"]), 48)

    def test_blackjack_finishes_on_deal(self) -> None:
        shoe = [card("2")] * 11 + [card("7"), card("9"), card("K"), card("A")]
        state = start_round(shoe)
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(state["result"], "win")

    def test_player_actions_wait_for_initial_dealer_deal(self) -> None:
        state = start_round([card("2")] * 16)

        self.assertFalse(state["dealer_deal_ready"])
        hit(state)
        stand(state)
        self.assertEqual(len(state["player"]), 2)
        self.assertEqual(len(state["dealer"]), 2)
        self.assertEqual(state["phase"], "playing")

        state["dealer_deal_ready"] = True
        hit(state)
        self.assertEqual(len(state["player"]), 3)

    def test_round_history_is_recorded_when_result_is_revealed_only_once(self) -> None:
        state = funded_game_state()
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

    def test_solo_player_can_go_all_in(self) -> None:
        state = funded_game_state()

        place_all_in(state)

        self.assertEqual(state["bet_cents"], state["balance_cents"])
        self.assertEqual(state["table_chips"], {str(state["balance_cents"]): 1})
        self.assertEqual(state["phase"], "ready")

    def test_wagers_must_be_even_dollar_amounts(self) -> None:
        state = funded_game_state()
        place_bet(state, 500)

        self.assertFalse(is_valid_wager_cents(state["bet_cents"]))
        self.assertEqual(max_valid_wager_cents(2_500), 2_000)
        commit_bet(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertFalse(state["wager_debited"])
        self.assertIn("$10 increments", state["message"])

    def test_chip_cannot_leave_unbet_balance_too_small_to_complete_wager(self) -> None:
        self.assertFalse(
            can_add_bet_chip_cents(98_000, 98_500, 500)
        )
        self.assertTrue(
            can_add_bet_chip_cents(98_000, 99_000, 500)
        )

    def test_solo_player_cannot_select_unfinishable_five_dollar_chip(self) -> None:
        state = funded_game_state()
        state.update(
            {
                "balance_cents": 98_500,
                "bet_cents": 98_000,
                "table_chips": {"98000": 1},
                "wager_settled": False,
            }
        )

        place_bet(state, 500)

        self.assertEqual(state["bet_cents"], 98_000)
        self.assertIn("too little balance", state["message"])

    def test_all_in_uses_max_valid_wager_and_preserves_remainder(self) -> None:
        state = funded_game_state()
        state["balance_cents"] = 2_500

        place_all_in(state)

        self.assertEqual(state["bet_cents"], 2_000)
        self.assertEqual(state["table_chips"], {"2000": 1})
        self.assertIn("$5 remains unbet", state["message"])

    def test_all_in_requires_at_least_ten_dollars(self) -> None:
        state = funded_game_state()
        state["balance_cents"] = 500

        place_all_in(state)

        self.assertEqual(state["bet_cents"], 0)
        self.assertIn("valid $10 wager", state["message"])

    def test_wager_settlement_waits_until_dealer_result_is_revealed(self) -> None:
        state = funded_game_state()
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
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 1000)
        self.assertEqual(state["bet_cents"], 1000)
        self.assertEqual(state["round_history"], [])

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS + 1000)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(len(state["round_history"]), 1)


class BettingTests(unittest.TestCase):
    def test_new_game_starts_at_zero_without_opening_reward_picker(self) -> None:
        state = new_game_state()
        self.assertEqual(state["balance_cents"], INITIAL_BALANCE_CENTS)
        self.assertFalse(state["funding_picker_open"])
        self.assertFalse(state["question_open"])
        self.assertEqual(state["message"], "Add to your balance to start playing.")

    def test_split_testing_bets_leave_balance_for_the_second_wager(self) -> None:
        state = funded_game_state()
        state["split_testing_mode"] = True

        place_bet(state, FUNDED_BALANCE_CENTS)

        self.assertEqual(state["bet_cents"], 0)
        self.assertIn("two equal wagers", state["message"])

        place_bet(state, FUNDED_BALANCE_CENTS // 2)

        self.assertEqual(state["bet_cents"], FUNDED_BALANCE_CENTS // 2)

    def test_incorrect_answers_keep_question_and_reveal_hint_after_two(self) -> None:
        state = new_game_state()
        open_funding_picker(state)
        load_balance(state, 10_000)
        question = state["current_question"]
        incorrect_answer = next(
            option["value"]
            for option in question["options"]
            if option["value"] != question["answer"]
        )
        answer_funding_question(state, incorrect_answer)
        self.assertEqual(state["balance_cents"], 0)
        self.assertEqual(state["balance_flash"], [])
        self.assertTrue(state["question_open"])
        self.assertEqual(state["current_question"], question)
        self.assertEqual(state["question_attempts"], 1)

        answer_funding_question(state, incorrect_answer)

        self.assertEqual(state["balance_cents"], 0)
        self.assertEqual(state["current_question"], question)
        self.assertEqual(state["question_attempts"], 2)

        answer_funding_question(state, question["answer"])
        self.assertEqual(state["balance_cents"], 10_000)
        self.assertEqual(
            state["balance_flash"],
            [{"id": 1, "amount_cents": 10_000, "kind": "win"}],
        )
        self.assertFalse(state["question_open"])

    def test_selected_amount_controls_reward_and_question_tier(self) -> None:
        for funding_amount in FUNDING_AMOUNTS:
            with self.subTest(amount=funding_amount["amount_cents"]):
                state = new_game_state()
                open_funding_picker(state)
                load_balance(state, funding_amount["amount_cents"])

                self.assertEqual(
                    state["current_question"]["amount_cents"],
                    funding_amount["amount_cents"],
                )

                answer_funding_question(
                    state, state["current_question"]["answer"]
                )

                self.assertEqual(
                    state["balance_cents"], funding_amount["amount_cents"]
                )
                self.assertEqual(
                    state["balance_flash"][-1]["amount_cents"],
                    funding_amount["amount_cents"],
                )

    def test_each_reward_tier_has_at_least_eighteen_hinted_questions(self) -> None:
        for funding_amount in FUNDING_AMOUNTS:
            with self.subTest(amount=funding_amount["amount_cents"]):
                questions = [
                    question
                    for question in FUNDING_QUESTIONS
                    if question["amount_cents"] == funding_amount["amount_cents"]
                ]
                self.assertGreaterEqual(len(questions), 18)
                for question in questions:
                    self.assertTrue(question["hint"])
                    self.assertTrue(question["source"]["label"])
                    self.assertTrue(question["source"]["url"].startswith("https://"))
                    self.assertIn(
                        question["answer"],
                        [option["value"] for option in question["options"]],
                    )

    def test_beginner_question_uses_a_python_coding_task_not_arithmetic(self) -> None:
        beginner_questions = [
            question
            for question in FUNDING_QUESTIONS
            if question["amount_cents"] == 1_000
        ]
        prompts = [question["prompt"] for question in beginner_questions]
        coding_question = next(
            question
            for question in beginner_questions
            if "keep only positive values" in question["prompt"]
        )

        self.assertNotIn("What is the value of 2 + 3?", prompts)
        self.assertTrue(
            any(
                option["label"].endswith(
                    "[number for number in numbers if number > 0]"
                )
                for option in coding_question["options"]
            )
        )
        self.assertEqual(coding_question["answer"], "A")

    def test_summary_must_be_closed_before_betting(self) -> None:
        state = new_game_state()
        open_funding_picker(state)
        load_balance(state, 1_000)
        question = state["current_question"]

        answer_funding_question(state, question["answer"])

        self.assertTrue(state["summary_open"])
        self.assertEqual(state["learning_summary"]["prompt"], question["prompt"])
        self.assertEqual(
            state["learning_summary"]["answer"],
            next(
                option["label"]
                for option in question["options"]
                if option["value"] == question["answer"]
            ),
        )
        self.assertEqual(
            state["learning_summary"]["source"], question["source"]
        )
        place_bet(state, 500)
        self.assertEqual(state["bet_cents"], 0)
        self.assertIn("Close the learning summary", state["message"])

        close_learning_summary(state)
        place_bet(state, 500)

        self.assertFalse(state["summary_open"])
        self.assertEqual(state["bet_cents"], 500)

    def test_add_funds_is_unavailable_with_a_positive_balance(self) -> None:
        state = new_game_state()
        open_funding_picker(state)
        load_balance(state, 10_000)
        answer_funding_question(state, state["current_question"]["answer"])

        open_funding_picker(state)
        load_balance(state, 10_000)

        self.assertEqual(state["balance_cents"], 10_000)
        self.assertFalse(state["funding_picker_open"])
        self.assertFalse(state["question_open"])

    def test_balance_below_minimum_wager_can_be_topped_up(self) -> None:
        state = new_game_state()
        state["balance_cents"] = 500

        open_funding_picker(state)
        load_balance(state, 1_000)
        answer_funding_question(state, state["current_question"]["answer"])

        self.assertEqual(state["balance_cents"], 1_500)

    def test_zero_balance_after_settlement_opens_funding_question(self) -> None:
        state = funded_game_state()
        state["balance_cents"] = 1_000
        place_bet(state, 1_000)
        commit_bet(state)
        state.update({"phase": "finished", "result": "loss"})

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], 0)
        self.assertTrue(state["funding_picker_open"])
        self.assertFalse(state["question_open"])
        self.assertIsNone(state["current_question"])

    def test_sub_minimum_balance_after_loss_opens_funding_picker(self) -> None:
        state = funded_game_state()
        state["balance_cents"] = 1_500
        place_bet(state, 1_000)
        commit_bet(state)
        state.update({"phase": "finished", "result": "loss"})

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], 500)
        self.assertTrue(state["funding_picker_open"])

    def test_chips_accumulate_without_deducting_until_deal(self) -> None:
        state = funded_game_state()
        place_bet(state, 500)
        place_bet(state, 2500)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertEqual(state["bet_cents"], 3000)
        self.assertEqual(state["table_chips"], {"500": 1, "2500": 1})
        self.assertFalse(state["wager_settled"])

    def test_clearing_undealt_bet_clears_chips_without_changing_balance(self) -> None:
        state = funded_game_state()
        place_bet(state, 500)
        place_bet(state, 1000)
        clear_bet(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["table_chips"], {})
        self.assertTrue(state["wager_settled"])

    def test_chip_cannot_exceed_available_balance(self) -> None:
        state = funded_game_state()
        state["balance_cents"] = 400
        place_bet(state, 200)
        place_bet(state, 500)
        self.assertEqual(state["balance_cents"], 400)
        self.assertEqual(state["bet_cents"], 200)
        self.assertIn("Not enough balance", state["message"])

    def test_bet_is_debited_on_deal_and_win_pays_profit_once(self) -> None:
        state = funded_game_state()
        place_bet(state, 1000)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        commit_bet(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 1000)
        self.assertEqual(state["balance_flash"][-1]["amount_cents"], -1000)
        commit_bet(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 1000)
        state.update({"phase": "finished", "result": "win"})
        settle_bet(state)
        first_balance = state["balance_cents"]
        settle_bet(state)
        self.assertEqual(first_balance, FUNDED_BALANCE_CENTS + 1000)
        self.assertEqual(state["balance_cents"], first_balance)
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["table_chips"], {})
        self.assertEqual(
            [flash["amount_cents"] for flash in state["balance_flash"]],
            [-1000, 1000],
        )

    def test_push_refunds_and_loss_keeps_the_stake(self) -> None:
        push_state = funded_game_state()
        place_bet(push_state, 1_000)
        commit_bet(push_state)
        push_state.update({"phase": "finished", "result": "push"})
        settle_bet(push_state)
        self.assertEqual(push_state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertEqual(push_state["balance_flash"][-1]["amount_cents"], 1_000)

        loss_state = funded_game_state()
        place_bet(loss_state, 1_000)
        commit_bet(loss_state)
        loss_state.update({"phase": "finished", "result": "loss"})
        settle_bet(loss_state)
        self.assertEqual(loss_state["balance_cents"], FUNDED_BALANCE_CENTS - 1_000)
        self.assertEqual(loss_state["balance_flash"][-1]["amount_cents"], -1_000)
        self.assertEqual(loss_state["bet_cents"], 0)
        self.assertEqual(loss_state["table_chips"], {})

    def test_natural_blackjack_pays_three_to_two(self) -> None:
        state = funded_game_state()
        place_bet(state, 1_000)
        commit_bet(state)
        state.update(
            {"phase": "finished", "result": "win", "player_blackjack": True}
        )
        settle_bet(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS + 1_500)
        self.assertEqual(
            [flash["amount_cents"] for flash in state["balance_flash"]],
            [-1_000, 1_500],
        )

    def test_chips_and_bet_remain_through_hand_until_settlement(self) -> None:
        state = funded_game_state()
        place_bet(state, 1_000)
        commit_bet(state)
        shoe = [card("2")] * 11 + [card("7"), card("9"), card("K"), card("8")]
        state = start_round(shoe, state)
        self.assertEqual(state["table_chips"], {"1000": 1})
        self.assertEqual(state["bet_cents"], 1_000)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 1_000)
        state["dealer_deal_ready"] = True
        stand(state)
        reveal_round_result(state)
        self.assertEqual(state["table_chips"], {})
        self.assertEqual(state["bet_cents"], 0)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertTrue(state["wager_settled"])

    def test_new_wager_replaces_settled_table_chips(self) -> None:
        state = funded_game_state()
        place_bet(state, 1_000)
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
        state = funded_game_state()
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
        state = funded_game_state()
        place_bet(state, 1_000)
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
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 1_000)
        self.assertTrue(state["wager_settled"])


class SplittingTests(unittest.TestCase):
    def split_ready_state(
        self,
        first_rank: str = "8",
        second_rank: str = "8",
        balance_cents: int = FUNDED_BALANCE_CENTS - 1000,
        shoe: list = None,
    ) -> dict:
        state = funded_game_state()
        state.update(
            {
                "phase": "playing",
                "player": [card(first_rank), card(second_rank, "♥")],
                "dealer": [card("10"), card("6", "♦")],
                "shoe": shoe if shoe is not None else [card("3"), card("2")],
                "dealer_deal_ready": True,
                "balance_cents": balance_cents,
                "bet_cents": 1000,
                "table_chips": {"1000": 1},
                "wager_settled": False,
                "wager_debited": True,
            }
        )
        return state

    def test_split_requires_matching_ranks_ready_hand_and_second_wager(self) -> None:
        eligible = self.split_ready_state()
        self.assertTrue(can_split_hand(eligible))

        self.assertFalse(
            can_split_hand(self.split_ready_state("8", "9"))
        )
        self.assertFalse(
            can_split_hand(self.split_ready_state(balance_cents=999))
        )
        not_ready = self.split_ready_state()
        not_ready["dealer_deal_ready"] = False
        self.assertFalse(can_split_hand(not_ready))

    def test_split_deducts_second_stake_and_creates_two_hands(self) -> None:
        state = self.split_ready_state()

        split_hand(state)

        self.assertEqual(player_hands(state), [[card("8"), card("2")], [card("8", "♥"), card("3")]])
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS - 2000)
        self.assertEqual(state["bet_cents"], 2000)
        self.assertEqual(state["table_chips"], {"1000": 2})
        self.assertEqual(state["hand_bets_cents"], [1000, 1000])
        self.assertTrue(state["has_split"])
        self.assertFalse(can_split_hand(state))

    def test_split_hands_play_sequentially_and_settle_each_wager(self) -> None:
        state = self.split_ready_state(
            shoe=[card("2"), card("10"), card("3"), card("2")]
        )
        split_hand(state)

        hit(state)
        self.assertEqual(state["active_hand_index"], 0)
        stand(state)
        self.assertEqual(state["active_hand_index"], 1)
        self.assertEqual(state["phase"], "playing")
        stand(state)

        self.assertEqual(state["phase"], "finished")
        self.assertEqual(state["hand_outcomes"], ["win", "loss"])
        self.assertEqual(state["result"], "mixed")
        reveal_round_result(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertTrue(state["wager_settled"])
        self.assertEqual(state["bet_cents"], 0)

    def test_split_pushes_refund_each_stake(self) -> None:
        state = self.split_ready_state(
            shoe=[card("10"), card("10")]
        )
        state["dealer"] = [card("10"), card("8", "♦")]
        split_hand(state)

        stand(state)
        stand(state)
        self.assertEqual(state["hand_outcomes"], ["push", "push"])

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS)
        self.assertEqual(state["balance_flash"][-1]["amount_cents"], 2000)

    def test_losing_both_split_hands_at_zero_prompts_for_funding(self) -> None:
        state = self.split_ready_state(
            balance_cents=1000,
            shoe=[card("3"), card("2")],
        )
        state["dealer"] = [card("10"), card("10", "♦")]
        split_hand(state)

        stand(state)
        stand(state)
        self.assertEqual(state["hand_outcomes"], ["loss", "loss"])

        reveal_round_result(state)

        self.assertEqual(state["balance_cents"], 0)
        self.assertTrue(state["funding_picker_open"])

    def test_split_aces_receive_one_card_each_and_do_not_get_natural_bonus(self) -> None:
        state = self.split_ready_state(
            first_rank="A",
            second_rank="A",
            shoe=[card("9"), card("10")],
        )
        state["dealer"] = [card("10"), card("8", "♦")]

        split_hand(state)

        self.assertEqual(state["phase"], "finished")
        self.assertEqual(player_hands(state), [[card("A"), card("10")], [card("A", "♥"), card("9")]])
        self.assertEqual(state["hand_outcomes"], ["win", "win"])
        self.assertEqual(state["result"], "win")
        reveal_round_result(state)
        self.assertEqual(state["balance_cents"], FUNDED_BALANCE_CENTS + 2000)


if __name__ == "__main__":
    unittest.main()
