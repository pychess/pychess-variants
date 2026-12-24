from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from trfparse import (
    Acceleration,
    Color,
    ForbiddenGroup,
    Player,
    Result,
    RoundResult,
    validate,
)
from trfparse import Tournament as TrfTournament

from tournament.tournament import Tournament

from .history import (
    _build_player_results,
    _build_rank_map,
    _build_scoring_system,
    _forbidden_pair_ids,
    _score_points_times_ten,
    _seed_rating,
    _trf_point_scale,
)

if TYPE_CHECKING:
    from user import User

    from tournament.tournament import PlayerData


@dataclass(slots=True)
class _DutchPairingState:
    """TRF state plus waiting-player lookup used by the py4swiss backend."""

    trf: TrfTournament
    waiting_ids: set[int]
    users_by_id: dict[int, User]


def _materialize_pairings(
    *,
    tournament: Tournament,
    state: _DutchPairingState,
    backend_name: str,
    pairings_by_id: list[tuple[int, int | None]],
) -> list[tuple[User, User]]:
    """Convert backend pairing ids back into concrete waiting-player objects."""

    pairing: list[tuple[User, User]] = []
    paired_ids: set[int] = set()
    bye_ids: set[int] = set()

    for white_id, black_id in pairings_by_id:
        white_player = state.users_by_id.get(white_id)
        if white_player is None:
            raise RuntimeError(
                "%s returned unknown white player id %s in %s"
                % (backend_name, white_id, tournament.id)
            )

        if black_id is None:
            tournament._record_bye(white_player)  # type: ignore[attr-defined]
            bye_ids.add(white_id)
            continue

        black_player = state.users_by_id.get(black_id)
        if black_player is None:
            raise RuntimeError(
                "%s returned unknown black player id %s in %s"
                % (backend_name, black_id, tournament.id)
            )

        pairing.append((white_player, black_player))
        paired_ids.add(white_id)
        paired_ids.add(black_id)

    unresolved = state.waiting_ids.difference(paired_ids).difference(bye_ids)
    if unresolved:
        raise RuntimeError(
            "%s left waiting players unpaired in %s: %s"
            % (backend_name, tournament.id, sorted(unresolved))
        )

    return pairing


def _apply_janggi_scoring(trf: TrfTournament, player: Player) -> None:
    # TRF scores unrated and regular games alike. Carry the difference between
    # a variant-end result (4/2) and a regular result (7/0) into each later pairing.
    adjustment = 0
    for round_no, game in enumerate(player.rounds, start=1):
        if game.result == Result.UNRATED_WIN:
            adjustment -= 3
        elif game.result == Result.UNRATED_LOSS:
            adjustment += 2
        if adjustment:
            trf.accelerations.append(Acceleration(player.number, round_no + 1, adjustment / 10))
    player.points = round(player.points - adjustment / 10, 1)


def _build_dutch_pairing_state(
    tournament: Tournament,
    waiting_players: list[User],
    completed_rounds: int,
) -> _DutchPairingState:
    """Build the py4swiss TRF state for the next Swiss pairing call."""

    all_names = sorted(
        {player.username for player in tournament.players}.union(tournament.players_by_name)
    )

    seed_entries: list[tuple[int, str, PlayerData]] = []
    for username in all_names:
        player_data = tournament.player_data_by_name(username)
        if player_data is None:
            continue
        seed_entries.append((_seed_rating(player_data), username, player_data))

    seed_entries.sort(key=lambda item: (-item[0], item[1]))
    ids_by_name = {username: idx for idx, (_, username, _) in enumerate(seed_entries, start=1)}
    waiting_ids = {
        ids_by_name[player.username] for player in waiting_players if player.username in ids_by_name
    }

    users_by_id: dict[int, User] = {}
    for player in waiting_players:
        player_id = ids_by_name.get(player.username)
        if player_id is not None:
            users_by_id[player_id] = player

    rank_by_name = _build_rank_map(tournament, [username for _, username, _ in seed_entries])
    trf = TrfTournament(
        rounds=max(tournament.rounds, completed_rounds + 1),
        initial_color=Color.WHITE,
        scoring=_build_scoring_system(tournament.variant),
        forbidden_groups=[
            ForbiddenGroup(pair)
            for pair in sorted(_forbidden_pair_ids(tournament.forbidden_pairings, ids_by_name))
        ],
    )
    point_scale = _trf_point_scale(tournament.variant)
    for _, username, player_data in seed_entries:
        number = ids_by_name[username]
        points = _score_points_times_ten(tournament, username, player_data, completed_rounds)
        player = Player(
            number=number,
            name=username,
            rating=player_data.rating,
            points=points / point_scale,
            rank=rank_by_name[username],
            rounds=_build_player_results(
                tournament, username, player_data, ids_by_name, completed_rounds
            ),
        )
        if tournament.variant == "janggi":
            _apply_janggi_scoring(trf, player)
        if number not in waiting_ids:
            # py4swiss 0.5.0 pairs players with the shortest result history.
            player.rounds.append(RoundResult(result=Result.ZERO_POINT_BYE))
        trf.players.append(player)

    validate(trf)
    return _DutchPairingState(trf=trf, waiting_ids=waiting_ids, users_by_id=users_by_id)


__all__ = [
    "_DutchPairingState",
    "_build_dutch_pairing_state",
    "_materialize_pairings",
]
