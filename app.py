"""A small, playable blackjack table built with Plotly Dash."""

import logging
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from blackjack import (
    FUNDING_AMOUNTS,
    WAGER_STEP_CENTS,
    active_player_hand,
    can_add_bet_chip_cents,
    clear_bet,
    clear_finished_hand,
    close_learning_summary,
    clear_round_history,
    commit_bet,
    answer_funding_question,
    can_hit_or_stand,
    can_split_hand,
    close_funding_picker,
    hand_total,
    hand_totals_by_card,
    hit,
    is_valid_wager_cents,
    load_balance,
    max_valid_wager_cents,
    new_game_state,
    open_funding_picker,
    place_bet,
    place_all_in,
    player_hands,
    reveal_round_result,
    split_hand,
    stand,
    start_round,
)
from hosted_game import (
    BET_DENOMINATIONS_CENTS,
    CARD_DEAL_INTERVAL_MS,
    CARD_DEAL_PAUSE_MS,
    CARD_FLIP_DURATION_MS,
    MAX_DONATION_CENTS,
    TURN_TIMEOUT_SECONDS,
    initial_deal_animation_duration_ms,
)
from lobbies import MAX_PLAYERS, LobbyError, LobbyManager


def _last_commit_date() -> str:
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(Path(__file__).resolve().parent),
                "log",
                "-1",
                "--format=%cs",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        logging.getLogger(__name__).warning(
            "Unable to determine the latest Git commit date.", exc_info=True
        )
        return "Unavailable"
    commit_date = result.stdout.strip()
    if not commit_date:
        logging.getLogger(__name__).warning(
            "Git returned an empty latest commit date."
        )
        return "Unavailable"
    return commit_date


LAST_UPDATED_DATE = _last_commit_date()
app = Dash(__name__, title="</CodeBlackJack>")
server = app.server

COLORS = {
    "background": "#080d0c",
    "muted": "#94a39b",
    "text": "#f2f5ef",
    "gold": "#d9bd78",
}

DEALER_CARDS_READY_DELAY_MS = (
    CARD_DEAL_INTERVAL_MS * 3 + CARD_FLIP_DURATION_MS + 50
)
BALANCE_FLASH_DURATION_MS = 5600
BALANCE_FLASH_STAGGER_MS = 650
CARD_EXIT_DELAY_MS = BALANCE_FLASH_DURATION_MS - 600
CARD_EXIT_DURATION_MS = 900
initial_game_state = new_game_state()
lobby_manager = LobbyManager()


def _card_face(
    card: dict,
    hidden: bool = False,
    animation_delay: Optional[int] = None,
    reveal_delay: Optional[int] = None,
    sweeping: bool = False,
    sweep_delay: int = 0,
    animation_duration_ms: int = CARD_FLIP_DURATION_MS,
) -> html.Div:
    class_name = "playing-card"
    if animation_delay is not None:
        class_name += " deal-flip"
    elif reveal_delay is not None:
        class_name += " reveal-flip"
    if sweeping:
        class_name += " card-sweep"
    if hidden:
        class_name += " face-down"

    red = card["suit"] in ("♥", "♦")
    color = "#c23f4d" if red else "#17211d"
    return html.Div(
        html.Div(
            [
                html.Div(
                    [
                        html.Div(card["rank"], style={"fontSize": "21px", "fontWeight": "700", "lineHeight": "1"}),
                        html.Div(card["suit"], style={"fontSize": "25px", "lineHeight": "1.1"}),
                    ],
                    className="card-face card-front",
                    style={"color": color},
                ),
                html.Div("♠", className="card-face card-back"),
            ],
            className="card-inner",
            style={
                "animationDelay": "{}ms".format(
                    animation_delay
                    if animation_delay is not None
                    else reveal_delay or 0
                ),
                "animationDuration": "{}ms".format(
                    CARD_EXIT_DURATION_MS if sweeping else animation_duration_ms
                ),
            },
        ),
        className=class_name,
        style={
            "width": "74px",
            "height": "104px",
            "perspective": "800px",
            "flex": "0 0 auto",
            "animationDelay": "{}ms".format(
                sweep_delay
                if sweeping
                else animation_delay
                if animation_delay is not None
                else reveal_delay or 0
            ),
            "animationDuration": "{}ms".format(
                CARD_EXIT_DURATION_MS if sweeping else animation_duration_ms
            ),
        },
    )


def _hand_cards(
    hand: List[dict],
    hide_hole_card: bool = False,
    animation_delays: Optional[Dict[int, int]] = None,
    reveal_delays: Optional[Dict[int, int]] = None,
    sweeping: bool = False,
) -> list:
    return [
        _card_face(
            card,
            hidden=hide_hole_card and index == 1,
            animation_delay=(animation_delays or {}).get(index),
            reveal_delay=(reveal_delays or {}).get(index),
            sweeping=sweeping,
            sweep_delay=index * 35,
        )
        for index, card in enumerate(hand)
    ]


def _score_label(label: str, animation_delays: Dict[int, int]) -> object:
    if not animation_delays:
        return label
    latest_card_delay = max(animation_delays.values())
    return html.Span(
        label,
        className="score-reveal",
        style={
            "animationDelay": "{}ms".format(
                latest_card_delay + CARD_FLIP_DURATION_MS
            )
        },
    )


def _dealer_score_progression(
    dealer: List[dict],
    animation_delays: Optional[Dict[int, int]],
    reveal_delays: Optional[Dict[int, int]],
) -> object:
    if not dealer:
        return "Total —"

    animation_delays = animation_delays or {}
    reveal_delays = reveal_delays or {}
    first_card_delay = max(
        animation_delays.get(0, 0), reveal_delays.get(0, 0)
    )
    steps = [
        (
            "Showing {}".format(hand_totals_by_card(dealer)[0]),
            first_card_delay + CARD_FLIP_DURATION_MS
            if first_card_delay or 0 in animation_delays or 0 in reveal_delays
            else 0,
        )
    ]
    card_totals = hand_totals_by_card(dealer)
    for index in range(1, len(dealer)):
        card_delay = max(
            animation_delays.get(index, 0), reveal_delays.get(index, 0)
        )
        steps.append(
            (
                "Total: {}".format(card_totals[index]),
                card_delay + CARD_FLIP_DURATION_MS,
            )
        )

    score_steps = []
    for index, (label, reveal_time) in enumerate(steps):
        is_final_step = index == len(steps) - 1
        duration = (
            1
            if is_final_step
            else max(1, steps[index + 1][1] - reveal_time)
        )
        score_steps.append(
            html.Span(
                label,
                className=(
                    "dealer-score-final"
                    if is_final_step
                    else "dealer-score-step"
                ),
                style={
                    "animationDelay": "{}ms".format(reveal_time),
                    "animationDuration": "{}ms".format(duration),
                },
            )
        )
    return html.Div(score_steps, className="dealer-score-sequence")


def _table(
    state: dict,
    player_animation_delays: Optional[Dict[int, int]] = None,
    player_hand_animation_delays: Optional[Dict[int, Dict[int, int]]] = None,
    dealer_animation_delays: Optional[Dict[int, int]] = None,
    dealer_reveal_delays: Optional[Dict[int, int]] = None,
) -> tuple:
    hands = player_hands(state)
    active_hand_index = state.get("active_hand_index", 0)
    active_hand = active_player_hand(state)
    dealer = state["dealer"]
    in_round = state["phase"] == "playing"
    can_use_standard_actions = can_hit_or_stand(state)
    dealer_cards = _hand_cards(
        dealer,
        hide_hole_card=in_round,
        animation_delays=dealer_animation_delays,
        reveal_delays=dealer_reveal_delays,
        sweeping=state.get("cards_exiting", False),
    )
    if len(hands) > 1:
        statuses = state.get("hand_statuses", [])
        outcomes = state.get("hand_outcomes", [])
        hand_numbers = ("One", "Two")
        hand_views = []
        for index, hand in enumerate(hands):
            animation_delays = (player_hand_animation_delays or {}).get(index)
            if animation_delays is None and index == active_hand_index:
                animation_delays = player_animation_delays
            if state.get("result_revealed") and index < len(outcomes):
                hand_status = outcomes[index].title()
            elif index < len(statuses) and statuses[index] == "bust":
                hand_status = "Bust"
            elif index < len(statuses) and statuses[index] == "stood":
                hand_status = "Stand"
            elif in_round and index == active_hand_index:
                hand_status = "Active"
            else:
                hand_status = "Up next"
            hand_views.append(
                html.Div(
                    [
                        html.Div(
                            "Hand {}: {} - {}".format(
                                hand_numbers[index]
                                if index < len(hand_numbers)
                                else index + 1,
                                hand_total(hand),
                                hand_status,
                            ),
                            className="split-hand-label",
                        ),
                        html.Div(
                            _hand_cards(
                                hand,
                                animation_delays=animation_delays,
                                sweeping=state.get("cards_exiting", False),
                            ),
                            className="split-hand-cards",
                        ),
                    ],
                    className=(
                        "split-hand-view active"
                        if in_round and index == active_hand_index
                        else "split-hand-view"
                    ),
                    key=str(index),
                )
            )
        player_cards = html.Div(hand_views, className="split-hand-container")
    else:
        player_cards = _hand_cards(
            state["player"],
            animation_delays=player_animation_delays,
            sweeping=state.get("cards_exiting", False),
        )
    if state["phase"] == "ready":
        dealer_cards = []
        player_cards = []

    visible_dealer_hand = dealer[:1] if in_round else dealer
    dealer_score = str(hand_total(visible_dealer_hand)) if visible_dealer_hand else "—"
    if state["phase"] == "finished" and not state.get("result_revealed", False):
        dealer_score = "—"
    player_score = str(hand_total(active_hand)) if active_hand else "—"
    active_player_animation_delays = (
        (player_hand_animation_delays or {}).get(active_hand_index)
        or player_animation_delays
        or {}
    )
    dealer_score_delays = dict(dealer_animation_delays or {})
    for index, delay in (dealer_reveal_delays or {}).items():
        dealer_score_delays[index] = max(
            delay, dealer_score_delays.get(index, delay)
        )
    result_is_visible = state.get("result_revealed", True)
    message_color = (
        COLORS["gold"]
        if result_is_visible and state["result"] in ("win", "push")
        else COLORS["text"]
    )
    message = state["message"]
    if state["phase"] == "finished" and not state.get("result_revealed", True):
        message = "Dealer is finishing the hand..."
        dealer_score_label = _dealer_score_progression(
            dealer, dealer_animation_delays, dealer_reveal_delays
        )
    else:
        dealer_score_label = _score_label(
            f"Showing {dealer_score}" if in_round else f"Total: {dealer_score}",
            dealer_score_delays,
        )
    return (
        dealer_cards,
        player_cards,
        dealer_score_label,
        _score_label(f"Total: {player_score}", active_player_animation_delays),
        html.Span(message, style={"color": message_color}),
        not can_use_standard_actions,
        not can_use_standard_actions,
        {
            "background": "#f28c28" if can_use_standard_actions else "#22342b",
            "color": "#1c211a" if can_use_standard_actions else COLORS["text"],
            "border": "1px solid #ffb05a" if can_use_standard_actions else "1px solid #ffffff28",
        },
        {
            "background": "#f28c28" if can_use_standard_actions else "#22342b",
            "color": "#1c211a" if can_use_standard_actions else COLORS["text"],
            "border": "1px solid #ffb05a" if can_use_standard_actions else "1px solid #ffffff28",
        },
        {
            "display": "inline-block" if can_split_hand(state) else "none",
            "background": "#e9c678",
            "color": "#1c211a",
            "border": "1px solid #f0d99f",
            "fontWeight": "700",
        },
        "Deal again" if state["phase"] == "finished" else "Deal cards",
        _table_chips(state),
    )


def _format_money(amount_cents: int) -> str:
    dollars, cents = divmod(amount_cents, 100)
    if cents:
        return "${:,.0f}.{:02d}".format(dollars, cents)
    return "${:,.0f}".format(dollars)


def _solo_max_wager_cents(state: dict) -> int:
    available_cents = state["balance_cents"]
    if state.get("split_testing_mode"):
        available_cents //= 2
    return max_valid_wager_cents(available_cents)


def _solo_all_in_button_label(state: dict):
    wager_cents = _solo_max_wager_cents(state)
    label = (
        "All In"
        if wager_cents == state["balance_cents"]
        else "Max Bet {}".format(_format_money(wager_cents))
    )
    return html.Span(
        label,
        className="bet-chip",
        style={
            "background": "#59655f",
            "fontSize": "9px" if label.startswith("Max Bet") else "12px",
        },
    )


def _balance_flash(state: dict):
    flashes = state.get("balance_flash", [])
    if not flashes:
        return None
    return [
        html.Span(
            "{} {}".format(
                "+" if flash["kind"] == "win" else "-",
                _format_money(abs(flash["amount_cents"])),
            ),
            key=str(flash["id"]),
            className="balance-flash-value flash-{}".format(flash["kind"]),
            style={
                "animationDelay": "{}ms".format(index * BALANCE_FLASH_STAGGER_MS)
            },
        )
        for index, flash in enumerate(flashes)
    ]


def _transaction_history(state: dict):
    history = state.get("round_history", [])
    if not history:
        return "No completed rounds yet."
    return html.Table(
        [
            html.Thead(
                html.Tr(
                    [
                        html.Th("Dealer"),
                        html.Th("Player"),
                        html.Th("Result"),
                    ]
                )
            ),
            html.Tbody(
                [
                    html.Tr(
                        [
                            html.Td(round_record["dealer"]),
                            html.Td(round_record["player"]),
                            html.Td(
                                round_record["result"],
                                className="result-{}".format(
                                    round_record["result"].lower()
                                ),
                            ),
                        ],
                        key=str(index),
                    )
                    for index, round_record in enumerate(reversed(history))
                ]
            ),
        ],
        className="history-table",
    )


CHIP_COLORS = {
    500: "#d94e54",
    1000: "#4b8fd0",
    2500: "#49a878",
    5000: "#8c63c7",
    10000: "#e6b94c",
    50000: "#df7645",
    100000: "#6d7886",
    500000: "#303a42",
}


def _table_chips(state: dict) -> list:
    chips = state.get("table_chips", {})
    return [
        html.Div(
            [
                html.Div(
                    "${:,.0f}".format(int(value) / 100),
                    className="table-chip",
                    style={
                        "background": CHIP_COLORS.get(int(value), "#59655f")
                    },
                ),
                html.Span(
                    "×{}".format(count),
                    style={"fontSize": "11px", "color": COLORS["text"]},
                ),
            ],
            className="chip-stack",
        )
        for value, count in sorted(chips.items(), key=lambda item: int(item[0]))
        if count
    ]


app.layout = html.Div(
    [
        dcc.Store(
            id="game-state",
            data=initial_game_state,
        ),
        dcc.Store(id="lobby-session", storage_type="session", data={}),
        dcc.Store(id="lobby-view-revision", data=None),
        dcc.Store(id="game-view-revision", data=None),
        dcc.Store(id="hosted-card-snapshot", data=None),
        dcc.Store(id="hosted-turn-ready-at", data=None),
        dcc.Store(id="hosted-score-ready-at", data=None),
        dcc.Store(id="chat-open", data=False),
        dcc.Store(id="chat-unread", data=0),
        dcc.Store(id="chat-last-seen", data=0),
        dcc.Interval(
            id="lobby-refresh",
            interval=5000,
            n_intervals=0,
            disabled=True,
        ),
        dcc.Interval(
            id="game-refresh",
            interval=1000,
            n_intervals=0,
            disabled=True,
        ),
        html.Section(
            [
                html.Div(
                    [
                        html.Div("BLACKJACK / TABLE 01", className="start-kicker"),
                        html.Div(
                            "Latest version update: {}".format(LAST_UPDATED_DATE),
                            style={
                                "color": COLORS["muted"],
                                "fontSize": "10px",
                                "marginTop": "2px",
                            },
                        ),
                        html.H1("</CodeBlackJack>", className="start-title"),
                        html.P(
                            "Choose how you want to take a seat.",
                            className="start-description",
                        ),
                        html.Div(
                            [
                                html.Button(
                                    [
                                        html.Span("SOLO / PRACTICE", className="mode-kicker"),
                                        html.Strong("Solo Play", className="mode-title"),
                                        html.Span(
                                            "Play a hand against the dealer on this device.",
                                            className="mode-description",
                                        ),
                                    ],
                                    id="solo-play-button",
                                    n_clicks=0,
                                    className="mode-tile mode-tile-solo",
                                ),
                                html.Button(
                                    [
                                        html.Span("CREATE A TABLE", className="mode-kicker"),
                                        html.Strong("Host Lobby", className="mode-title"),
                                        html.Span(
                                            "Set up a shared table for up to four players.",
                                            className="mode-description",
                                        ),
                                    ],
                                    id="host-lobby-button",
                                    n_clicks=0,
                                    className="mode-tile",
                                ),
                                html.Button(
                                    [
                                        html.Span("JOIN A TABLE", className="mode-kicker"),
                                        html.Strong("Join by Code", className="mode-title"),
                                        html.Span(
                                            "Enter a room code to join a hosted game.",
                                            className="mode-description",
                                        ),
                                    ],
                                    id="join-lobby-button",
                                    n_clicks=0,
                                    className="mode-tile",
                                ),
                            ],
                            className="mode-grid",
                        ),
                        html.Section(
                            [
                                html.Div("HOST A LOBBY", className="start-kicker"),
                                html.H2("Name your seat", className="lobby-panel-title"),
                                dcc.Input(
                                    id="host-player-name",
                                    type="text",
                                    value="",
                                    maxLength=15,
                                    placeholder="Player name",
                                    className="lobby-input",
                                ),
                                html.Button(
                                    "Create lobby",
                                    id="create-lobby-button",
                                    n_clicks=0,
                                    className="deal-button",
                                ),
                                html.P(
                                    "Temporary lobbies are held in memory and disappear if the app restarts.",
                                    className="lobby-status",
                                ),
                                html.Button(
                                    "Back to modes",
                                    id="host-back-button",
                                    n_clicks=0,
                                    className="secondary-button",
                                ),
                            ],
                            id="host-lobby-panel",
                            className="lobby-panel",
                            style={"display": "none"},
                        ),
                        html.Section(
                            [
                                html.Div("JOIN A LOBBY", className="start-kicker"),
                                html.H2("Enter the room code", className="lobby-panel-title"),
                                dcc.Input(
                                    id="join-player-name",
                                    type="text",
                                    value="",
                                    maxLength=15,
                                    placeholder="Player name",
                                    className="lobby-input",
                                ),
                                dcc.Input(
                                    id="lobby-code-input",
                                    type="text",
                                    value="",
                                    maxLength=6,
                                    placeholder="Room code",
                                    className="lobby-input lobby-code-input",
                                ),
                                html.Button(
                                    "Join lobby",
                                    id="join-lobby-submit",
                                    n_clicks=0,
                                    className="deal-button",
                                ),
                                html.P(
                                    "Temporary lobbies are held in memory and disappear if the app restarts.",
                                    className="lobby-status",
                                ),
                                html.Button(
                                    "Back to modes",
                                    id="join-back-button",
                                    n_clicks=0,
                                    className="secondary-button",
                                ),
                            ],
                            id="join-lobby-panel",
                            className="lobby-panel",
                            style={"display": "none"},
                        ),
                    ],
                    className="start-content",
                )
            ],
            id="start-screen",
            className="start-shell",
        ),
        html.Div(
            id="lobby-action-feedback",
            role="status",
            className="lobby-toast",
            style={"display": "none"},
        ),
        html.Section(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.Div("HOSTED TABLE", className="start-kicker"),
                                html.H1(
                                    "Lobby",
                                    id="lobby-code-display",
                                    className="hosted-inline-code",
                                ),
                            ],
                            className="hosted-inline-heading",
                        ),
                        html.P(
                            id="lobby-role-text",
                            className="start-description",
                        ),
                        html.Div(
                            [
                                html.Div("PLAYERS", className="start-kicker"),
                                html.Div(id="lobby-players", className="lobby-player-list"),
                                html.P(
                                    id="lobby-status-text",
                                    className="lobby-status",
                                ),
                            ],
                            className="lobby-panel",
                        ),
                        html.Button(
                            "Leave lobby",
                            id="leave-lobby-button",
                            n_clicks=0,
                            className="secondary-button",
                        ),
                        html.Div(
                            html.Button(
                                "End lobby",
                                id="end-lobby-button",
                                n_clicks=0,
                                className="deal-button",
                            ),
                            id="host-lobby-controls",
                            style={"display": "none", "marginTop": "10px"},
                        ),
                        html.Div(
                            html.Button(
                                "Start game",
                                id="start-hosted-game-button",
                                n_clicks=0,
                                className="deal-button",
                            ),
                            id="start-hosted-game-controls",
                            style={"marginTop": "10px"},
                        ),
                    ],
                    className="lobby-content",
                )
            ],
            id="lobby-screen",
            className="start-shell",
            style={"display": "none"},
        ),
        html.Section(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.Div(
                                    [
                                        html.Div("HOSTED LOBBY:", className="start-kicker"),
                                        html.H1(
                                            "Lobby",
                                            id="hosted-game-code",
                                            className="hosted-inline-code",
                                        ),
                                    ],
                                    className="hosted-inline-brand",
                                ),
                                html.Div(
                                    [
                                        html.Div(
                                            id="hosted-lobby-controls",
                                            className="hosted-lobby-action-buttons",
                                        ),
                                        html.Div(
                                            [
                                                html.Button(
                                                    [
                                                        html.Span("Global Chat"),
                                                        html.Span(
                                                            "",
                                                            id="chat-badge",
                                                            className="chat-badge",
                                                            style={"display": "none"},
                                                        ),
                                                    ],
                                                    id="chat-toggle",
                                                    n_clicks=0,
                                                    className="chat-toggle",
                                                ),
                                                html.Div(
                                                    [
                                                        html.Div(
                                                            id="chat-messages",
                                                            className="chat-messages",
                                                        ),
                                                        html.Div(
                                                            [
                                                                dcc.Input(
                                                                    id="chat-input",
                                                                    type="text",
                                                                    maxLength=500,
                                                                    placeholder="Message the lobby...",
                                                                    className="chat-input",
                                                                    debounce=True,
                                                                ),
                                                                html.Button(
                                                                    "Send",
                                                                    id="chat-send",
                                                                    n_clicks=0,
                                                                    className="deal-button",
                                                                ),
                                                            ],
                                                            className="chat-compose",
                                                        ),
                                                    ],
                                                    id="chat-panel",
                                                    className="chat-panel",
                                                    style={"display": "none"},
                                                ),
                                            ],
                                            className="chat-shell",
                                        ),
                                    ],
                                    className="hosted-lobby-options",
                                ),
                                html.P(id="hosted-round-message", className="start-description"),
                                html.P(id="hosted-turn-message", className="lobby-status"),
                            ],
                            className="hosted-game-heading",
                        ),
                        html.Section(
                            [
                                html.Div("DEALER", className="hand-name"),
                                html.Div(id="hosted-dealer-score", className="hand-score"),
                                html.Div(id="hosted-dealer-cards", className="hand-area"),
                            ],
                            className="hosted-dealer-panel",
                        ),
                        html.Div(id="hosted-player-seats", className="hosted-player-grid"),
                        html.Div(
                            id="hosted-round-controls",
                            className="hosted-round-controls",
                        ),
                        html.Details(
                            [
                                html.Summary("My transaction history"),
                                html.Div(id="hosted-player-history", className="history-content"),
                            ],
                            className="history-panel",
                        ),
                    ],
                    className="hosted-game-content",
                )
            ],
            id="hosted-game-screen",
            className="hosted-game-shell",
            style={"display": "none"},
        ),
        html.Div(
            [
        html.Div(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.H2(
                                    "Add to balance",
                                    style={"fontSize": "22px", "margin": "0 0 8px"},
                                ),
                                html.Button(
                                    "×",
                                    id="close-funding-picker",
                                    n_clicks=0,
                                    title="Close",
                                    **{"aria-label": "Close add to balance"},
                                    style={
                                        "border": "0",
                                        "background": "transparent",
                                        "color": COLORS["muted"],
                                        "fontSize": "26px",
                                        "lineHeight": "1",
                                        "cursor": "pointer",
                                    },
                                ),
                            ],
                            style={
                                "display": "flex",
                                "alignItems": "flex-start",
                                "justifyContent": "space-between",
                            },
                        ),
                        html.Div(
                            "Choose a reward level to get a matching programming question.",
                            style={"color": COLORS["muted"], "fontSize": "13px", "lineHeight": "1.5", "marginBottom": "18px"},
                        ),
                        html.Div(
                            [
                                html.Button(
                                    [
                                        html.Strong(
                                            amount["label"],
                                            style={"fontSize": "20px"},
                                        ),
                                        html.Span(
                                            amount["level"],
                                            style={"fontSize": "14px", "color": COLORS["muted"]},
                                        ),
                                    ],
                                    id={
                                        "type": "funding-amount",
                                        "value": amount["amount_cents"] // 100,
                                    },
                                    n_clicks=0,
                                    className="funding-amount-button",
                                )
                                for amount in FUNDING_AMOUNTS
                            ],
                            className="funding-amount-options",
                        ),
                    ],
                    id="funding-amount-panel",
                    className="question-modal-card",
                    style={
                        "display": "block" if initial_game_state["funding_picker_open"] else "none",
                        "width": "min(100%, 430px)",
                        "padding": "26px",
                        "borderRadius": "14px",
                        "border": "1px solid #ffffff24",
                        "background": "#111a17",
                        "boxShadow": "0 18px 60px #000000aa",
                    },
                ),
                html.Div(
                    [
                        html.Div(
                            id="question-topic",
                            children="",
                            style={"color": COLORS["gold"], "fontSize": "11px", "fontWeight": "700", "letterSpacing": "1.5px", "marginBottom": "10px"},
                        ),
                        html.H2(
                            "Answer to earn",
                            id="question-reward",
                            style={"fontSize": "22px", "margin": "0 0 10px"},
                        ),
                        html.Div(
                            id="question-prompt",
                            children="",
                            style={"fontSize": "15px", "lineHeight": "1.5", "marginBottom": "12px"},
                        ),
                        dcc.RadioItems(
                            id="question-answer",
                            options=[],
                            value=None,
                            labelStyle={"display": "block", "padding": "8px 0", "cursor": "pointer"},
                            inputStyle={"marginRight": "9px"},
                        ),
                        html.Div(
                            id="question-feedback",
                            style={"minHeight": "22px", "color": "#ff9b9b", "fontSize": "13px"},
                        ),
                        html.Div(
                            id="question-hint",
                            className="question-hint",
                            style={"display": "none"},
                        ),
                        html.Button(
                            "Submit answer",
                            id="submit-question-button",
                            n_clicks=0,
                            className="deal-button",
                            style={"width": "100%", "marginTop": "8px"},
                        ),
                    ],
                    id="question-panel",
                    className="question-modal-card",
                    style={
                        "display": "block" if initial_game_state["question_open"] else "none",
                        "width": "min(100%, 560px)",
                        "padding": "26px",
                        "borderRadius": "14px",
                        "border": "1px solid #ffffff24",
                        "background": "#111a17",
                        "boxShadow": "0 18px 60px #000000aa",
                    },
                )
            ],
            id="question-modal",
            role="dialog",
            **{"aria-modal": "true", "aria-labelledby": "question-topic"},
            style={
                "position": "fixed",
                "inset": "0",
                "zIndex": "10",
                "display": "flex"
                if initial_game_state["funding_picker_open"]
                or initial_game_state["question_open"]
                else "none",
                "alignItems": "center",
                "justifyContent": "center",
                "padding": "20px",
                "background": "#000000b8",
            },
        ),
        html.Div(
            [
                html.Div(
                    [
                        html.Div(
                            id="learning-summary-topic",
                            style={"color": COLORS["gold"], "fontSize": "11px", "fontWeight": "700", "letterSpacing": "1.5px", "marginBottom": "10px"},
                        ),
                        html.H2(
                            "Quick learning summary",
                            id="learning-summary-heading",
                            style={"fontSize": "22px", "margin": "0 0 14px"},
                        ),
                        html.Div(
                            id="learning-summary-question",
                            style={"fontSize": "15px", "lineHeight": "1.5", "marginBottom": "12px"},
                        ),
                        html.Div(
                            [
                                html.Strong("Correct answer: "),
                                html.Span(id="learning-summary-answer"),
                            ],
                            style={"marginBottom": "10px", "lineHeight": "1.5"},
                        ),
                        html.Div(
                            [
                                html.Strong("Context: "),
                                html.Span(id="learning-summary-context"),
                            ],
                            style={"color": COLORS["muted"], "fontSize": "13px", "lineHeight": "1.5", "marginBottom": "14px"},
                        ),
                        html.Div(
                            [
                                html.Strong("Source: "),
                                html.A(
                                    id="learning-summary-source",
                                    children="",
                                    href="",
                                    target="_blank",
                                    rel="noopener noreferrer",
                                ),
                            ],
                            style={"fontSize": "13px", "marginBottom": "14px"},
                        ),
                        html.Div(
                            id="learning-summary-reward",
                            style={"color": "#58d68d", "fontWeight": "700", "marginBottom": "16px"},
                        ),
                        html.Button(
                            "Close and continue",
                            id="close-learning-summary",
                            n_clicks=0,
                            className="deal-button",
                            style={"width": "100%"},
                        ),
                    ],
                    className="question-modal-card",
                    style={"width": "min(100%, 560px)", "padding": "26px", "borderRadius": "14px", "border": "1px solid #ffffff24", "background": "#111a17", "boxShadow": "0 18px 60px #000000aa"},
                )
            ],
            id="learning-summary-modal",
            role="dialog",
            **{"aria-modal": "true", "aria-labelledby": "learning-summary-heading"},
            style={
                "position": "fixed",
                "inset": "0",
                "zIndex": "20",
                "display": "none",
                "alignItems": "center",
                "justifyContent": "center",
                "padding": "20px",
                "background": "#000000b8",
            },
        ),
        dcc.Interval(
            id="card-exit-timer",
            interval=CARD_EXIT_DELAY_MS,
            n_intervals=0,
            disabled=True,
        ),
        dcc.Interval(
            id="card-sweep-timer",
            interval=CARD_EXIT_DURATION_MS + 100,
            n_intervals=0,
            disabled=True,
        ),
        dcc.Interval(
            id="dealer-result-timer",
            interval=1000,
            n_intervals=0,
            disabled=True,
        ),
        dcc.Interval(
            id="dealer-deal-ready-timer",
            interval=DEALER_CARDS_READY_DELAY_MS,
            n_intervals=0,
            disabled=True,
        ),
        html.Main(
            [
                html.Div(
                    [
                        html.H1(
                            "</CodeBlackJack>",
                            style={
                                "fontSize": "28px",
                                "letterSpacing": "-0.5px",
                                "margin": "0 0 7px",
                            },
                        ),
                        html.Div(
                            "Try to beat the dealer by getting as close to 21 as possible without going over.",
                            style={
                                "fontSize": "14px",
                                "fontWeight": "500",
                                "letterSpacing": "0.1px",
                                "color": COLORS["muted"],
                                "marginBottom": "8px",
                            },
                        ),
                        html.Div(
                            [
                                html.Span("Dealer stands on 17", style={"color": COLORS["muted"]}),
                                html.Span("•", style={"color": "#56665c", "padding": "0 10px"}),
                                html.Span("Natural blackjack pays 3:2", style={"color": COLORS["muted"]}),
                            ],
                            style={"fontSize": "12px"},
                        ),
                        html.Button(
                            "Change mode",
                            id="back-to-modes-button",
                            n_clicks=0,
                            className="secondary-button mode-back-button",
                        ),
                    ],
                    className="game-heading",
                ),
                html.Div(
                    [
                html.Section(
                    [
                        html.Div(
                            [],
                            style={"display": "flex", "justifyContent": "flex-end", "alignItems": "center"},
                            className="table-header",
                        ),
                        html.Div(
                            [
                                html.Div(
                                    [
                                        html.Div(
                                            [
                                                html.Div("DEALER", className="hand-name"),
                                                html.Div(id="dealer-score", children="Total —", className="hand-score"),
                                            ],
                                            className="hand-info",
                                        ),
                                        html.Div(id="dealer-hand", className="hand-area"),
                                    ],
                                    className="hand-row",
                                ),
                                html.Div(className="table-divider"),
                                html.Div(
                                    [
                                        html.Div(
                                            [
                                                html.Div("YOU", className="hand-name"),
                                                html.Div(id="player-score", children="Total —", className="hand-score"),
                                            ],
                                            className="hand-info",
                                        ),
                                        html.Div(id="player-hand", className="hand-area"),
                                    ],
                                    className="hand-row",
                                ),
                            ],
                            className="table-hands",
                        ),
                        html.Aside(
                            [
                                html.Div(
                                    id="round-message",
                                    children="Add to your balance to start playing.",
                                    className="round-message",
                                ),
                                html.Div(
                                    id="table-chip-pile",
                                    className="table-chip-pile",
                                ),
                            ],
                            className="table-bet-area",
                        ),
                    ],
                    style={
                        "background": "radial-gradient(ellipse at 50% 45%, #174c3b 0%, #103b30 58%, #0c3027 100%)",
                        "border": "8px solid #211d18",
                        "borderRadius": "48% / 15%",
                        "boxShadow": "0 18px 50px #00000080, inset 0 0 0 1px #ffffff14",
                        "padding": "20px clamp(18px, 5vw, 52px)",
                        "minHeight": "370px",
                    },
                    className="table-felt",
                ),
                html.Div(
                    [
                        html.Button(
                            "Hit",
                            id="hit-button",
                            n_clicks=0,
                            disabled=True,
                            style={"background": "#22342b", "color": COLORS["text"], "border": "1px solid #ffffff28"},
                        ),
                        html.Button(
                            "Stand",
                            id="stand-button",
                            n_clicks=0,
                            disabled=True,
                            style={"background": "#22342b", "color": COLORS["text"], "border": "1px solid #ffffff28"},
                        ),
                        html.Button(
                            "Split",
                            id="split-button",
                            n_clicks=0,
                            style={
                                "display": "none",
                                "background": "#e9c678",
                                "color": "#1c211a",
                                "border": "1px solid #f0d99f",
                                "fontWeight": "700",
                            },
                        ),
                    ],
                    style={"display": "flex", "justifyContent": "center", "gap": "12px", "margin": "24px 0 18px", "flexWrap": "wrap"},
                    className="game-controls",
                ),
                    ],
                    className="table-stage",
                ),
                html.Div(
                    [
                        html.Aside(
                            [
                                html.Div(
                                    "BANK",
                                    style={
                                        "fontSize": "11px",
                                        "letterSpacing": "2px",
                                        "fontWeight": "700",
                                        "color": COLORS["gold"],
                                        "marginBottom": "18px",
                                    },
                                ),
                                html.Div(
                                    [
                                        html.Span("Balance", style={"color": COLORS["muted"], "fontSize": "13px"}),
                                        html.Span(id="balance-value", children="$0", style={"fontSize": "19px", "fontWeight": "700"}),
                                        html.Div(id="balance-flash", className="balance-flash"),
                                    ],
                                    className="bank-row",
                                ),
                                html.Div(
                                    [
                                        html.Span("Current bet", style={"color": COLORS["muted"], "fontSize": "13px"}),
                                        html.Span(id="bet-value", children="$0", style={"fontSize": "19px", "fontWeight": "700"}),
                                    ],
                                    className="bank-row",
                                ),
                                html.Div(
                                    html.Div(
                                        html.Button(
                                            "ADD TO BALANCE",
                                            id="add-funds-button",
                                            n_clicks=0,
                                            className="load-chip add-funds-trigger",
                                        ),
                                        id="balance-loaders",
                                        className="load-chip-grid",
                                        style={
                                            "display": "none"
                                            if initial_game_state.get("hosted")
                                            else "block"
                                        },
                                    ),
                                    id="balance-load-section",
                                    className="balance-load-section",
                                    style={
                                        "display": "none"
                                        if initial_game_state.get("hosted")
                                        else "block"
                                    },
                                ),
                            ],
                            className="bank-panel",
                        ),
                        html.Div(
                            [
                        html.Div(
                            [
                                html.Div("PLACE YOUR BET", style={"fontSize": "11px", "fontWeight": "700", "letterSpacing": "1.5px", "color": COLORS["gold"]})
                            ]
                        ),
                        html.Div(
                            [
                                html.Button(
                                    html.Span(
                                        "${:,.0f}".format(amount),
                                        className="bet-chip",
                                        style={"background": CHIP_COLORS[amount * 100]},
                                    ),
                                    id={"type": "bet-chip", "value": amount},
                                    n_clicks=0,
                                    className="bet-chip-button",
                                )
                                for amount in (5, 10, 25, 50, 100, 500, 1000)
                            ]
                            + [
                                html.Button(
                                    html.Span(
                                        "All In",
                                        className="bet-chip",
                                        style={"background": "#59655f"},
                                    ),
                                    id="all-in-button",
                                    n_clicks=0,
                                    disabled=True,
                                    className="bet-chip-button",
                                )
                            ],
                            className="bet-chip-row",
                        ),
                        html.Div(
                            [
                                html.Button(
                                    "Clear bet",
                                    id="clear-bet-button",
                                    n_clicks=0,
                                    disabled=True,
                                    className="secondary-button",
                                ),
                                html.Button(
                                    "Deal cards",
                                    id="deal-button",
                                    n_clicks=0,
                                    disabled=True,
                                    className="deal-button",
                                ),
                            ],
                            className="bet-actions",
                        ),
                    ],
                    id="betting-panel",
                    className="betting-panel",
                ),
                    ],
                    className="bottom-panels",
                ),
                html.Details(
                    [
                        html.Summary(
                            "Transaction history (0)", id="history-summary"
                        ),
                        html.Div(
                            "No completed rounds yet.",
                            id="transaction-history-list",
                            className="history-content",
                        ),
                        html.Button(
                            "Clear history",
                            id="clear-history-button",
                            n_clicks=0,
                            disabled=True,
                            className="secondary-button",
                        ),
                    ],
                    className="history-panel",
                ),
            ],
            style={
                "maxWidth": "1120px",
                "margin": "0 auto",
                "padding": "1px 18px 24px",
            },
        ),
            ],
            id="game-screen",
            style={"display": "none"},
        ),
    ],
    style={
        "minHeight": "100vh",
        "background": COLORS["background"],
        "color": COLORS["text"],
        "fontFamily": "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
    },
)

app.index_string = """<!DOCTYPE html>
<html>
  <head>
    {%metas%}
    <title>{%title%}</title>
    {%favicon%}
    {%css%}
    <style>
      * { box-sizing: border-box; }
      html, body, #react-entry-point, #_dash-app-content { min-height: 100%; margin: 0; background: #080d0c; }
      body { min-height: 100vh; }
      button { min-width: 112px; padding: 12px 22px; border-radius: 8px; font: inherit; font-size: 14px; cursor: pointer; transition: transform .15s, opacity .15s; }
      #hit-button:not(:disabled), #stand-button:not(:disabled) { background-color: #f28c28 !important; color: #1c211a !important; border: 1px solid #ffb05a !important; }
      button:not(:disabled):hover { transform: translateY(-2px); }
      button:disabled { opacity: .42; cursor: not-allowed; }
      .playing-card { position: relative; perspective: 800px; border-radius: 9px; }
      .card-inner { position: absolute; inset: 0; transform-style: preserve-3d; border-radius: 9px; box-shadow: 0 8px 18px #06100c66; }
      .card-face { position: absolute; inset: 0; border-radius: 9px; backface-visibility: hidden; }
      .card-front { background: #f8f6ef; display: flex; flex-direction: column; justify-content: center; align-items: center; gap: 5px; }
      .card-back { background: repeating-linear-gradient(45deg, #173e35, #173e35 6px, #1d5145 6px, #1d5145 12px); border: 3px solid #f2f5ef; color: #e9c678; display: grid; place-items: center; font-size: 30px; transform: rotateY(180deg); }
      .face-down { --card-rotation: 180deg; }
      .face-down .card-inner { transform: rotateY(180deg); }
      .deal-flip { animation: deal-arrive 1s cubic-bezier(.2, .75, .3, 1) both; }
      .deal-flip .card-inner { animation: deal-flip 1s cubic-bezier(.2, .75, .3, 1) both; }
      .reveal-flip { animation: reveal-shadow 1s ease-out both; }
      .reveal-flip .card-inner { animation: reveal-flip 1s cubic-bezier(.2, .75, .3, 1) both; }
      .card-sweep { animation: sweep-away .9s cubic-bezier(.55, 0, .9, .45) both; }
      .table-stage { width: 100%; max-width: 980px; margin: 0 auto 18px; }
      .table-felt { width: 100%; display: grid; grid-template-columns: minmax(0, 1fr) 190px; grid-template-rows: auto minmax(0, 1fr); align-items: stretch; column-gap: 18px; }
      .table-header { grid-column: 1 / -1; }
      .table-hands { min-width: 0; display: grid; grid-template-rows: 120px 28px 120px; align-items: center; }
      .hand-row { min-width: 0; display: grid; grid-template-columns: minmax(130px, .34fr) minmax(0, 1fr); align-items: center; }
      .hand-info { text-align: center; }
      .hand-name { color: #e2ebe2; font-size: 16px; font-weight: 700; letter-spacing: 2px; }
      .hand-score { color: #a9c2b1; font-size: 14px; margin-top: 6px; }
      .hand-area { height: 112px; display: flex; justify-content: center; align-items: center; gap: 12px; margin: 4px 0; }
      .split-hand-container { width: 100%; display: flex; justify-content: center; align-items: center; gap: 12px; }
      .split-hand-view { min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 5px 8px; border-radius: 8px; }
      .split-hand-view.active { background: #ffffff12; outline: 1px solid #d9bd7888; }
      .split-hand-label { color: #d9bd78; font-size: 13px; font-weight: 700; white-space: nowrap; }
      .split-hand-cards { display: flex; justify-content: center; align-items: center; gap: 4px; }
      .split-hand-cards .playing-card { width: 48px !important; height: 68px !important; }
      .split-hand-cards .card-front > div:first-child { font-size: 15px !important; }
      .split-hand-cards .card-front > div:last-child { font-size: 18px !important; }
      .table-divider { border-top: 1px solid #ffffff24; margin: 0 8px; }
      .table-bet-area { min-width: 0; align-self: center; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px; padding: 12px 4px 12px 18px; border-left: 1px solid #ffffff24; }
      .round-message { min-height: 0; display: grid; place-items: center; text-align: center; font-size: 19px; line-height: 1.35; font-weight: 700; }
      .score-reveal { animation: score-reveal 1ms linear both; }
      .dealer-score-sequence { display: grid; }
      .dealer-score-step, .dealer-score-final { grid-area: 1 / 1; }
      .dealer-score-step { animation-name: dealer-score-step; animation-timing-function: linear; animation-fill-mode: both; }
      .dealer-score-final { animation-name: score-reveal; animation-timing-function: linear; animation-fill-mode: both; }
      .bottom-panels { display: grid; grid-template-columns: minmax(200px, .8fr) minmax(0, 1.7fr); align-items: stretch; gap: 18px; }
      .bank-panel { background: #111a17; border: 1px solid #ffffff14; border-radius: 14px; padding: 22px 18px; }
      .bank-row { display: flex; flex-direction: column; gap: 6px; padding: 13px 0; }
      .bank-row + .bank-row { border-top: 1px solid #ffffff14; }
      .balance-flash { min-height: 18px; }
      .balance-flash-value { display: inline-block; font-size: 13px; font-weight: 700; animation: balance-flash 5.6s ease-out both; }
      .flash-win { color: #58d68d; }
      .flash-loss { color: #ff6b70; }
      .balance-load-section { border-top: 1px solid #ffffff14; margin-top: 4px; }
      .load-chip-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
      .load-chip { min-width: 0; padding: 7px 3px; border: 1px solid #ffffff20; background: #22342b; color: #f2f5ef; font-size: 11px; }
      .add-funds-trigger { width: 100%; margin-top: 14px; }
      .funding-amount-options { display: grid; grid-template-columns: minmax(0, 1fr); gap: 9px; }
      .funding-amount-button { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; min-width: 0; padding: 12px; border: 1px solid #ffffff24; background: #22342b; color: #f2f5ef; text-align: left; }
      .question-hint { margin: 4px 0 12px; padding: 9px 11px; border-left: 2px solid #d9bd78; border-radius: 4px; background: #d9bd7814; color: #e6d7ac; font-size: 12px; line-height: 1.45; }
      .question-modal-card { transform-origin: center; animation: question-expand 450ms cubic-bezier(.16, 1, .3, 1) both; }
      .betting-panel { background: #111a17; border: 1px solid #ffffff14; border-radius: 14px; padding: 18px; margin-top: 0; }
      .bet-chip-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); justify-items: center; gap: 8px; margin: 18px auto; }
      .bet-chip-button { width: 100%; min-width: 0; padding: 0; background: transparent; border: 0; display: grid; place-items: center; }
      .bet-chip { width: 72px; height: 72px; border: 4px dashed #ffffffbb; border-radius: 50%; display: grid; place-items: center; color: #fff; font-size: 12px; font-weight: 700; text-shadow: 0 1px 3px #000; box-shadow: 0 5px 12px #0006; }
      .bet-actions { display: flex; justify-content: center; gap: 10px; }
      .secondary-button { border: 1px solid #ffffff28; background: #22342b; color: #f2f5ef; }
      .deal-button { background: #e9c678; color: #1c211a; border: 1px solid #f0d99f; font-weight: 700; }
      .table-chip-pile { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); justify-items: center; align-items: center; gap: 12px 8px; }
      .chip-stack { display: flex; align-items: center; gap: 5px; }
      .table-chip { width: 72px; height: 72px; border: 4px dashed #ffffffbb; border-radius: 50%; display: grid; place-items: center; color: #fff; font-size: 11px; font-weight: 700; text-shadow: 0 1px 2px #000; box-shadow: 0 4px 8px #0006; }
      .chip-stack > span { font-size: 13px !important; }
      .history-panel { margin-top: 16px; padding: 14px 18px; background: #111a17; border: 1px solid #ffffff14; border-radius: 14px; color: #f2f5ef; }
      .history-panel summary { cursor: pointer; color: #d9bd78; font-size: 13px; font-weight: 700; letter-spacing: .5px; }
      .history-content { overflow-x: auto; margin: 12px 0; }
      .history-table { width: 100%; border-collapse: collapse; font-size: 12px; }
      .history-table th, .history-table td { padding: 9px 10px; text-align: left; border-bottom: 1px solid #ffffff14; }
      .history-table th { color: #94a39b; font-weight: 600; }
      .result-win { color: #58d68d; font-weight: 700; }
      .result-loss { color: #ff6b70; font-weight: 700; }
      .result-push { color: #d9bd78; font-weight: 700; }
            .start-shell { min-height: 100vh; display: grid; align-items: center; padding: 48px 24px; background: radial-gradient(ellipse at 50% 12%, #173c31 0%, #0b1712 48%, #080d0c 78%); }
            .start-content { width: min(100%, 900px); margin: 0 auto; }
            .start-kicker { color: #d9bd78; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; }
            .start-title { margin: 12px 0 8px; color: #f2f5ef; font-family: Georgia, 'Times New Roman', serif; font-size: 48px; font-weight: 600; }
            .start-description { margin: 0 0 26px; color: #b6c2b9; font-size: 16px; }
            .mode-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
            .mode-tile { min-width: 0; min-height: 174px; display: flex; flex-direction: column; align-items: flex-start; justify-content: flex-start; gap: 12px; padding: 20px; border: 1px solid #ffffff24; border-top: 3px solid #d9bd78; border-radius: 8px; background: #111a17; color: #f2f5ef; text-align: left; animation: start-reveal .55s cubic-bezier(.16, 1, .3, 1) both; }
            .mode-tile:nth-child(2) { border-top-color: #49a878; animation-delay: 80ms; }
            .mode-tile:nth-child(3) { border-top-color: #d9775e; animation-delay: 160ms; }
            .mode-kicker { color: #94a39b; font-size: 10px; font-weight: 700; letter-spacing: 1.3px; }
            .mode-title { font-size: 20px; }
            .mode-description { color: #b6c2b9; font-size: 13px; font-weight: 400; line-height: 1.5; }
            .lobby-panel { max-width: 560px; margin-top: 18px; padding: 22px; border: 1px solid #ffffff24; border-radius: 8px; background: #111a17; }
            .lobby-panel-title { margin: 8px 0 16px; font-size: 20px; }
            .lobby-input { width: 100%; min-height: 44px; margin-bottom: 10px; padding: 10px 12px; border: 1px solid #ffffff30; border-radius: 6px; background: #080d0c; color: #f2f5ef; font: inherit; }
            .lobby-input:focus { outline: 2px solid #d9bd78; outline-offset: 1px; }
            .lobby-code-input { text-transform: uppercase; }
            .lobby-status { margin: 12px 0; color: #b6c2b9; font-size: 13px; line-height: 1.5; }
            .lobby-content { width: min(100%, 620px); margin: 0 auto; }
            .hosted-inline-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
            .hosted-inline-brand { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
            .hosted-inline-code { margin: 0; color: #f2f5ef; font-family: Georgia, 'Times New Roman', serif; font-size: 28px; font-weight: 600; letter-spacing: 2px; }
            .hosted-inline-brand .start-kicker { flex: 0 0 auto; }
            .hosted-lobby-options { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
            .hosted-lobby-action-buttons { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
            .hosted-lobby-action-buttons button { min-width: 0; padding: 9px 14px; }
            .hosted-game-shell { min-height: 100vh; padding: 32px 18px; background: radial-gradient(ellipse at 50% 12%, #173c31 0%, #0b1712 48%, #080d0c 78%); color: #f2f5ef; }
            .hosted-game-content { width: min(100%, 1080px); margin: 0 auto; }
            .hosted-game-heading { text-align: center; margin-bottom: 20px; }
            .hosted-game-heading .start-title { margin-bottom: 4px; }
            .hosted-dealer-panel { display: grid; justify-items: center; gap: 6px; min-height: 190px; padding: 18px; border: 1px solid #ffffff20; border-radius: 8px; background: #111a17; }
            .hosted-dealer-panel .hand-area { width: 100%; margin: 4px 0; }
            .hosted-player-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: 12px; margin: 14px 0; }
            .hosted-seat { min-width: 0; padding: 14px; border: 1px solid #ffffff20; border-radius: 8px; background: #111a17; }
            .hosted-seat.active { border-color: #d9bd78; box-shadow: inset 0 0 0 1px #d9bd7840; }
            .hosted-seat-top { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
            .hosted-seat-name { font-weight: 700; }
            .hosted-seat-state { color: #94a39b; font-size: 11px; text-transform: uppercase; }
            .hosted-seat-bank { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; color: #b6c2b9; font-size: 12px; }
            .hosted-seat-wager { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
            .hosted-bet-stack { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
            .hosted-chip-stack { display: inline-flex; align-items: center; gap: 3px; }
            .hosted-chip { position: relative; isolation: isolate; width: 64px; height: 64px; margin: 2px; display: inline-grid; place-items: center; flex: 0 0 auto; border: 8px dashed #ffffff; border-radius: 50%; background: var(--chip-color, #59655f); box-shadow: 0 0 0 2px var(--chip-color, #59655f), 0 3px 6px #0006; color: #ffffff; font-family: Helvetica, Arial, sans-serif; font-size: 13px; font-weight: 700; line-height: 1; text-align: center; white-space: nowrap; text-shadow: 0 1px 2px #000; }
            .hosted-chip::after { position: absolute; z-index: -1; inset: 0; margin: 3px; border: 2px dashed #ffffff; border-radius: 50%; background: rgba(0, 0, 0, 0.4); content: ''; }
            .hosted-chip.small { width: 54px; height: 54px; margin: 2px; border-width: 6px; font-size: 10.5px; letter-spacing: -0.02em; }
            .hosted-chip.small::after { margin: 2px; border-width: 1.5px; }
            .hosted-chip-count { color: #f2f5ef; font-size: 10px; }
            .hosted-bet-option { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
            .hosted-seat-controls .hosted-bet-option { padding: 6px 8px; }
            .hosted-bet-label { text-align: left; }
            .hosted-outcome-list { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin: 8px 0; }
            .hosted-outcome-flash { display: inline-block; font-size: 15px; font-weight: 800; animation: balance-flash 5.6s ease-out both; }
            .hosted-outcome-win { color: #58d68d; }
            .hosted-outcome-loss { color: #ff6b70; }
            .hosted-outcome-push { color: #d9bd78; }
            .hosted-seat .hand-area { height: auto; min-height: 104px; flex-wrap: wrap; gap: 5px; }
            .hosted-seat-controls { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: center; gap: 6px; margin-top: 12px; padding-top: 10px; border-top: 1px solid #ffffff14; }
            .donation-prompt { width: 100%; margin-top: 8px; border-color: #d9bd7866; color: #e6d7ac; }
            .hosted-bet-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
            .hosted-seat-actions { display: flex; flex-wrap: wrap; align-items: flex-start; align-content: flex-start; justify-content: center; gap: 6px; }
            .hosted-seat-controls button { min-width: 0; flex: 0 0 auto; align-self: flex-start; padding: 8px 10px; font-size: 12px; }
            .hosted-round-controls { min-height: 70px; display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px; margin: 16px 0; padding: 12px; border-top: 1px solid #ffffff20; border-bottom: 1px solid #ffffff20; }
            .hosted-round-controls:empty { display: none; }
            .hosted-round-controls button { min-width: 0; }
            .chat-shell { position: relative; display: flex; align-items: center; }
            .chat-toggle { display: flex; align-items: center; gap: 8px; min-width: 112px; background: #22342b; color: #f2f5ef; border: 1px solid #ffffff28; }
            .chat-badge { min-width: 18px; height: 18px; display: inline-grid; place-items: center; border-radius: 9px; background: #d94e54; color: #fff; font-size: 11px; font-weight: 700; }
            .chat-panel { position: absolute; top: calc(100% + 8px); right: 0; z-index: 30; width: min(380px, 90vw); padding: 12px; border: 1px solid #ffffff20; border-radius: 10px; background: #111a17; box-shadow: 0 12px 30px #0008; }
            .chat-messages { max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
            .chat-message { padding: 8px 10px; border-radius: 8px; background: #080d0c; font-size: 13px; overflow-wrap: anywhere; }
            .chat-message-name { color: #d9bd78; font-weight: 700; margin-right: 6px; }
            .chat-compose { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; margin-top: 10px; }
            .chat-input { min-width: 0; width: 100%; padding: 10px; border: 1px solid #ffffff28; border-radius: 8px; background: #080d0c; color: #f2f5ef; }
            .hosted-exit-controls { display: flex; justify-content: center; gap: 8px; }
            .hosted-seat-history { margin-top: 8px; color: #94a39b; font-size: 12px; }
            .lobby-player-list { display: grid; gap: 8px; margin-top: 12px; }
            .lobby-player { min-width: 0; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 11px 12px; border: 1px solid #ffffff20; border-radius: 6px; background: #080d0c; }
            .lobby-player-name { min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
            .lobby-player-role { margin-left: 8px; color: #94a39b; font-size: 11px; font-weight: 700; }
            .lobby-player .secondary-button { min-width: 0; padding: 7px 10px; font-size: 12px; }
            .lobby-toast { position: fixed; z-index: 30; right: 18px; bottom: 20px; max-width: min(420px, calc(100vw - 36px)); padding: 12px 16px; border: 1px solid #d9bd7880; border-radius: 6px; background: #111a17; color: #f2f5ef; box-shadow: 0 8px 24px #0008; font-size: 13px; }
            .mode-back-button { margin-top: 2px; }
      .game-heading { text-align: center; margin: 20px 0 16px; }
            @keyframes start-reveal { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
            @media (max-width: 700px) {
                .start-shell { align-items: start; padding: 38px 18px; }
                .start-title { font-size: 38px; }
                .mode-grid { grid-template-columns: minmax(0, 1fr); }
                .mode-tile { min-height: 128px; }
                .lobby-player { align-items: flex-start; }
                .hosted-game-shell { padding: 24px 12px; }
                .hosted-inline-heading { flex-wrap: wrap; justify-content: center; }
                .hosted-lobby-options { flex-wrap: wrap; justify-content: center; }
                .hosted-dealer-panel { min-height: 160px; }
            }
      @media (min-width: 761px) and (max-height: 960px) {
        .game-heading { margin: 14px 0 10px; }
        .table-felt { min-height: 0 !important; padding: 12px 32px !important; }
        .hand-area { height: 112px !important; margin: 4px 0 !important; }
        .round-message { font-size: 17px; }
        .table-chip { width: 46px; height: 46px; font-size: 9px; }
        .table-bet-area { gap: 10px; padding-left: 12px; }
        .game-controls { margin: 10px 0 8px !important; }
        .betting-panel { margin-top: 0; padding: 10px 16px; }
        .bet-chip-row { margin: 8px 0; }
        .bet-chip { width: 52px; height: 52px; }
        .game-controls button, .bet-actions button { padding: 9px 16px; }
      }
      @media (max-height: 820px) {
        main { padding-bottom: 8px !important; }
        .game-heading { margin: 4px 0 6px; }
        .game-heading h1 { font-size: 24px !important; margin-bottom: 4px !important; }
        .table-stage { margin-bottom: 8px; }
        .table-felt { min-height: 0 !important; padding: 8px 18px !important; }
        .table-hands { grid-template-rows: 88px 18px 88px; }
        .hand-area { height: 80px !important; gap: 6px; margin: 0 !important; }
        .split-hand-container { gap: 4px; }
        .split-hand-view { padding: 2px; }
        .split-hand-label { font-size: 11px; }
        .split-hand-cards .playing-card { width: 38px !important; height: 54px !important; }
        .split-hand-cards .card-front > div:first-child { font-size: 12px !important; }
        .split-hand-cards .card-front > div:last-child { font-size: 14px !important; }
        .playing-card { width: 60px !important; height: 84px !important; }
        .card-front > div:first-child { font-size: 17px !important; }
        .card-front > div:last-child { font-size: 20px !important; }
        .table-bet-area { gap: 6px; padding: 6px 0 0; }
        .round-message { font-size: 15px; line-height: 1.2; }
        .table-chip-pile { gap: 6px; }
        .table-chip { width: 40px; height: 40px; font-size: 8px; }
        .game-controls { margin: 6px 0 !important; }
        .game-controls button { padding: 7px 12px; }
        .bottom-panels { gap: 8px; }
        .bank-panel { padding: 10px 12px; }
        .bank-panel > div:first-child { margin-bottom: 2px !important; }
        .bank-row { gap: 3px; padding: 5px 0; }
        .balance-load-section { margin-top: 1px; }
        .add-funds-trigger { margin-top: 5px; padding: 8px 10px; }
        .betting-panel { padding: 10px 12px; }
        .bet-chip-row { gap: 6px; margin: 6px 0; }
        .bet-chip { width: 46px; height: 46px; font-size: 10px; }
        .bet-actions button { padding: 7px 12px; }
        .history-panel { margin-top: 8px; padding: 8px 12px; }
        .history-content { margin: 6px 0; }
      }
      @keyframes deal-arrive {
        0% { opacity: 0; transform: translateY(-18px) scale(.96); }
        55% { opacity: 1; }
        100% { opacity: 1; transform: translateY(0) scale(1); }
      }
      @keyframes reveal-flip {
        0% { transform: rotateY(180deg); }
        100% { transform: rotateY(0deg); }
      }
      @keyframes deal-flip {
        0% { transform: rotateY(90deg); }
        100% { transform: rotateY(var(--card-rotation, 0deg)); }
      }
      @keyframes reveal-shadow {
        0% { box-shadow: 0 14px 26px #06100caa; }
        100% { box-shadow: 0 8px 18px #06100c66; }
      }
      @keyframes score-reveal {
        from { opacity: 0; visibility: hidden; }
        to { opacity: 1; visibility: visible; }
      }
      @keyframes dealer-score-step {
        0% { opacity: 0; }
        .1% { opacity: 1; }
        99.9% { opacity: 1; }
        100% { opacity: 0; }
      }
      @keyframes balance-flash {
        0% { opacity: 0; transform: translateY(5px); }
        15% { opacity: 1; transform: translateY(0); }
        70% { opacity: 1; }
        100% { opacity: 0; }
      }
      @keyframes question-expand {
        0% { opacity: 0; transform: scale(.01); }
        100% { opacity: 1; transform: scale(1); }
      }
      @keyframes sweep-away {
        0% { opacity: 1; transform: translate(0, 0) scale(1) rotate(0); }
        100% { opacity: 0; transform: translate(42vw, -22vh) scale(.08) rotate(24deg); }
      }
      @media (max-width: 540px) {
        main section { border-radius: 36px / 10% !important; }
      }
      @media (max-width: 760px) {
        .table-felt { grid-template-columns: minmax(0, 1fr); }
        .table-header, .table-hands, .table-bet-area { grid-column: 1; }
        .hand-row { grid-template-columns: minmax(100px, .28fr) minmax(0, 1fr); }
        .hand-name { font-size: 14px; }
        .hand-score { font-size: 13px; }
        .table-bet-area { flex-direction: row; flex-wrap: wrap; border-left: 0; border-top: 1px solid #ffffff24; padding: 12px 0 0; }
        .round-message { flex: 1 1 100%; }
        .table-chip-pile { display: flex; justify-content: center; }
        .bank-panel { display: grid; grid-template-columns: 1fr 1fr; align-items: center; padding: 14px 18px; }
        .bank-panel > div:first-child { grid-column: 1 / -1; margin-bottom: 4px !important; }
        .bank-row { padding: 8px 0; }
        .bank-row + .bank-row { border-top: 0; border-left: 1px solid #ffffff14; padding-left: 18px; }
        .balance-load-section { grid-column: 1 / -1; }
      }
      @media (max-width: 560px) {
        .bottom-panels { grid-template-columns: minmax(0, 1fr); gap: 14px; }
      }
      @media (prefers-reduced-motion: reduce) {
                .deal-flip, .deal-flip .card-inner, .reveal-flip, .reveal-flip .card-inner, .balance-flash-value, .hosted-outcome-flash, .card-sweep, .score-reveal, .dealer-score-final, .question-modal-card, .mode-tile { animation-duration: 1ms !important; animation-delay: 0ms !important; }
                .dealer-score-step { display: none !important; }
      }
    </style>
  </head>
  <body>
    {%app_entry%}
    <footer>
      {%config%}
      {%scripts%}
      {%renderer%}
    </footer>
  </body>
</html>"""


@app.callback(
    Output("start-screen", "style"),
    Output("game-screen", "style"),
    Output("host-lobby-panel", "style"),
    Output("join-lobby-panel", "style"),
    Output("lobby-screen", "style"),
    Output("hosted-game-screen", "style"),
    Output("lobby-refresh", "disabled"),
    Output("game-refresh", "disabled"),
    Input("solo-play-button", "n_clicks"),
    Input("host-lobby-button", "n_clicks"),
    Input("join-lobby-button", "n_clicks"),
    Input("host-back-button", "n_clicks"),
    Input("join-back-button", "n_clicks"),
    Input("back-to-modes-button", "n_clicks"),
    Input("lobby-session", "data"),
    Input("lobby-refresh", "n_intervals"),
    State("lobby-screen", "style"),
    State("hosted-game-screen", "style"),
)
def navigate_application(
    solo_clicks: int,
    host_clicks: int,
    join_clicks: int,
    host_back_clicks: int,
    join_back_clicks: int,
    game_back_clicks: int,
    lobby_session: Optional[dict],
    lobby_intervals: int,
    current_lobby_style: Optional[dict],
    current_hosted_game_style: Optional[dict],
) -> tuple:
    action = ctx.triggered_id
    if action in (None, "lobby-session"):
        if lobby_session and lobby_session.get("code"):
            game_started = False
            try:
                game_started = bool(
                    lobby_manager.get_lobby(
                        lobby_session["code"], lobby_session["player_token"]
                    ).get("game_started")
                )
            except (LobbyError, KeyError, TypeError):
                pass
            return (
                {"display": "none"},
                {"display": "none"},
                {"display": "none"},
                {"display": "none"},
                {"display": "none" if game_started else "block"},
                {"display": "block" if game_started else "none"},
                False,
                not game_started,
            )
        return (
            {"display": "grid"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            True,
            True,
        )
    if action == "lobby-refresh" and lobby_session and lobby_session.get("code"):
        game_started = False
        try:
            game_started = bool(
                lobby_manager.get_lobby(
                    lobby_session["code"], lobby_session["player_token"]
                ).get("game_started")
            )
        except (LobbyError, KeyError, TypeError):
            pass
        if game_started and (current_hosted_game_style or {}).get("display") == "block":
            return (no_update,) * 8
        if not game_started and (current_lobby_style or {}).get("display") == "block":
            return (no_update,) * 8
        return (
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none" if game_started else "block"},
            {"display": "block" if game_started else "none"},
            False,
            not game_started,
        )
    if action == "solo-play-button":
        return (
            {"display": "none"},
            {"display": "block"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            True,
            True,
        )
    if action == "host-lobby-button":
        return (
            {"display": "grid"},
            {"display": "none"},
            {"display": "block"},
            {"display": "none"},
            {"display": "none"},
            {"display": "none"},
            True,
            True,
        )
    if action == "join-lobby-button":
        return (
            {"display": "grid"},
            {"display": "none"},
            {"display": "none"},
            {"display": "block"},
            {"display": "none"},
            {"display": "none"},
            True,
            True,
        )
    return (
        {"display": "grid"},
        {"display": "none"},
        {"display": "none"},
        {"display": "none"},
        {"display": "none"},
        {"display": "none"},
        True,
        True,
    )


def _is_remove_player_click(action: object, click_count: object) -> bool:
    return (
        isinstance(action, dict)
        and action.get("type") == "remove-player"
        and isinstance(click_count, int)
        and click_count > 0
    )


@app.callback(
    Output("lobby-session", "data"),
    Output("lobby-action-feedback", "children"),
    Output("lobby-action-feedback", "style"),
    Input("create-lobby-button", "n_clicks"),
    Input("join-lobby-submit", "n_clicks"),
    Input("leave-lobby-button", "n_clicks"),
    Input("end-lobby-button", "n_clicks"),
    Input("start-hosted-game-button", "n_clicks"),
    Input({"type": "remove-player", "player_id": ALL}, "n_clicks"),
    Input({"type": "hosted-action", "action": ALL}, "n_clicks"),
    State("host-player-name", "value"),
    State("join-player-name", "value"),
    State("lobby-code-input", "value"),
    State("lobby-session", "data"),
    State("game-view-revision", "data"),
    prevent_initial_call=True,
)
def manage_lobby_actions(
    create_clicks: int,
    join_clicks: int,
    leave_clicks: int,
    end_clicks: int,
    start_game_clicks: int,
    remove_clicks: list,
    hosted_action_clicks: list,
    host_name: Optional[str],
    join_name: Optional[str],
    room_code: Optional[str],
    session: Optional[dict],
    game_revision: Optional[int],
) -> tuple:
    session = session if isinstance(session, dict) else {}
    action = ctx.triggered_id
    try:
        if action == "create-lobby-button":
            session = lobby_manager.create_lobby(host_name or "")
        elif action == "join-lobby-submit":
            session = lobby_manager.join_lobby(room_code or "", join_name or "")
        elif action == "leave-lobby-button":
            try:
                lobby_manager.leave_lobby(session["code"], session["player_token"])
            except LobbyError:
                pass
            return {}, "", {"display": "none"}
        elif action == "end-lobby-button":
            lobby_manager.end_lobby(session["code"], session["player_token"])
            return {}, "", {"display": "none"}
        elif action == "start-hosted-game-button":
            lobby_manager.start_game(session["code"], session["player_token"])
            session = dict(session)
            session["game_started"] = True
            return session, "", {"display": "none"}
        elif isinstance(action, dict) and action.get("type") == "hosted-action":
            click_count = ctx.triggered[0].get("value") if ctx.triggered else 0
            if not isinstance(click_count, int) or click_count <= 0:
                return no_update, no_update, no_update
            action_name = action.get("action", "")
            if action_name == "leave":
                lobby_manager.leave_lobby(session["code"], session["player_token"])
                return {}, "", {"display": "none"}
            if action_name == "end":
                lobby_manager.end_lobby(session["code"], session["player_token"])
                return {}, "", {"display": "none"}
            if action_name.startswith("remove:"):
                lobby_manager.remove_player(
                    session["code"],
                    session["player_token"],
                    action_name.split(":", 1)[1],
                )
                return session, "Player removed.", {"display": "block"}
            if not isinstance(game_revision, int):
                raise LobbyError("Wait for the current table state before acting.")
            if action_name.startswith("donate:"):
                lobby_manager.donate_to_broke_player(
                    session["code"],
                    session["player_token"],
                    action_name.split(":", 1)[1],
                    game_revision,
                )
            elif action_name == "deal":
                lobby_manager.deal_round(
                    session["code"], session["player_token"], game_revision
                )
            elif action_name == "next":
                lobby_manager.next_round(
                    session["code"], session["player_token"], game_revision
                )
            elif action_name.startswith("bet:"):
                amount = int(action_name.split(":", 1)[1])
                lobby_manager.game_action(
                    session["code"],
                    session["player_token"],
                    "bet",
                    amount,
                    game_revision,
                )
            else:
                lobby_manager.game_action(
                    session["code"],
                    session["player_token"],
                    action_name,
                    expected_revision=game_revision,
                )
            return session, "", {"display": "none"}
        elif isinstance(action, dict) and action.get("type") == "remove-player":
            click_count = ctx.triggered[0].get("value") if ctx.triggered else 0
            if not isinstance(click_count, int) or click_count <= 0:
                return no_update, no_update, no_update
            lobby_manager.remove_player(
                session["code"],
                session["player_token"],
                action["player_id"],
            )
            return session, "Player removed.", {"display": "block"}
        return session, "", {"display": "none"}
    except (LobbyError, KeyError, ValueError) as error:
        return session, str(error), {"display": "block"}


@app.callback(
    Output("lobby-code-display", "children"),
    Output("lobby-role-text", "children"),
    Output("lobby-status-text", "children"),
    Output("lobby-players", "children"),
    Output("host-lobby-controls", "style"),
    Output("start-hosted-game-controls", "style"),
    Output("lobby-view-revision", "data"),
    Input("lobby-refresh", "n_intervals"),
    Input("lobby-session", "data"),
    State("lobby-view-revision", "data"),
)
def refresh_lobby_view(
    intervals: int,
    session: Optional[dict],
    previous_revision: Optional[dict],
) -> tuple:
    if not isinstance(session, dict) or not session.get("code"):
        return (
            "LOBBY",
            "",
            "No active lobby.",
            [],
            {"display": "none"},
            {"display": "none"},
            None,
        )
    try:
        lobby = lobby_manager.get_lobby(
            session["code"], session["player_token"]
        )
    except (LobbyError, KeyError) as error:
        unavailable_revision = {
            "code": session.get("code"),
            "unavailable": str(error),
        }
        if unavailable_revision == previous_revision:
            return (no_update,) * 7
        return (
            session.get("code", "LOBBY"),
            "",
            "This lobby is unavailable: {}".format(error),
            [],
            {"display": "none"},
            {"display": "none"},
            unavailable_revision,
        )

    current_revision = {"code": lobby["code"], "revision": lobby["revision"]}
    if current_revision == previous_revision:
        return (no_update,) * 7

    players = []
    for player in lobby["players"]:
        role = "HOST" if player["is_host"] else "PLAYER"
        row_children = [
            html.Span(
                [
                    html.Span(player["name"], className="lobby-player-name"),
                    html.Span(role, className="lobby-player-role"),
                ]
            )
        ]
        if lobby["is_host"] and not player["is_host"]:
            row_children.append(
                html.Button(
                    "Remove",
                    id={"type": "remove-player", "player_id": player["player_id"]},
                    n_clicks=0,
                    className="secondary-button",
                )
            )
        players.append(html.Div(row_children, className="lobby-player"))

    player_count = len(lobby["players"])
    role_text = (
        "You are hosting. Ending the lobby removes all players."
        if lobby["is_host"]
        else "You joined this lobby"
    )
    status_text = "Share this six-character code. Players: {}/{}.".format(
        player_count, MAX_PLAYERS
    )
    host_controls_style = {"display": "block"} if lobby["is_host"] else {"display": "none"}
    start_controls_style = (
        {"display": "block"}
        if lobby["is_host"] and not lobby["game_started"]
        else {"display": "none"}
    )
    return (
        lobby["code"],
        role_text,
        status_text,
        players,
        host_controls_style,
        start_controls_style,
        current_revision,
    )


def _hosted_action_button(
    label: object,
    action: str,
    class_name: str = "secondary-button",
    disabled: bool = False,
) -> html.Button:
    return html.Button(
        label,
        id={"type": "hosted-action", "action": action},
        n_clicks=0,
        disabled=disabled,
        className=class_name,
    )


def _hosted_chip(value_cents: int, small: bool = False) -> html.Span:
    return html.Span(
        _format_money(value_cents),
        className="hosted-chip small" if small else "hosted-chip",
        style={"--chip-color": CHIP_COLORS.get(value_cents, "#59655f")},
    )


def _hosted_bet_chips(chip_counts: dict) -> list:
    return [
        html.Div(
            [
                _hosted_chip(int(value), small=True),
                html.Span("×{}".format(count), className="hosted-chip-count")
                if count > 1
                else None,
            ],
            className="hosted-chip-stack",
            key=value,
        )
        for value, count in sorted(chip_counts.items(), key=lambda item: int(item[0]))
        if count
    ]


def _hosted_seat_controls(view: dict, player: dict) -> list:
    if player["player_id"] != view["viewer_player_id"]:
        return []

    bet_buttons = []
    action_buttons = []

    if view["phase"] == "betting":
        if player["status"] == "betting":
            for amount in BET_DENOMINATIONS_CENTS:
                bet_buttons.append(
                    _hosted_action_button(
                        [
                            html.Span(
                                "Bet",
                                className="hosted-bet-label",
                            ),
                            _hosted_chip(amount, small=True),
                        ],
                        "bet:{}".format(amount),
                        "load-chip hosted-bet-option",
                        not can_add_bet_chip_cents(
                            player["bet_cents"],
                            player["balance_cents"],
                            amount,
                        ),
                    )
                )
            bet_buttons.append(
                _hosted_action_button(
                    [
                        html.Span(
                            "All In"
                            if max_valid_wager_cents(player["balance_cents"])
                            == player["balance_cents"]
                            else "Max Bet",
                            className="hosted-bet-label",
                        ),
                        _hosted_chip(
                            max_valid_wager_cents(player["balance_cents"]),
                            small=True,
                        ),
                    ],
                    "all-in",
                    "load-chip hosted-bet-option",
                    max_valid_wager_cents(player["balance_cents"]) <= 0,
                )
            )
            action_buttons.append(
                _hosted_action_button(
                    "Bet",
                    "ready",
                    "deal-button",
                    not is_valid_wager_cents(player["bet_cents"]),
                )
            )
            action_buttons.append(
                _hosted_action_button(
                    "Clear Bet",
                    "clear-bet",
                    disabled=player["bet_cents"] <= 0,
                )
            )
            if not view["viewer_is_host"]:
                action_buttons.append(_hosted_action_button("Sit Out", "sit-out"))
            if (
                player["bet_cents"] > 0
                and not is_valid_wager_cents(player["bet_cents"])
            ):
                action_buttons.append(
                    html.Span(
                        "Bet total must be in $10 increments.",
                        className="lobby-status",
                    )
                )
        elif player["status"] == "ready":
            action_buttons.append(html.Span("Your bet is locked in."))
        else:
            action_buttons.append(html.Span("You are sitting out this round."))

        if view["viewer_is_host"]:
            ready_players = [
                player for player in view["players"]
                if player["status"] == "ready"
            ]
            all_decided = all(
                player["status"] in ("ready", "sitting_out")
                for player in view["players"]
            )
            if all_decided and ready_players:
                action_buttons.append(
                    _hosted_action_button(
                        "Deal cards",
                        "deal",
                        "deal-button",
                    )
                )
    controls = []
    if bet_buttons:
        controls.append(html.Div(bet_buttons, className="hosted-bet-grid"))
    if action_buttons:
        controls.append(html.Div(action_buttons, className="hosted-seat-actions"))
    return controls


def _hosted_donation_prompt(view: dict, recipient: dict):
    if (
        view["phase"] != "betting"
        or recipient["balance_cents"] >= WAGER_STEP_CENTS
        or recipient["player_id"] == view["viewer_player_id"]
    ):
        return None

    viewer = next(
        (
            player
            for player in view["players"]
            if player["player_id"] == view["viewer_player_id"]
        ),
        None,
    )
    if viewer is None:
        return None

    shortfall = WAGER_STEP_CENTS - recipient["balance_cents"]
    donation_cents = min(
        MAX_DONATION_CENTS,
        ((shortfall + 99) // 100) * 100,
    )
    if (
        viewer["balance_cents"] < donation_cents
        or viewer["balance_cents"] - donation_cents < viewer["bet_cents"]
    ):
        return None

    return _hosted_action_button(
        "{} is a broke boy. Send them $5?".format(recipient["name"]),
        "donate:{}".format(recipient["player_id"]),
        "secondary-button donation-prompt",
    )


def _hosted_controls(view: dict) -> list:
    viewer_id = view["viewer_player_id"]
    players = {player["player_id"]: player for player in view["players"]}
    viewer = players[viewer_id]
    controls = []

    if view["phase"] == "playing":
        if view["current_player_id"] == viewer_id:
            controls.extend(
                [
                    _hosted_action_button("Hit", "hit", "deal-button"),
                    _hosted_action_button("Stand", "stand"),
                ]
            )
            if (
                not viewer["has_split"]
                and len(viewer["hands"]) == 1
                and len(viewer["hands"][0]) == 2
                and viewer["hands"][0][0]["rank"]
                == viewer["hands"][0][1]["rank"]
                and viewer["balance_cents"] >= viewer["hand_bets_cents"][0]
            ):
                controls.append(_hosted_action_button("Split", "split"))
        else:
            controls.append(html.Span("Waiting for the active player."))
    elif view["phase"] == "finished":
        controls.append(html.Span("Round complete. Check your hand history below."))
        if view["viewer_is_host"]:
            controls.append(
                _hosted_action_button("Next round", "next", "deal-button")
            )

    return controls


def _hosted_lobby_controls(view: dict) -> list:
    controls = [_hosted_action_button("Leave lobby", "leave")]
    if view["viewer_is_host"]:
        controls.append(_hosted_action_button("End lobby", "end"))
    return controls


def _hosted_card_animation_delays(
    view: dict, previous_snapshot: Optional[dict]
) -> tuple:
    dealer_cards = [
        [card["rank"], card["suit"]]
        for card in view["dealer"]
    ]
    if view["dealer_hidden"]:
        dealer_cards.append(None)
    player_hands = {
        player["player_id"]: [
            [[card["rank"], card["suit"]] for card in hand]
            for hand in player["hands"]
        ]
        for player in view["players"]
    }
    snapshot = {
        "round_number": view["round_number"],
        "game_revision": view.get("revision"),
        "dealer_cards": dealer_cards,
        "player_hands": player_hands,
    }

    same_round = (
        isinstance(previous_snapshot, dict)
        and previous_snapshot.get("round_number") == view["round_number"]
    )
    previous_dealer = (
        previous_snapshot.get("dealer_cards", [])
        if same_round
        else []
    )
    previous_players = (
        previous_snapshot.get("player_hands", {})
        if same_round
        else {}
    )
    players_with_hands = [
        player for player in view["players"] if player["hands"]
    ]
    active_count = len(players_with_hands)
    player_delays: Dict[str, Dict[int, Dict[int, int]]] = {}

    for player_index, player in enumerate(players_with_hands):
        player_id = player["player_id"]
        current_hands = player_hands[player_id]
        old_hands = previous_players.get(player_id, [])
        card_delays: Dict[int, Dict[int, int]] = {}

        if not old_hands:
            for hand_index, hand in enumerate(current_hands):
                for card_index in range(len(hand)):
                    if card_index == 0:
                        delay = player_index * CARD_DEAL_INTERVAL_MS
                    elif card_index == 1:
                        delay = (active_count + player_index) * CARD_DEAL_INTERVAL_MS
                    else:
                        delay = (
                            2 * active_count + card_index + hand_index
                        ) * CARD_DEAL_INTERVAL_MS
                    card_delays.setdefault(hand_index, {})[card_index] = delay
        elif len(old_hands) == 1 and len(current_hands) > 1:
            for hand_index, hand in enumerate(current_hands):
                if len(hand) > 1:
                    card_delays.setdefault(hand_index, {})[1] = (
                        hand_index * CARD_DEAL_INTERVAL_MS
                    )
        else:
            changed_cards = []
            for hand_index, hand in enumerate(current_hands):
                old_hand = old_hands[hand_index] if hand_index < len(old_hands) else []
                for card_index, card in enumerate(hand):
                    if card_index >= len(old_hand) or old_hand[card_index] != card:
                        changed_cards.append((hand_index, card_index))
            for index, (hand_index, card_index) in enumerate(changed_cards):
                card_delays.setdefault(hand_index, {})[card_index] = (
                    index * CARD_DEAL_INTERVAL_MS
                )

        if card_delays:
            player_delays[player_id] = card_delays

    dealer_animation_delays: Dict[int, int] = {}
    dealer_reveal_delays: Dict[int, int] = {}
    if not previous_dealer:
        for index in range(len(dealer_cards)):
            if index == 0:
                delay = 2 * active_count * CARD_DEAL_INTERVAL_MS
            elif index == 1:
                delay = (2 * active_count + 1) * CARD_DEAL_INTERVAL_MS
            else:
                delay = (2 * active_count + index) * CARD_DEAL_INTERVAL_MS
            dealer_animation_delays[index] = delay
    else:
        player_card_delays = [
            delay
            for player_hands in player_delays.values()
            for hand_delays in player_hands.values()
            for delay in hand_delays.values()
        ]
        dealer_base_delay = (
            max(player_card_delays) + CARD_DEAL_INTERVAL_MS
            if player_card_delays
            else 0
        )
        changed_dealer_cards = []
        for index, card in enumerate(dealer_cards):
            if index < len(previous_dealer) and previous_dealer[index] is None:
                dealer_reveal_delays[index] = dealer_base_delay
            elif index >= len(previous_dealer) or previous_dealer[index] != card:
                changed_dealer_cards.append(index)
        for index, card_index in enumerate(changed_dealer_cards):
            dealer_animation_delays[card_index] = dealer_base_delay + (
                CARD_FLIP_DURATION_MS + index * CARD_DEAL_INTERVAL_MS
                if dealer_reveal_delays
                else index * CARD_DEAL_INTERVAL_MS
            )

    return (
        dealer_animation_delays,
        dealer_reveal_delays,
        player_delays,
        snapshot,
    )


def _hosted_score_progression(
    cards: List[dict],
    card_delays: Optional[Dict[int, int]],
    prefix: str,
    empty_label: str,
) -> object:
    if not cards:
        return empty_label
    if not card_delays:
        return "{}{}".format(prefix, hand_total(cards))

    totals = hand_totals_by_card(cards)
    first_anim_index = min(card_delays)
    if first_anim_index >= len(cards):
        return "{}{}".format(prefix, totals[-1])

    raw_steps = [
        (
            empty_label
            if first_anim_index == 0
            else "{}{}".format(prefix, totals[first_anim_index - 1]),
            0,
        )
    ]
    current_reveal_time = 0
    for index in range(first_anim_index, len(cards)):
        if index in card_delays:
            current_reveal_time = card_delays[index] + CARD_FLIP_DURATION_MS
        raw_steps.append(
            ("{}{}".format(prefix, totals[index]), current_reveal_time)
        )

    steps = []
    for label, reveal_time in raw_steps:
        if steps and steps[-1][1] == reveal_time:
            steps[-1] = (label, reveal_time)
        else:
            steps.append((label, reveal_time))

    if len(steps) == 1:
        return steps[0][0]

    score_steps = []
    for index, (label, reveal_time) in enumerate(steps):
        is_final_step = index == len(steps) - 1
        duration = (
            1
            if is_final_step
            else max(1, steps[index + 1][1] - reveal_time)
        )
        score_steps.append(
            html.Span(
                label,
                className=(
                    "dealer-score-final"
                    if is_final_step
                    else "dealer-score-step"
                ),
                style={
                    "animationDelay": "{}ms".format(reveal_time),
                    "animationDuration": "{}ms".format(duration),
                },
            )
        )
    return html.Div(score_steps, className="dealer-score-sequence")


def _hosted_player_seats(
    view: dict,
    animation_delays: Optional[Dict[str, Dict[int, Dict[int, int]]]] = None,
    reveal_scores: bool = True,
) -> list:
    seats = []
    for player in view["players"]:
        is_current = player["player_id"] == view["current_player_id"]
        status_label = {
            "betting": "Choosing bet",
            "ready": "Ready",
            "sitting_out": "Sitting out",
            "playing": "Playing",
            "done": "Hand complete",
            "finished": "Round complete",
        }.get(player["status"], player["status"].replace("_", " ").title())
        hand_views = []
        if player["hands"]:
            for index, hand in enumerate(player["hands"]):
                hand_status = player["hand_statuses"][index]
                is_split = player["has_split"]
                active_hand = index == player["active_hand_index"] and (
                    is_current or (is_split and hand_status == "playing")
                )
                hand_delays = (
                    (animation_delays or {})
                    .get(player["player_id"], {})
                    .get(index)
                )
                cards = _hand_cards(
                    hand,
                    animation_delays=hand_delays,
                )
                prefix = (
                    "Hand {}: ".format(index + 1)
                    if is_split
                    else "Hand: "
                )
                hand_label = _hosted_score_progression(
                    hand,
                    None if reveal_scores else hand_delays,
                    prefix=prefix,
                    empty_label="{}—".format(prefix),
                )
                hand_views.append(
                    html.Div(
                        [
                            html.Div(
                                hand_label,
                                className="split-hand-label",
                            ),
                            html.Div(cards, className="split-hand-cards"),
                        ],
                        className=(
                            "split-hand-view active"
                            if active_hand
                            else "split-hand-view"
                        ),
                    )
                )
        else:
            hand_views = [
                html.Div("Cards are dealt when the host starts the round.", className="lobby-status")
            ]

        seat_children = [
            html.Div(
                [
                    html.Span(player["name"], className="hosted-seat-name"),
                    html.Span(status_label, className="hosted-seat-state"),
                ],
                className="hosted-seat-top",
            ),
            html.Div(
                [
                    html.Span(
                        "Balance {}".format(
                            _format_money(player["balance_cents"])
                        )
                    ),
                    html.Div(
                        [
                            html.Span(
                                "Bet {}".format(
                                    _format_money(player["bet_cents"])
                                )
                            ),
                            html.Div(
                                _hosted_bet_chips(player.get("bet_chips", {})),
                                className="hosted-bet-stack",
                            ),
                        ],
                        className="hosted-seat-wager",
                    ),
                ],
                className="hosted-seat-bank",
            ),
            html.Div(hand_views, className="split-hand-container"),
        ]
        if (
            reveal_scores
            and view["phase"] == "finished"
            and player["hand_outcomes"]
        ):
            outcome_flashes = []
            for index, outcome in enumerate(player["hand_outcomes"]):
                wager = player["hand_bets_cents"][index]
                if outcome == "win":
                    hand = player["hands"][index]
                    is_natural = (
                        not player["has_split"]
                        and len(hand) == 2
                        and hand_total(hand) == 21
                    )
                    winnings = wager * 3 // 2 if is_natural else wager
                    label = "Win! +{}".format(_format_money(winnings))
                elif outcome == "loss":
                    label = "Loss... -{}".format(_format_money(wager))
                else:
                    label = "Push · {} returned".format(_format_money(wager))
                outcome_flashes.append(
                    html.Span(
                        label,
                        className="hosted-outcome-flash hosted-outcome-{}".format(
                            outcome
                        ),
                        key="{}:{}:{}".format(
                            view.get("round_number", 0),
                            player["player_id"],
                            index,
                        ),
                    )
                )
            seat_children.append(
                html.Div(outcome_flashes, className="hosted-outcome-list")
            )
        seat_controls = _hosted_seat_controls(view, player)
        if seat_controls:
            seat_children.append(
                html.Div(seat_controls, className="hosted-seat-controls")
            )
        donation_prompt = _hosted_donation_prompt(view, player)
        if donation_prompt:
            seat_children.append(donation_prompt)
        if view["viewer_is_host"] and player["player_id"] != view["viewer_player_id"]:
            seat_children.append(
                _hosted_action_button(
                    "Remove player",
                    "remove:{}".format(player["player_id"]),
                )
            )
        seats.append(
            html.Section(
                seat_children,
                className=(
                    "hosted-seat active"
                    if is_current or player["has_split"]
                    else "hosted-seat"
                ),
            )
        )
    return seats


def _hosted_history(records: list) -> object:
    if not records:
        return html.Div("No completed hands yet.", className="lobby-status")
    return html.Table(
        [
            html.Thead(html.Tr([html.Th("Your hand"), html.Th("Dealer"), html.Th("Result")])),
            html.Tbody(
                [
                    html.Tr(
                        [
                            html.Td(record["player"]),
                            html.Td(record["dealer"]),
                            html.Td(record["result"]),
                        ]
                    )
                    for record in reversed(records)
                ]
            ),
        ],
        className="history-table",
    )


@app.callback(
    Output("chat-panel", "style"),
    Output("chat-open", "data"),
    Output("chat-unread", "data"),
    Input("chat-toggle", "n_clicks"),
    State("chat-open", "data"),
)
def toggle_lobby_chat(n_clicks: int, chat_open: bool) -> tuple:
    is_open = bool(chat_open)
    if n_clicks:
        is_open = not is_open
    return (
        {"display": "block"} if is_open else {"display": "none"},
        is_open,
        0 if is_open else no_update,
    )


@app.callback(
    Output("chat-input", "value"),
    Input("chat-send", "n_clicks"),
    State("chat-input", "value"),
    State("lobby-session", "data"),
)
def send_lobby_chat(n_clicks: int, message: Optional[str], session: Optional[dict]) -> str:
    if not n_clicks:
        return no_update
    if not isinstance(session, dict) or not session.get("code"):
        return ""
    try:
        lobby_manager.post_chat(
            session["code"],
            session["player_token"],
            message or "",
        )
    except (LobbyError, KeyError, TypeError):
        return message or ""
    return ""


@app.callback(
    Output("hosted-game-code", "children"),
    Output("hosted-round-message", "children"),
    Output("hosted-turn-message", "children"),
    Output("hosted-dealer-score", "children"),
    Output("hosted-dealer-cards", "children"),
    Output("hosted-player-seats", "children"),
    Output("hosted-round-controls", "children"),
    Output("hosted-player-history", "children"),
    Output("game-view-revision", "data"),
    Output("chat-messages", "children"),
    Output("chat-badge", "children"),
    Output("chat-badge", "style"),
    Output("chat-last-seen", "data"),
    Output("hosted-lobby-controls", "children"),
    Output("hosted-card-snapshot", "data"),
    Output("hosted-turn-ready-at", "data"),
    Output("hosted-score-ready-at", "data"),
    Input("game-refresh", "n_intervals"),
    Input("lobby-session", "data"),
    State("chat-open", "data"),
    State("chat-last-seen", "data"),
    State("game-view-revision", "data"),
    State("hosted-card-snapshot", "data"),
    State("hosted-turn-ready-at", "data"),
    State("hosted-score-ready-at", "data"),
)
def refresh_hosted_game_view(
    intervals: int,
    session: Optional[dict],
    chat_open: bool,
    chat_last_seen: object,
    previous_revision: object,
    previous_card_snapshot: Optional[dict],
    previous_turn_ready_at: object,
    previous_score_ready_at: object,
) -> tuple:
    if not isinstance(session, dict) or not session.get("code"):
        return "HOSTED LOBBY", "", "", "", [], [], [], [], None, [], "", {"display": "none"}, 0, [], None, None, None
    try:
        view = lobby_manager.get_game_view(
            session["code"], session["player_token"]
        )
    except (LobbyError, KeyError, TypeError) as error:
        unavailable_revision = {
            "code": session.get("code"),
            "unavailable": str(error),
        }
        if unavailable_revision == previous_revision:
            return (no_update,) * 17
        return (
            session.get("code", "HOSTED LOBBY"),
            "",
            str(error),
            "",
            [],
            [],
            [],
            [],
            unavailable_revision,
            [],
            "",
            {"display": "none"},
            0,
            [],
            None,
            None,
            None,
        )
    if view is None:
        waiting_revision = {"code": session["code"], "waiting": True}
        if waiting_revision == previous_revision:
            return (no_update,) * 17
        return (
            session["code"],
            "Waiting for the host to start the game.",
            "",
            "Total —",
            [],
            [],
            [],
            [],
            waiting_revision,
            [],
            "",
            {"display": "none"},
            0,
            [],
            None,
            None,
            None,
        )

    revision = view["lobby_revision"]
    changed = revision != previous_revision
    game_changed = (
        not isinstance(previous_card_snapshot, dict)
        or previous_card_snapshot.get("round_number") != view["round_number"]
        or previous_card_snapshot.get("game_revision") != view["revision"]
    )
    previous_player_hands = (
        previous_card_snapshot.get("player_hands", {})
        if isinstance(previous_card_snapshot, dict)
        else {}
    )
    initial_deal = (
        view["phase"] == "playing"
        and not any(previous_player_hands.values())
    )
    dealer_cards = no_update
    player_seats = no_update
    history = no_update
    card_snapshot = previous_card_snapshot
    turn_ready_at = previous_turn_ready_at
    score_ready_at = previous_score_ready_at
    if game_changed:
        (
            dealer_animation_delays,
            dealer_reveal_delays,
            player_animation_delays,
            card_snapshot,
        ) = _hosted_card_animation_delays(view, previous_card_snapshot)
        dealer_cards = [
            _card_face(
                card,
                animation_delay=dealer_animation_delays.get(index),
                reveal_delay=dealer_reveal_delays.get(index),
            )
            for index, card in enumerate(view["dealer"])
        ]
        if view["dealer_hidden"]:
            hidden_index = len(view["dealer"])
            dealer_cards.append(
                _card_face(
                    {"rank": "", "suit": "♠"},
                    hidden=True,
                    animation_delay=dealer_animation_delays.get(hidden_index),
                )
            )
        animation_delays = (
            list(dealer_animation_delays.values())
            + list(dealer_reveal_delays.values())
            + [
                delay
                for player_hands in player_animation_delays.values()
                for hand_delays in player_hands.values()
                for delay in hand_delays.values()
            ]
        )
        if animation_delays:
            animation_duration_ms = (
                max(animation_delays) + CARD_FLIP_DURATION_MS
            )
            score_ready_at = time.time() + animation_duration_ms / 1000
        else:
            score_ready_at = None
        if initial_deal:
            turn_ready_at = score_ready_at
        else:
            turn_ready_at = None

    score_ready = True
    if isinstance(score_ready_at, (int, float)):
        score_ready = time.time() >= score_ready_at
        if score_ready:
            score_ready_at = None
    else:
        score_ready_at = None
    scores_became_ready = (
        previous_score_ready_at is not None
        and score_ready_at is None
        and score_ready
    )
    if game_changed:
        player_seats = _hosted_player_seats(
            view,
            player_animation_delays,
            reveal_scores=score_ready,
        )
        if score_ready:
            history = _hosted_history(view["viewer_history"])
    elif scores_became_ready:
        player_seats = _hosted_player_seats(view)
        history = _hosted_history(view["viewer_history"])

    controls_ready = True
    if view["phase"] == "playing" and isinstance(turn_ready_at, (int, float)):
        controls_ready = time.time() >= turn_ready_at
        if controls_ready:
            turn_ready_at = None
    elif view["phase"] != "playing":
        turn_ready_at = None
    controls_became_ready = (
        previous_turn_ready_at is not None
        and turn_ready_at is None
        and controls_ready
    )
    active_player = next(
        (
            player["name"]
            for player in view["players"]
            if player["player_id"] == view["current_player_id"]
        ),
        None,
    )
    turn_message = (
        "Dealing cards..."
        if initial_deal or not controls_ready
        else "{} has the turn. Act within {} seconds.".format(
            active_player, TURN_TIMEOUT_SECONDS
        )
        if active_player
        else ""
    )
    dealer_score = no_update
    if game_changed:
        dealer_card_delays = {
            index: max(
                dealer_animation_delays.get(index, 0),
                dealer_reveal_delays.get(index, 0),
            )
            for index in range(len(view["dealer"]))
            if index in dealer_animation_delays or index in dealer_reveal_delays
        }
        dealer_score = _hosted_score_progression(
            view["dealer"],
            None if score_ready else dealer_card_delays,
            prefix="Total ",
            empty_label="Total —",
        )
    elif scores_became_ready:
        dealer_score = (
            "Total {}".format(view["dealer_total"])
            if view["dealer"]
            else "Total —"
        )
    round_controls = no_update
    if initial_deal or (
        game_changed and view["phase"] == "finished" and not score_ready
    ):
        round_controls = []
    elif (
        game_changed
        or controls_became_ready
        or (scores_became_ready and view["phase"] == "finished")
    ):
        round_controls = _hosted_controls(view)
    chat_messages = view.get("chat", [])
    chat_children = (
        [
            html.Div(
                [
                    html.Span(message["name"], className="chat-message-name"),
                    html.Span(message["message"]),
                ],
                className="chat-message",
                key=str(message["id"]),
            )
            for message in chat_messages
        ]
        if changed
        else no_update
    )
    last_seen = chat_last_seen if isinstance(chat_last_seen, int) else 0
    if chat_open:
        unread = 0
        latest_seen = view.get("chat_revision", 0)
    else:
        unread = sum(
            1
            for message in chat_messages
            if message["id"] > last_seen
            and message["player_id"] != view["viewer_player_id"]
        )
        latest_seen = last_seen
    badge_text = str(unread) if unread else ""
    badge_style = (
        {"display": "inline-grid"}
        if unread
        else {"display": "none"}
    )
    return (
        view["code"] if changed else no_update,
        view["message"] if game_changed else no_update,
        turn_message if game_changed or controls_became_ready else no_update,
        dealer_score,
        dealer_cards,
        player_seats,
        round_controls,
        history,
        revision if changed else no_update,
        chat_children,
        badge_text,
        badge_style,
        latest_seen,
        _hosted_lobby_controls(view) if changed else no_update,
        card_snapshot if game_changed else no_update,
        turn_ready_at if turn_ready_at != previous_turn_ready_at else no_update,
        score_ready_at
        if score_ready_at != previous_score_ready_at
        else no_update,
    )


@app.callback(
    Output("game-state", "data"),
    Output("dealer-hand", "children"),
    Output("player-hand", "children"),
    Output("dealer-score", "children"),
    Output("player-score", "children"),
    Output("round-message", "children"),
    Output("hit-button", "disabled"),
    Output("stand-button", "disabled"),
    Output("hit-button", "style"),
    Output("stand-button", "style"),
    Output("split-button", "style"),
    Output("deal-button", "children"),
    Output("table-chip-pile", "children"),
    Output("balance-value", "children"),
    Output("balance-flash", "children"),
    Output("bet-value", "children"),
    Output("betting-panel", "style"),
    Output("balance-loaders", "style"),
    Output("balance-load-section", "style"),
    Output("all-in-button", "disabled"),
    Output("all-in-button", "children"),
    Output({"type": "bet-chip", "value": ALL}, "disabled"),
    Output("clear-bet-button", "disabled"),
    Output("deal-button", "disabled"),
    Output("card-exit-timer", "disabled"),
    Output("card-sweep-timer", "disabled"),
    Output("dealer-result-timer", "interval"),
    Output("dealer-result-timer", "disabled"),
    Output("dealer-deal-ready-timer", "disabled"),
    Output("card-exit-timer", "interval"),
    Output("transaction-history-list", "children"),
    Output("history-summary", "children"),
    Output("clear-history-button", "disabled"),
    Output("question-modal", "style"),
    Output("question-topic", "children"),
    Output("question-prompt", "children"),
    Output("question-answer", "options"),
    Output("question-answer", "value"),
    Output("question-feedback", "children"),
    Output("funding-amount-panel", "style"),
    Output("question-panel", "style"),
    Output("question-reward", "children"),
    Output("question-hint", "children"),
    Output("question-hint", "style"),
    Output("learning-summary-modal", "style"),
    Output("learning-summary-topic", "children"),
    Output("learning-summary-question", "children"),
    Output("learning-summary-answer", "children"),
    Output("learning-summary-context", "children"),
    Output("learning-summary-reward", "children"),
    Output("learning-summary-source", "children"),
    Output("learning-summary-source", "href"),
    Input("deal-button", "n_clicks"),
    Input("hit-button", "n_clicks"),
    Input("stand-button", "n_clicks"),
    Input("split-button", "n_clicks"),
    Input("all-in-button", "n_clicks"),
    Input("clear-bet-button", "n_clicks"),
    Input({"type": "bet-chip", "value": ALL}, "n_clicks"),
    Input("add-funds-button", "n_clicks"),
    Input("close-funding-picker", "n_clicks"),
    Input({"type": "funding-amount", "value": ALL}, "n_clicks"),
    Input("submit-question-button", "n_clicks"),
    Input("close-learning-summary", "n_clicks"),
    Input("card-exit-timer", "n_intervals"),
    Input("card-sweep-timer", "n_intervals"),
    Input("dealer-result-timer", "n_intervals"),
    Input("dealer-deal-ready-timer", "n_intervals"),
    Input("clear-history-button", "n_clicks"),
    State("game-state", "data"),
    State("question-answer", "value"),
    prevent_initial_call=True,
)
def play_round(
    deal_clicks: int,
    hit_clicks: int,
    stand_clicks: int,
    split_clicks: int,
    all_in_clicks: int,
    clear_clicks: int,
    bet_chip_clicks: list,
    add_funds_clicks: int,
    close_funding_picker_clicks: int,
    funding_amount_clicks: list,
    submit_question_clicks: int,
    close_learning_summary_clicks: int,
    card_exit_intervals: int,
    card_sweep_intervals: int,
    dealer_result_intervals: int,
    dealer_deal_ready_intervals: int,
    clear_history_clicks: int,
    state: dict,
    question_answer: Optional[str],
) -> tuple:
    action = ctx.triggered_id
    player_animation_delays = {}
    player_hand_animation_delays = {}
    dealer_animation_delays = {}
    dealer_reveal_delays = {}
    exit_timer_disabled = (
        state["phase"] != "finished" or state.get("cards_exiting", False)
    )
    sweep_timer_disabled = (
        state["phase"] != "finished" or not state.get("cards_exiting", False)
    )
    result_timer_disabled = True
    dealer_deal_ready_timer_disabled = (
        state["phase"] != "playing" or state.get("dealer_deal_ready", True)
    )
    result_timer_interval = 1000
    exit_timer_interval = CARD_EXIT_DELAY_MS

    funding_action = (
        isinstance(action, str)
        and action in {
            "add-funds-button",
            "close-funding-picker",
            "submit-question-button",
            "close-learning-summary",
        }
        or isinstance(action, dict)
        and action.get("type") == "funding-amount"
    )

    if state.get("hosted") and funding_action:
        state["message"] = (
            "Coding questions and balance funding are only available in solo play."
        )
    elif action == "card-exit-timer":
        state["cards_exiting"] = True
        exit_timer_disabled = True
        sweep_timer_disabled = False
    elif action == "card-sweep-timer":
        state = clear_finished_hand(state)
        exit_timer_disabled = True
        sweep_timer_disabled = True
    elif action == "dealer-result-timer":
        state = reveal_round_result(state)
        result_timer_disabled = True
    elif action == "dealer-deal-ready-timer":
        state["dealer_deal_ready"] = True
        dealer_deal_ready_timer_disabled = True
    elif action == "clear-history-button":
        state = clear_round_history(state)
    elif action == "add-funds-button":
        state = open_funding_picker(state)
        question_answer = None
    elif action == "close-funding-picker":
        state = close_funding_picker(state)
    elif isinstance(action, dict) and action.get("type") == "funding-amount":
        state = load_balance(state, int(action["value"]) * 100)
        question_answer = None
    elif action == "submit-question-button":
        state = answer_funding_question(state, question_answer)
        question_answer = None
    elif action == "close-learning-summary":
        state = close_learning_summary(state)
    elif action == "deal-button":
        if state.get("summary_open"):
            state["message"] = "Close the learning summary before dealing."
        elif state["wager_settled"] or state["bet_cents"] <= 0:
            state["message"] = "Choose at least one chip before dealing."
        elif not is_valid_wager_cents(state["bet_cents"]):
            state["message"] = "Bets must be in $10 increments."
        elif (
            state.get("split_testing_mode")
            and state["balance_cents"] < state["bet_cents"] * 2
        ):
            state["message"] = (
                "Split testing needs enough balance for two equal wagers. "
                "Lower your bet or add funds."
            )
        else:
            shoe = state.get("shoe")
            state = commit_bet(state)
            if state.get("wager_debited"):
                state = start_round(
                    shoe,
                    state,
                    split_testing=state.get("split_testing_mode", False),
                )
                dealer_deal_ready_timer_disabled = state["phase"] != "playing"
                player_animation_delays = {
                    0: 0,
                    1: CARD_DEAL_INTERVAL_MS,
                }
                dealer_animation_delays = {
                    0: CARD_DEAL_INTERVAL_MS * 2,
                    1: CARD_DEAL_INTERVAL_MS * 3,
                }
    elif isinstance(action, dict) and action.get("type") == "bet-chip":
        state = place_bet(state, int(action["value"]) * 100)
    elif action == "all-in-button":
        state = place_all_in(state)
    elif action == "clear-bet-button":
        state = clear_bet(state)
    elif action == "hit-button":
        old_active_hand_index = state.get("active_hand_index", 0)
        old_player_count = len(active_player_hand(state))
        old_dealer_count = len(state["dealer"])
        state = hit(state)
        if state["phase"] == "finished":
            dealer_reveal_delays = {1: CARD_DEAL_INTERVAL_MS}
        dealer_start_delay = (
            CARD_DEAL_INTERVAL_MS * 2
            if dealer_reveal_delays and len(state["dealer"]) > old_dealer_count
            else 0
        )
        new_active_hand = player_hands(state)[old_active_hand_index]
        hand_animation_delays = {
            index: (index - old_player_count) * CARD_DEAL_INTERVAL_MS
            for index in range(old_player_count, len(new_active_hand))
        }
        if state.get("has_split"):
            player_hand_animation_delays[old_active_hand_index] = hand_animation_delays
        else:
            player_animation_delays = hand_animation_delays
        dealer_animation_delays = {
            index: dealer_start_delay
            + (index - old_dealer_count) * CARD_DEAL_INTERVAL_MS
            for index in range(old_dealer_count, len(state["dealer"]))
        }
    elif action == "stand-button":
        old_dealer_count = len(state["dealer"])
        state = stand(state)
        if state["phase"] == "finished":
            dealer_reveal_delays = {1: 0}
            dealer_animation_delays = {
                index: CARD_DEAL_INTERVAL_MS
                + (index - old_dealer_count) * CARD_DEAL_INTERVAL_MS
                for index in range(old_dealer_count, len(state["dealer"]))
            }
    elif action == "split-button":
        old_dealer_count = len(state["dealer"])
        state = split_hand(state)
        player_hand_animation_delays = {
            0: {1: 0},
            1: {1: CARD_DEAL_INTERVAL_MS},
        }
        if state["phase"] == "finished":
            split_transition_delay = CARD_DEAL_INTERVAL_MS * 2
            dealer_reveal_delays = {1: split_transition_delay}
            dealer_animation_delays = {
                index: split_transition_delay + CARD_DEAL_INTERVAL_MS
                + (index - old_dealer_count) * CARD_DEAL_INTERVAL_MS
                for index in range(old_dealer_count, len(state["dealer"]))
            }

    if state["phase"] == "finished":
        exit_timer_disabled = state.get("cards_exiting", False)
        sweep_timer_disabled = not state.get("cards_exiting", False)
        if not state.get("result_revealed", False):
            if "result_reveal_delay_ms" not in state:
                last_dealer_animation_delay = max(
                    list(dealer_animation_delays.values())
                    + list(dealer_reveal_delays.values())
                    + [0]
                )
                state["result_reveal_delay_ms"] = (
                    last_dealer_animation_delay + CARD_FLIP_DURATION_MS + 50
                )
            result_timer_interval = state["result_reveal_delay_ms"]
            result_timer_disabled = False
            state["card_exit_delay_ms"] = max(
                CARD_EXIT_DELAY_MS, result_timer_interval + 100
            )
        exit_timer_interval = state.get("card_exit_delay_ms", CARD_EXIT_DELAY_MS)

    in_round = state["phase"] == "playing"
    bet_chip_disabled = [
        state.get("hosted", False)
        or state.get("summary_open", False)
        or state["phase"] in ("playing", "finished")
        or not can_add_bet_chip_cents(
            state["bet_cents"],
            state["balance_cents"],
            amount,
        )
        for amount in BET_DENOMINATIONS_CENTS
    ]
    funding_enabled = not state.get("hosted", False)
    can_add_funds = (
        funding_enabled
        and state["balance_cents"] < WAGER_STEP_CENTS
        and not in_round
    )
    history = state.get("round_history", [])
    question = state.get("current_question") or {}
    summary = state.get("learning_summary") or {}
    amount = next(
        (
            option
            for option in FUNDING_AMOUNTS
            if option["amount_cents"] == state.get("funding_amount_cents")
        ),
        None,
    )
    question_modal_style = {
        "position": "fixed",
        "inset": "0",
        "zIndex": "10",
        "display": "flex"
        if funding_enabled
        and (state.get("question_open") or state.get("funding_picker_open"))
        else "none",
        "alignItems": "center",
        "justifyContent": "center",
        "padding": "20px",
        "background": "#000000b8",
    }
    funding_amount_panel_style = {
        "display": "block"
        if funding_enabled and state.get("funding_picker_open")
        else "none",
        "width": "min(100%, 430px)",
        "padding": "26px",
        "borderRadius": "14px",
        "border": "1px solid #ffffff24",
        "background": "#111a17",
        "boxShadow": "0 18px 60px #000000aa",
    }
    question_panel_style = {
        "display": "block"
        if funding_enabled and state.get("question_open")
        else "none",
        "width": "min(100%, 560px)",
        "padding": "26px",
        "borderRadius": "14px",
        "border": "1px solid #ffffff24",
        "background": "#111a17",
        "boxShadow": "0 18px 60px #000000aa",
    }
    hint_visible = state.get("question_attempts", 0) >= 2 and bool(question)
    learning_summary_style = {
        "position": "fixed",
        "inset": "0",
        "zIndex": "20",
        "display": "flex"
        if funding_enabled and state.get("summary_open")
        else "none",
        "alignItems": "center",
        "justifyContent": "center",
        "padding": "20px",
        "background": "#000000b8",
    }
    return (
        state,
        *_table(
            state,
            player_animation_delays=player_animation_delays,
            player_hand_animation_delays=player_hand_animation_delays,
            dealer_animation_delays=dealer_animation_delays,
            dealer_reveal_delays=dealer_reveal_delays,
        ),
        _format_money(state["balance_cents"]),
        _balance_flash(state),
        _format_money(state["bet_cents"]),
        {"display": "none"}
        if in_round or state["phase"] == "finished"
        else {},
        {} if can_add_funds else {"display": "none"},
        {} if can_add_funds else {"display": "none"},
        state.get("hosted", False)
        or in_round
        or state["wager_settled"]
        or _solo_max_wager_cents(state) <= 0,
        _solo_all_in_button_label(state),
        bet_chip_disabled,
        state["phase"] != "ready" or state["wager_settled"],
        in_round
        or state["wager_settled"]
        or not is_valid_wager_cents(state["bet_cents"]),
        exit_timer_disabled,
        sweep_timer_disabled,
        result_timer_interval,
        result_timer_disabled,
        dealer_deal_ready_timer_disabled,
        exit_timer_interval,
        _transaction_history(state),
        "Transaction history ({})".format(len(history)),
        not history,
        question_modal_style,
        question.get("topic", ""),
        question.get("prompt", ""),
        question.get("options", []),
        question_answer if state.get("question_open") else None,
        state.get("question_feedback", ""),
        funding_amount_panel_style,
        question_panel_style,
        "Answer correctly to earn {}".format(
            _format_money(amount["amount_cents"])
        )
        if amount
        else "Answer to earn",
        "Hint: {}".format(question.get("hint", "")) if hint_visible else "",
        {"display": "block"} if hint_visible else {"display": "none"},
        learning_summary_style,
        "{} · {} · {}".format(
            summary.get("topic", ""),
            summary.get("level", ""),
            summary.get("reward", ""),
        )
        if summary
        else "",
        summary.get("prompt", ""),
        summary.get("answer", ""),
        summary.get("hint", ""),
        "You earned {}.".format(summary.get("reward", "")) if summary else "",
        summary.get("source", {}).get("label", ""),
        summary.get("source", {}).get("url", ""),
    )


if __name__ == "__main__":
    app.run(debug=True)
