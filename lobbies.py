"""Process-local lobby management for hosted blackjack sessions."""

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from hosted_game import HostedGameError, HostedRound


LOBBY_TTL_SECONDS = 20 * 60
MAX_PLAYERS = 4
MAX_PLAYER_NAME_LENGTH = 15
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class LobbyError(ValueError):
    """An invalid or unavailable lobby operation."""


@dataclass
class LobbyPlayer:
    player_id: str
    name: str
    token: str


@dataclass
class Lobby:
    code: str
    created_at: float
    host_player_id: str
    players: Dict[str, LobbyPlayer] = field(default_factory=dict)
    revision: int = 1
    game: Optional[HostedRound] = None
    chat: List[dict] = field(default_factory=list)
    chat_revision: int = 0


class LobbyManager:
    """Manage temporary rooms in one Python application process."""

    def __init__(self, clock: Optional[Callable[[], float]] = None) -> None:
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._lobbies: Dict[str, Lobby] = {}

    def create_lobby(self, name: str) -> Dict[str, str]:
        clean_name = self._validate_name(name)
        with self._lock:
            self._remove_expired()
            code = self._new_code()
            player = self._new_player(clean_name)
            self._lobbies[code] = Lobby(
                code=code,
                created_at=self._clock(),
                host_player_id=player.player_id,
                players={player.player_id: player},
            )
            return self._session_data(code, player)

    def join_lobby(self, code: str, name: str) -> Dict[str, str]:
        clean_name = self._validate_name(name)
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            if lobby.game and lobby.game.phase == "playing":
                raise LobbyError("You can join after the current hand is complete.")
            if len(lobby.players) >= MAX_PLAYERS:
                raise LobbyError("This lobby is full.")
            player = self._new_player(clean_name)
            lobby.players[player.player_id] = player
            if lobby.game:
                lobby.game.add_player(
                    {
                        "player_id": player.player_id,
                        "name": player.name,
                        "is_host": False,
                    }
                )
            lobby.revision += 1
            return self._session_data(normalized_code, player)

    def get_lobby(self, code: str, player_token: str) -> Dict[str, object]:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            current_player = self._find_player(lobby, player_token)
            return {
                "code": lobby.code,
                "is_host": current_player.player_id == lobby.host_player_id,
                "players": [
                    {
                        "player_id": player.player_id,
                        "name": player.name,
                        "is_host": player.player_id == lobby.host_player_id,
                    }
                    for player in lobby.players.values()
                ],
                "expires_at": lobby.created_at + LOBBY_TTL_SECONDS,
                "revision": lobby.revision,
                "game_started": lobby.game is not None,
                "game_phase": lobby.game.phase if lobby.game else None,
            }

    def remove_player(
        self, code: str, host_token: str, player_id: str
    ) -> None:
        if not isinstance(player_id, str):
            raise LobbyError("That player is no longer in the lobby.")
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            host = self._find_player(lobby, host_token)
            if host.player_id != lobby.host_player_id:
                raise LobbyError("Only the host can remove players.")
            if player_id == lobby.host_player_id:
                raise LobbyError("The host cannot remove themselves.")
            if player_id not in lobby.players:
                raise LobbyError("That player is no longer in the lobby.")
            del lobby.players[player_id]
            if lobby.game:
                lobby.game.remove_player(player_id)
            lobby.revision += 1

    def leave_lobby(self, code: str, player_token: str) -> bool:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            player = self._find_player(lobby, player_token)
            if player.player_id == lobby.host_player_id:
                del self._lobbies[normalized_code]
                return True
            del lobby.players[player.player_id]
            if lobby.game:
                lobby.game.remove_player(player.player_id)
            lobby.revision += 1
            return False

    def end_lobby(self, code: str, host_token: str) -> None:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            host = self._find_player(lobby, host_token)
            if host.player_id != lobby.host_player_id:
                raise LobbyError("Only the host can end this lobby.")
            del self._lobbies[normalized_code]

    def start_game(self, code: str, host_token: str) -> None:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            host = self._find_player(lobby, host_token)
            if host.player_id != lobby.host_player_id:
                raise LobbyError("Only the host can start the game.")
            if lobby.game is not None:
                raise LobbyError("The game has already started.")
            players = [
                {
                    "player_id": player.player_id,
                    "name": player.name,
                    "is_host": player.player_id == lobby.host_player_id,
                }
                for player in lobby.players.values()
            ]
            lobby.game = HostedRound(players, clock=self._clock)
            lobby.revision += 1

    def deal_round(
        self,
        code: str,
        host_token: str,
        expected_revision: Optional[int] = None,
    ) -> None:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            host = self._find_player(lobby, host_token)
            if host.player_id != lobby.host_player_id:
                raise LobbyError("Only the host can deal the round.")
            self._check_revision(lobby, expected_revision)
            if lobby.game is None:
                raise LobbyError("Start the game before dealing.")
            try:
                lobby.game.deal(host.player_id)
            except HostedGameError as error:
                raise LobbyError(str(error)) from error
            lobby.revision += 1

    def next_round(
        self,
        code: str,
        host_token: str,
        expected_revision: Optional[int] = None,
    ) -> None:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            host = self._find_player(lobby, host_token)
            if host.player_id != lobby.host_player_id:
                raise LobbyError("Only the host can start the next round.")
            self._check_revision(lobby, expected_revision)
            if lobby.game is None:
                raise LobbyError("Start the game before starting a round.")
            try:
                lobby.game.next_round(host.player_id)
            except HostedGameError as error:
                raise LobbyError(str(error)) from error
            lobby.revision += 1

    def game_action(
        self,
        code: str,
        player_token: str,
        action: str,
        amount_cents: int = 0,
        expected_revision: Optional[int] = None,
    ) -> None:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            player = self._find_player(lobby, player_token)
            self._check_revision(lobby, expected_revision)
            if lobby.game is None:
                raise LobbyError("The host has not started the game yet.")
            try:
                lobby.game.act(player.player_id, action, amount_cents)
            except HostedGameError as error:
                raise LobbyError(str(error)) from error
            lobby.revision += 1

    def get_game_view(self, code: str, player_token: str) -> Optional[dict]:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            player = self._find_player(lobby, player_token)
            if lobby.game is None:
                return None
            changed = lobby.game.auto_stand_if_due()
            if changed:
                lobby.revision += 1
            try:
                view = lobby.game.view_for(player.player_id)
            except HostedGameError as error:
                raise LobbyError(str(error)) from error
            view["code"] = lobby.code
            view["lobby_revision"] = lobby.revision
            view["is_host"] = player.player_id == lobby.host_player_id
            view["chat"] = list(lobby.chat)
            view["chat_revision"] = lobby.chat_revision
            return view

    def post_chat(self, code: str, player_token: str, message: str) -> None:
        normalized_code = self._normalize_code(code)
        if not isinstance(message, str):
            raise LobbyError("Chat messages must be text.")
        clean_message = message.strip()
        if not clean_message:
            raise LobbyError("Enter a chat message.")
        if len(clean_message) > 500:
            raise LobbyError("Chat messages must be 500 characters or fewer.")
        if not clean_message.isprintable():
            raise LobbyError("Chat messages can contain plain text only.")
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            player = self._find_player(lobby, player_token)
            self._append_chat_message(lobby, player, clean_message)

    def donate_to_broke_player(
        self,
        code: str,
        sender_token: str,
        recipient_id: str,
        expected_revision: Optional[int] = None,
    ) -> int:
        normalized_code = self._normalize_code(code)
        with self._lock:
            lobby = self._get_lobby(normalized_code)
            sender = self._find_player(lobby, sender_token)
            self._check_revision(lobby, expected_revision)
            if lobby.game is None:
                raise LobbyError("The host has not started the game yet.")
            try:
                donation_cents = lobby.game.donate_to_player(
                    sender.player_id, recipient_id
                )
            except HostedGameError as error:
                raise LobbyError(str(error)) from error

            recipient = lobby.game.players[recipient_id]
            dollars, cents = divmod(donation_cents, 100)
            amount = (
                "${:,.0f}".format(dollars)
                if not cents
                else "${:,.0f}.{:02d}".format(dollars, cents)
            )
            self._append_chat_message(
                lobby,
                sender,
                "sent {} to poor boy {}.".format(amount, recipient["name"]),
            )
            return donation_cents

    def _remove_expired(self) -> None:
        now = self._clock()
        expired_codes = [
            code
            for code, lobby in self._lobbies.items()
            if now - lobby.created_at >= LOBBY_TTL_SECONDS
        ]
        for code in expired_codes:
            del self._lobbies[code]

    def _get_lobby(self, code: str) -> Lobby:
        self._remove_expired()
        lobby = self._lobbies.get(code)
        if lobby is None:
            raise LobbyError("Lobby not found or expired.")
        return lobby

    def _find_player(self, lobby: Lobby, token: str) -> LobbyPlayer:
        if not isinstance(token, str):
            raise LobbyError("Your player session is no longer in this lobby.")
        for player in lobby.players.values():
            if secrets.compare_digest(player.token, token):
                return player
        raise LobbyError("Your player session is no longer in this lobby.")

    @staticmethod
    def _append_chat_message(
        lobby: Lobby, player: LobbyPlayer, message: str
    ) -> None:
        message_id = lobby.chat_revision + 1
        lobby.chat.append(
            {
                "id": message_id,
                "player_id": player.player_id,
                "name": player.name,
                "message": message,
            }
        )
        if len(lobby.chat) > 100:
            lobby.chat = lobby.chat[-100:]
        lobby.chat_revision = message_id
        lobby.revision += 1

    @staticmethod
    def _check_revision(lobby: Lobby, expected_revision: Optional[int]) -> None:
        if expected_revision is not None and expected_revision != lobby.revision:
            raise LobbyError("This view is out of date. Wait for the table to refresh.")

    def _new_code(self) -> str:
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if code not in self._lobbies:
                return code

    @staticmethod
    def _new_player(name: str) -> LobbyPlayer:
        return LobbyPlayer(
            player_id=secrets.token_urlsafe(9),
            name=name,
            token=secrets.token_urlsafe(32),
        )

    @staticmethod
    def _session_data(code: str, player: LobbyPlayer) -> Dict[str, str]:
        return {
            "code": code,
            "player_id": player.player_id,
            "player_token": player.token,
        }

    @staticmethod
    def _normalize_code(code: str) -> str:
        if not isinstance(code, str):
            raise LobbyError("Enter a valid six-character room code.")
        normalized = code.strip().upper()
        if len(normalized) != 6 or any(char not in CODE_ALPHABET for char in normalized):
            raise LobbyError("Enter a valid six-character room code.")
        return normalized

    @staticmethod
    def _validate_name(name: str) -> str:
        if not isinstance(name, str):
            raise LobbyError("Enter a player name.")
        clean_name = name.strip()
        if not clean_name:
            raise LobbyError("Enter a player name.")
        if len(clean_name) > MAX_PLAYER_NAME_LENGTH:
            raise LobbyError("Player names must be 15 characters or fewer.")
        if not clean_name.isprintable():
            raise LobbyError("Player names can contain plain text only.")
        return clean_name