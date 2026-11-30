"""Blackjack round logic for the Dash interface."""

import random
from typing import Dict, List, Optional

RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
SUITS = ("♠", "♥", "♦", "♣")
Card = Dict[str, str]
INITIAL_BALANCE_CENTS = 20_000


def new_shoe() -> List[Card]:
    shoe = [{"rank": rank, "suit": suit} for suit in SUITS for rank in RANKS]
    random.shuffle(shoe)
    return shoe


def hand_total(hand: List[Card]) -> int:
    total = sum(
        11 if card["rank"] == "A" else 10 if card["rank"] in ("J", "Q", "K") else int(card["rank"])
        for card in hand
    )
    aces = sum(card["rank"] == "A" for card in hand)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def hand_totals_by_card(hand: List[Card]) -> List[int]:
    return [hand_total(hand[:index + 1]) for index in range(len(hand))]


def _is_blackjack(hand: List[Card]) -> bool:
    return len(hand) == 2 and hand_total(hand) == 21


def _finish_after_dealer_play(state: dict) -> dict:
    while hand_total(state["dealer"]) < 17:
        state["dealer"].append(state["shoe"].pop())

    player_total = hand_total(state["player"])
    dealer_total = hand_total(state["dealer"])
    if dealer_total > 21 or player_total > dealer_total:
        state["result"] = "win"
        state["message"] = "You win!"
    elif player_total < dealer_total:
        state["result"] = "loss"
        state["message"] = "Dealer wins this round."
    else:
        state["result"] = "push"
        state["message"] = "It's a push."
    state["phase"] = "finished"
    return state


def new_game_state() -> dict:
    return {
        "phase": "ready",
        "result": None,
        "message": "Choose chips to set your bet.",
        "player": [],
        "dealer": [],
        "player_blackjack": False,
        "balance_cents": INITIAL_BALANCE_CENTS,
        "bet_cents": 0,
        "table_chips": {},
        "wager_settled": True,
        "wager_debited": False,
        "balance_flash": [],
        "balance_flash_id": 0,
        "cards_exiting": False,
        "result_revealed": False,
        "history_recorded": False,
        "round_history": [],
    }


def load_balance(state: dict, amount_cents: int) -> dict:
    if amount_cents <= 0:
        raise ValueError("Balance additions must be positive.")
    if state["phase"] == "playing":
        state["message"] = "You can't add to your balance during a hand."
        return state
    state["balance_cents"] += amount_cents
    state["message"] = "Added ${:,.0f} to your balance.".format(amount_cents // 100)
    return state


def place_bet(state: dict, amount_cents: int) -> dict:
    if amount_cents <= 0:
        raise ValueError("Bet chips must have a positive value.")
    if state["phase"] in ("playing", "finished"):
        state["message"] = "Wait for the hand to clear before placing another bet."
        return state
    if amount_cents > state["balance_cents"] - state["bet_cents"]:
        state["message"] = "Not enough balance for that chip."
        return state
    if state["wager_settled"]:
        state["bet_cents"] = 0
        state["table_chips"] = {}
        state["wager_settled"] = False
        state["wager_debited"] = False
        state["phase"] = "ready"
        state["result"] = None
        state["player"] = []
        state["dealer"] = []
        state["player_blackjack"] = False

    state["bet_cents"] += amount_cents
    denomination = str(amount_cents)
    state["table_chips"][denomination] = state["table_chips"].get(denomination, 0) + 1
    dollars, cents = divmod(state["bet_cents"], 100)
    state["message"] = "Bet ${:,.0f}.{:02d}. Add chips or deal.".format(
        dollars, cents
    )
    return state


def clear_finished_hand(state: dict) -> dict:
    if state["phase"] != "finished":
        return state
    state["player"] = []
    state["dealer"] = []
    state["player_blackjack"] = False
    state["cards_exiting"] = False
    state["phase"] = "ready"
    state["result"] = None
    state["message"] = "Choose chips to set your bet."
    state["result_revealed"] = False
    state["history_recorded"] = False
    state.pop("card_exit_delay_ms", None)
    state.pop("result_reveal_delay_ms", None)
    return state


def reveal_round_result(state: dict) -> dict:
    if state["phase"] != "finished":
        return state
    state["result_revealed"] = True
    if not state.get("history_recorded", False):
        def format_hand(hand: List[Card]) -> str:
            return ", ".join(
                "{}{}".format(card["rank"], card["suit"]) for card in hand
            )

        state.setdefault("round_history", []).append(
            {
                "dealer": "{} ({})".format(
                    format_hand(state["dealer"]), hand_total(state["dealer"])
                ),
                "player": "{} ({})".format(
                    format_hand(state["player"]), hand_total(state["player"])
                ),
                "result": {
                    "win": "Win",
                    "loss": "Loss",
                    "push": "Push",
                }[state["result"]],
            }
        )
        state["history_recorded"] = True
    return settle_bet(state)


def clear_round_history(state: dict) -> dict:
    state["round_history"] = []
    return state


def clear_bet(state: dict) -> dict:
    if state["phase"] != "ready" or state["wager_settled"]:
        state["message"] = "You can only clear your bet before the deal."
        return state
    state["bet_cents"] = 0
    state["table_chips"] = {}
    state["wager_settled"] = True
    state["wager_debited"] = False
    state["message"] = "Bet cleared. Your balance is unchanged."
    return state


def settle_bet(state: dict) -> dict:
    if (
        state["phase"] != "finished"
        or state.get("wager_settled", True)
        or not state.get("wager_debited")
    ):
        return state

    if state["result"] == "push":
        state["balance_cents"] += state["bet_cents"]
        _set_balance_flash(state, state["bet_cents"], "win")
    elif state["result"] == "win":
        payout_multiplier = 3 if state.get("player_blackjack") else 2
        winnings = state["bet_cents"] * payout_multiplier // 2
        state["balance_cents"] += state["bet_cents"] + winnings
        _set_balance_flash(state, winnings, "win")
    state["bet_cents"] = 0
    state["table_chips"] = {}
    state["wager_settled"] = True
    state["wager_debited"] = False
    return state


def _set_balance_flash(state: dict, amount_cents: int, kind: str) -> None:
    state["balance_flash_id"] = state.get("balance_flash_id", 0) + 1
    state.setdefault("balance_flash", []).append(
        {
            "id": state["balance_flash_id"],
            "amount_cents": amount_cents,
            "kind": kind,
        }
    )


def commit_bet(state: dict) -> dict:
    if (
        state["phase"] != "ready"
        or state["wager_settled"]
        or state.get("wager_debited")
        or state["bet_cents"] <= 0
    ):
        state["message"] = "Choose at least one chip before dealing."
        return state
    state["balance_cents"] -= state["bet_cents"]
    state["wager_debited"] = True
    state["balance_flash"] = []
    _set_balance_flash(state, -state["bet_cents"], "loss")
    return state


def start_round(
    shoe: Optional[List[Card]] = None, bank_state: Optional[dict] = None
) -> dict:
    cards = shoe if shoe and len(shoe) >= 15 else new_shoe()
    state = {
        "shoe": cards,
        "player": [cards.pop(), cards.pop()],
        "dealer": [cards.pop(), cards.pop()],
        "phase": "playing",
        "result": None,
        "message": "Your move. Hit or stand?",
        "player_blackjack": False,
        "result_revealed": False,
        "history_recorded": False,
    }
    if bank_state is not None:
        for key in (
            "balance_cents",
            "bet_cents",
            "table_chips",
            "wager_settled",
            "wager_debited",
            "balance_flash",
            "balance_flash_id",
            "round_history",
        ):
            state[key] = (
                bank_state.get(key, [])
                if key == "round_history"
                else bank_state[key]
            )

    player_natural = _is_blackjack(state["player"])
    dealer_natural = _is_blackjack(state["dealer"])
    state["player_blackjack"] = player_natural
    if player_natural or dealer_natural:
        state["phase"] = "finished"
        if player_natural and dealer_natural:
            state["result"] = "push"
            state["message"] = "Both have blackjack. It's a push."
        elif player_natural:
            state["result"] = "win"
            state["message"] = "Blackjack! You win."
        else:
            state["result"] = "loss"
            state["message"] = "Dealer has blackjack."
    return state


def hit(state: dict) -> dict:
    if state["phase"] != "playing":
        return state
    state["player"].append(state["shoe"].pop())
    total = hand_total(state["player"])
    if total > 21:
        state["phase"] = "finished"
        state["result"] = "loss"
        state["message"] = "Bust! Dealer wins this round."
    elif total == 21:
        _finish_after_dealer_play(state)
    return state


def stand(state: dict) -> dict:
    if state["phase"] == "playing":
        _finish_after_dealer_play(state)
    return state
