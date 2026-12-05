import unittest

from app import _table, app
from blackjack import new_game_state


class DashSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app.server.test_client()

    def trigger_callback(self, state: dict, changed_property: str) -> dict:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "game-state"
                for output in value["output"]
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
        outputs = [
            {"id": output.component_id, "property": output.component_property}
            for output in callback["output"]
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

    def test_dash_routes_are_available(self) -> None:
        for path in ("/", "/_dash-layout", "/_dash-dependencies"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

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
