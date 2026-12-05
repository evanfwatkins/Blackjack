"""Shared-dealer blackjack rounds for hosted lobbies."""

import time
from typing import Callable, Dict, List, Optional

from blackjack import (
    CHIP_DENOMINATIONS_CENTS,
    WAGER_STEP_CENTS,
    can_add_bet_chip_cents,
    hand_total,
    is_valid_wager_cents,
    max_valid_wager_cents,
    new_shoe,
)


STARTING_BALANCE_CENTS = 100_000
MAX_DONATION_CENTS = 500
BET_DENOMINATIONS_CENTS = CHIP_DENOMINATIONS_CENTS
TURN_TIMEOUT_SECONDS = 30
CARD_FLIP_DURATION_MS = 1000
CARD_DEAL_PAUSE_MS = 250
CARD_DEAL_INTERVAL_MS = CARD_FLIP_DURATION_MS + CARD_DEAL_PAUSE_MS


def initial_deal_animation_duration_ms(active_player_count: int) -> int:
    if active_player_count <= 0:
        return 0
    last_card_delay_ms = (2 * active_player_count + 1) * CARD_DEAL_INTERVAL_MS
    return last_card_delay_ms + CARD_FLIP_DURATION_MS


class HostedGameError(ValueError):
    """An invalid hosted blackjack action."""


class HostedRound:
    """One server-authoritative game shared by every lobby player."""

    def __init__(
        self,
        players: List[Dict[str, str]],
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock or time.monotonic
        self.phase = "betting"
        self.revision = 1
        self.round_number = 1
        self.shoe: List[dict] = new_shoe()
        self.dealer: List[dict] = []
        self.players: Dict[str, dict] = {
            player["player_id"]: {
                "player_id": player["player_id"],
                "name": player["name"],
                "is_host": bool(player.get("is_host")),
                "balance_cents": STARTING_BALANCE_CENTS,
                "bet_cents": 0,
                "bet_chips": {},
                "status": "betting",
                "hands": [],
                "hand_bets_cents": [],
                "hand_statuses": [],
                "hand_outcomes": [],
                "active_hand_index": 0,
                "has_split": False,
                "history": [],
            }
            for player in players
        }
        self.turn_order: List[str] = []
        self.turn_index = 0
        self.turn_deadline: Optional[float] = None
        self.message = "Choose a bet or sit out. The host deals when everyone is ready."

    @property
    def current_player_id(self) -> Optional[str]:
        if self.phase != "playing" or not self.turn_order:
            return None
        if self.turn_index >= len(self.turn_order):
            return None
        return self.turn_order[self.turn_index]

    def add_player(self, player: Dict[str, str]) -> None:
        if self.phase not in ("betting", "finished"):
            raise HostedGameError("Players can join after the current hand is complete.")
        if player["player_id"] not in self.players:
            self.players[player["player_id"]] = {
                "player_id": player["player_id"],
                "name": player["name"],
                "balance_cents": STARTING_BALANCE_CENTS,
                "bet_cents": 0,
                "bet_chips": {},
                "status": "betting",
                "hands": [],
                "hand_bets_cents": [],
                "hand_statuses": [],
                "hand_outcomes": [],
                "active_hand_index": 0,
                "has_split": False,
                "history": [],
            }
            self.revision += 1

    def remove_player(self, player_id: str) -> None:
        player = self.players.pop(player_id, None)
        if player is None:
            return
        if self.phase == "playing":
            player["balance_cents"] += sum(player["hand_bets_cents"])
            if player_id in self.turn_order:
                removed_index = self.turn_order.index(player_id)
                self.turn_order.remove(player_id)
                if removed_index < self.turn_index:
                    self.turn_index -= 1
                elif removed_index == self.turn_index:
                    self._skip_finished_players()
                    if self.current_player_id is None:
                        self._finish_round()
                    else:
                        self._start_turn_timer()
        self.revision += 1

    def act(self, player_id: str, action: str, amount_cents: int = 0) -> None:
        self._check_timeout()
        if player_id not in self.players:
            raise HostedGameError("Your player is no longer in this game.")
        if self.phase == "betting":
            self._betting_action(player_id, action, amount_cents)
        elif self.phase == "playing":
            if player_id != self.current_player_id:
                raise HostedGameError("It is not your turn.")
            if action == "hit":
                self._hit(player_id)
            elif action == "stand":
                self._stand(player_id)
            elif action == "split":
                self._split(player_id)
            else:
                raise HostedGameError("That action is not available now.")
        else:
            raise HostedGameError("Wait for the host to start the next round.")
        self.revision += 1

    def deal(self, host_player_id: str) -> None:
        if self.phase != "betting":
            raise HostedGameError("The round is not accepting bets.")
        host = self.players.get(host_player_id)
        if host is None or not host.get("is_host"):
            raise HostedGameError("Only the host can deal the round.")
        if any(player["status"] == "betting" for player in self.players.values()):
            raise HostedGameError("Each player must bet or sit out before the deal.")
        active_players = [
            player for player in self.players.values() if player["status"] == "ready"
        ]
        if not active_players:
            raise HostedGameError("At least one player must place a bet.")

        self.phase = "playing"
        self.dealer = []
        for player in active_players:
            player["balance_cents"] -= player["bet_cents"]
            player["hands"] = [[]]
            player["hand_bets_cents"] = [player["bet_cents"]]
            player["hand_statuses"] = ["playing"]
            player["hand_outcomes"] = []
            player["active_hand_index"] = 0
            player["has_split"] = False
            player["status"] = "playing"

        self._draw_players(active_players)
        self.dealer.append(self._draw())
        for player in active_players:
            if self._is_blackjack(player["hands"][0]):
                player["hand_statuses"][0] = "stood"
                player["status"] = "done"
        self.turn_order = [player["player_id"] for player in active_players]
        self.turn_index = 0
        self._skip_finished_players()
        self.message = "Players take turns. The dealer plays after the last hand."
        if self._dealer_has_blackjack() or self.current_player_id is None:
            self._finish_round()
        else:
            self._start_turn_timer(
                initial_deal_animation_duration_ms(len(active_players)) / 1000
            )
        self.revision += 1

    def next_round(self, host_player_id: str) -> None:
        if self.phase != "finished":
            raise HostedGameError("The current hand is not complete.")
        host = self.players.get(host_player_id)
        if host is None or not host.get("is_host"):
            raise HostedGameError("Only the host can start the next round.")
        self.phase = "betting"
        self.round_number += 1
        self.dealer = []
        self.turn_order = []
        self.turn_index = 0
        self.turn_deadline = None
        for player in self.players.values():
            player.update(
                {
                    "bet_cents": 0,
                    "bet_chips": {},
                    "status": "betting",
                    "hands": [],
                    "hand_bets_cents": [],
                    "hand_statuses": [],
                    "hand_outcomes": [],
                    "active_hand_index": 0,
                    "has_split": False,
                }
            )
        self.message = "Choose a bet or sit out. The host deals when everyone is ready."
        self.revision += 1

    def donate_to_player(self, sender_id: str, recipient_id: str) -> int:
        if self.phase != "betting":
            raise HostedGameError("Donations are only available between hands.")
        if not isinstance(sender_id, str) or not isinstance(recipient_id, str):
            raise HostedGameError("That player is no longer in this game.")
        sender = self.players.get(sender_id)
        recipient = self.players.get(recipient_id)
        if sender is None or recipient is None:
            raise HostedGameError("That player is no longer in this game.")
        if sender_id == recipient_id:
            raise HostedGameError("You cannot donate to yourself.")
        if recipient["balance_cents"] >= WAGER_STEP_CENTS:
            raise HostedGameError("That player can afford the minimum bet.")

        shortfall_cents = WAGER_STEP_CENTS - recipient["balance_cents"]
        whole_dollar_shortfall = ((shortfall_cents + 99) // 100) * 100
        donation_cents = min(MAX_DONATION_CENTS, whole_dollar_shortfall)
        if sender["balance_cents"] < donation_cents:
            raise HostedGameError("Your balance cannot cover this donation.")
        if sender["balance_cents"] - donation_cents < sender["bet_cents"]:
            raise HostedGameError(
                "Your balance must still cover your current bet after donating."
            )

        sender["balance_cents"] -= donation_cents
        recipient["balance_cents"] += donation_cents
        self.message = "{} sent ${} to {}.".format(
            sender["name"],
            donation_cents // 100,
            recipient["name"],
        )
        self.revision += 1
        return donation_cents

    def view_for(self, player_id: str) -> dict:
        self._check_timeout()
        viewer = self.players.get(player_id)
        if viewer is None:
            raise HostedGameError("Your player is no longer in this game.")
        hide_hole_card = self.phase == "playing"
        players = []
        for player in self.players.values():
            players.append(
                {
                    "player_id": player["player_id"],
                    "name": player["name"],
                    "balance_cents": player["balance_cents"],
                    "bet_cents": player["bet_cents"],
                    "bet_chips": dict(player["bet_chips"]),
                    "status": player["status"],
                    "hands": player["hands"],
                    "hand_bets_cents": player["hand_bets_cents"],
                    "hand_statuses": player["hand_statuses"],
                    "hand_outcomes": player["hand_outcomes"],
                    "active_hand_index": player["active_hand_index"],
                    "has_split": player["has_split"],
                }
            )
        return {
            "phase": self.phase,
            "revision": self.revision,
            "round_number": self.round_number,
            "dealer": self.dealer[:1] if hide_hole_card else self.dealer,
            "dealer_hidden": hide_hole_card and len(self.dealer) > 1,
            "dealer_total": hand_total(self.dealer[:1] if hide_hole_card else self.dealer),
            "players": players,
            "current_player_id": self.current_player_id,
            "viewer_player_id": player_id,
            "viewer_is_host": bool(viewer.get("is_host")),
            "viewer_history": list(viewer["history"]),
            "message": self.message,
            "turn_seconds_remaining": self._turn_seconds_remaining(),
        }

    def auto_stand_if_due(self) -> bool:
        if (
            self.phase != "playing"
            or self.turn_deadline is None
            or self._clock() < self.turn_deadline
        ):
            return False
        player_id = self.current_player_id
        if player_id is None:
            return False
        self.message = "Turn timed out. The hand was stood automatically."
        self._stand(player_id)
        if self.phase == "finished":
            self.message = "Turn timed out. The hand was stood automatically. " + self.message
        self.revision += 1
        return True

    def _betting_action(self, player_id: str, action: str, amount_cents: int) -> None:
        player = self.players[player_id]
        if player["status"] == "sitting_out":
            raise HostedGameError("You have sat out this round.")
        if player["status"] == "ready":
            raise HostedGameError("Your bet is locked in for this round.")
        if action == "clear-bet":
            player["bet_cents"] = 0
            player["bet_chips"] = {}
            self.message = "{} cleared their bet.".format(player["name"])
        elif action == "all-in":
            wager_cents = max_valid_wager_cents(player["balance_cents"])
            if wager_cents <= 0:
                raise HostedGameError(
                    "Your balance cannot cover a valid $10 wager."
                )
            player["bet_cents"] = wager_cents
            player["bet_chips"] = {
                str(wager_cents): 1,
            }
            self.message = (
                "{} went all in.".format(player["name"])
                if wager_cents == player["balance_cents"]
                else "{} set the max valid bet.".format(player["name"])
            )
        elif action == "bet":
            if amount_cents not in BET_DENOMINATIONS_CENTS:
                raise HostedGameError("That chip value is not available.")
            if player["bet_cents"] + amount_cents > player["balance_cents"]:
                raise HostedGameError("That bet exceeds your balance.")
            if not can_add_bet_chip_cents(
                player["bet_cents"],
                player["balance_cents"],
                amount_cents,
            ):
                raise HostedGameError(
                    "That chip would leave too little balance to complete a $10 bet."
                )
            player["bet_cents"] += amount_cents
            denomination = str(amount_cents)
            player["bet_chips"][denomination] = (
                player["bet_chips"].get(denomination, 0) + 1
            )
            self.message = "{} is choosing bets.".format(player["name"])
        elif action == "ready":
            if player["bet_cents"] <= 0:
                raise HostedGameError("Choose a bet before confirming ready.")
            if not is_valid_wager_cents(player["bet_cents"]):
                raise HostedGameError("Bets must be in $10 increments.")
            player["status"] = "ready"
        elif action == "sit-out":
            if player.get("is_host"):
                raise HostedGameError("The host cannot sit out a round.")
            player["bet_cents"] = 0
            player["bet_chips"] = {}
            player["status"] = "sitting_out"
        else:
            raise HostedGameError("That betting action is not available.")

    def _draw_players(self, players: List[dict]) -> None:
        for player in players:
            player["hands"][0].append(self._draw())
        self.dealer.append(self._draw())
        for player in players:
            player["hands"][0].append(self._draw())

    def _hit(self, player_id: str) -> None:
        player = self.players[player_id]
        hand_index = player["active_hand_index"]
        hand = player["hands"][hand_index]
        hand.append(self._draw())
        total = hand_total(hand)
        if total > 21:
            player["hand_statuses"][hand_index] = "bust"
            self._advance_hand_or_turn(player_id)
        elif total == 21:
            player["hand_statuses"][hand_index] = "stood"
            self._advance_hand_or_turn(player_id)
        else:
            self._start_turn_timer()
            self.message = "{} drew a card.".format(player["name"])

    def _stand(self, player_id: str) -> None:
        player = self.players[player_id]
        player["hand_statuses"][player["active_hand_index"]] = "stood"
        self._advance_hand_or_turn(player_id)

    def _split(self, player_id: str) -> None:
        player = self.players[player_id]
        hand_index = player["active_hand_index"]
        hands = player["hands"]
        if (
            player["has_split"]
            or len(hands) != 1
            or hand_index != 0
            or len(hands[0]) != 2
            or hands[0][0]["rank"] != hands[0][1]["rank"]
        ):
            raise HostedGameError("Split is available only for an opening pair.")
        wager = player["hand_bets_cents"][0]
        if player["balance_cents"] < wager:
            raise HostedGameError("Your balance cannot cover the second split bet.")

        first_card, second_card = hands[0]
        player["balance_cents"] -= wager
        player["bet_cents"] += wager
        for denomination, count in list(player["bet_chips"].items()):
            player["bet_chips"][denomination] = count * 2
        player["hands"] = [[first_card, self._draw()], [second_card, self._draw()]]
        player["hand_bets_cents"] = [wager, wager]
        player["hand_statuses"] = ["playing", "playing"]
        player["hand_outcomes"] = []
        player["active_hand_index"] = 0
        player["has_split"] = True
        if first_card["rank"] == "A":
            player["hand_statuses"] = ["stood", "stood"]
            self._advance_hand_or_turn(player_id)
            return
        for index, hand in enumerate(player["hands"]):
            if hand_total(hand) == 21:
                player["hand_statuses"][index] = "stood"
        if player["hand_statuses"][0] == "playing":
            self._start_turn_timer()
            self.message = "{} split the pair. Play hand 1.".format(player["name"])
        else:
            self._advance_hand_or_turn(player_id)

    def _advance_hand_or_turn(self, player_id: str) -> None:
        player = self.players[player_id]
        for index in range(player["active_hand_index"] + 1, len(player["hands"])):
            if player["hand_statuses"][index] == "playing":
                player["active_hand_index"] = index
                self._start_turn_timer()
                self.message = "{}: play split hand {}.".format(
                    player["name"], index + 1
                )
                return
        player["status"] = "done"
        self._advance_turn()

    def _advance_turn(self) -> None:
        self.turn_deadline = None
        self.turn_index += 1
        self._skip_finished_players()
        if self.current_player_id is None:
            self._finish_round()
        else:
            self._start_turn_timer()

    def _skip_finished_players(self) -> None:
        while self.turn_index < len(self.turn_order):
            player = self.players.get(self.turn_order[self.turn_index])
            if player and player["status"] == "playing":
                return
            self.turn_index += 1

    def _finish_round(self) -> None:
        if self.phase == "finished":
            return
        self.turn_deadline = None
        if hand_total(self.dealer) < 17 and any(
            player["status"] == "done"
            and any(status != "bust" for status in player["hand_statuses"])
            for player in self.players.values()
        ):
            while hand_total(self.dealer) < 17:
                self.dealer.append(self._draw())
        dealer_total = hand_total(self.dealer)
        for player in self.players.values():
            if player["status"] not in ("done", "playing"):
                continue
            outcomes = []
            for index, hand in enumerate(player["hands"]):
                total = hand_total(hand)
                status = player["hand_statuses"][index]
                if status == "bust" or total > 21:
                    outcome = "loss"
                elif dealer_total > 21 or total > dealer_total:
                    outcome = "win"
                elif total < dealer_total:
                    outcome = "loss"
                else:
                    outcome = "push"
                outcomes.append(outcome)
                wager = player["hand_bets_cents"][index]
                if outcome == "push":
                    player["balance_cents"] += wager
                elif outcome == "win":
                    is_natural = (
                        len(player["hands"]) == 1
                        and len(hand) == 2
                        and total == 21
                    )
                    player["balance_cents"] += (
                        wager + (wager * 3 // 2 if is_natural else wager)
                    )
            player["hand_outcomes"] = outcomes
            player["status"] = "finished"
            player["history"].append(self._history_record(player, outcomes))
        self.phase = "finished"
        self.message = "Round complete. The host can start the next round."
        self.revision += 1

    def _history_record(self, player: dict, outcomes: List[str]) -> dict:
        dealer_description = self._describe_hand(self.dealer)
        player_description = "; ".join(
            "Hand {}: {} ({})".format(
                index + 1,
                self._describe_hand(hand),
                outcomes[index].title(),
            )
            for index, hand in enumerate(player["hands"])
        )
        result = outcomes[0] if all(item == outcomes[0] for item in outcomes) else "mixed"
        return {
            "dealer": dealer_description,
            "player": player_description,
            "result": result.title(),
        }

    def _dealer_has_blackjack(self) -> bool:
        return self._is_blackjack(self.dealer)

    @staticmethod
    def _is_blackjack(hand: List[dict]) -> bool:
        return len(hand) == 2 and hand_total(hand) == 21

    def _draw(self) -> dict:
        if not self.shoe:
            self.shoe = new_shoe()
        return self.shoe.pop()

    def _start_turn_timer(self, grace_seconds: float = 0) -> None:
        self.turn_deadline = self._clock() + TURN_TIMEOUT_SECONDS + grace_seconds

    def _check_timeout(self) -> None:
        self.auto_stand_if_due()

    def _turn_seconds_remaining(self) -> Optional[int]:
        if self.turn_deadline is None:
            return None
        return max(0, int(self.turn_deadline - self._clock() + 0.999))

    @staticmethod
    def _describe_hand(hand: List[dict]) -> str:
        cards = ", ".join("{}{}".format(card["rank"], card["suit"]) for card in hand)
        return "{} ({})".format(cards, hand_total(hand))
