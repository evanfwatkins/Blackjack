"""Process-local lobby management for hosted blackjack sessions."""

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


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
            if len(lobby.players) >= MAX_PLAYERS:
                raise LobbyError("This lobby is full.")
            player = self._new_player(clean_name)
            lobby.players[player.player_id] = player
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