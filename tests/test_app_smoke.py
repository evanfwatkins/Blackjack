import unittest

from app import app
from blackjack import new_game_state


class DashSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app.server.test_client()

    def test_dash_routes_are_available(self) -> None:
        for path in ("/", "/_dash-layout", "/_dash-dependencies"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_dealer_ready_callback_enables_player_actions(self) -> None:
        callback_key, callback = next(
            (key, value)
            for key, value in app.callback_map.items()
            if any(
                output.component_id == "game-state"
                for output in value["output"]
            )
        )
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
        inputs = [
            {
                "id": item["id"],
                "property": item["property"],
                "value": (
                    1
                    if item["id"] == "dealer-deal-ready-timer"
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
                "changedPropIds": ["dealer-deal-ready-timer.n_intervals"],
            },
        )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()["response"]
        self.assertTrue(result["game-state"]["data"]["dealer_deal_ready"])
        self.assertFalse(result["hit-button"]["disabled"])
        self.assertFalse(result["stand-button"]["disabled"])


if __name__ == "__main__":
    unittest.main()
