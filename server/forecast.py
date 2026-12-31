"""Private correspondence lines, adapted from lichess-org/lila's round Forecast."""

from __future__ import annotations

import asyncio
import logging
from copy import copy
from time import monotonic
from typing import TYPE_CHECKING

import chushogi
from const import STARTED

if TYPE_CHECKING:
    from game import Game
    from user import User

log = logging.getLogger(__name__)
MAX_LINES = 30
MAX_PLIES = 30
VALIDATION_SLICE_SECONDS = 0.005
Lines = list[list[str]]


def available(game: Game) -> bool:
    return (
        game.corr
        and game.status <= STARTED
        and not game.bot_game
        and not game.server_variant.two_boards
        and not game.server_variant.hidden_info
        and not game.server_variant.replay_only
        and game.armies is None
        and not getattr(game, "bsetup", False)
        and not getattr(game, "wsetup", False)
        and game.persist_to_db
    )


def allowed(game: Game, user: User) -> bool:
    return available(game) and not user.anon and not user.bot and game.is_player(user)


async def validate(game: Game, lines: object, play: str | None) -> Lines:
    """Validate each distinct prefix once, using a snapshot independent of the live game."""
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise ValueError
    replies: dict[tuple[str, ...], str] = {}
    plans: Lines = []
    for line in lines:
        if not isinstance(line, list) or not 2 <= len(line) <= MAX_PLIES or len(line) % 2:
            raise ValueError
        prefix: tuple[str, ...] = ()
        for i, move in enumerate(line):
            if not isinstance(move, str) or len(move) > 32:
                raise ValueError
            if i % 2 and replies.setdefault(prefix, move) != move:
                raise ValueError
            prefix = (*prefix, move)
        plans.append(line)
    if not plans and play is None:
        return plans
    if game.variant == "chushogi":
        await _validate_chu(game, plans, play)
        return plans
    if play is not None and play not in game.legal_moves:
        raise ValueError

    board = copy(game.board)
    board.move_stack = game.board.move_stack.copy()
    if play is not None:
        board.push(play)
    positions = {(): board}
    # Engine costs vary by variant and history. Share the event loop even on a single long line.
    deadline = monotonic() + VALIDATION_SLICE_SECONDS
    for line in plans:
        prefix = ()
        for move in line:
            parent = positions[prefix]
            prefix = (*prefix, move)
            if prefix in positions:
                continue
            if move not in parent.cached_legal_moves():
                raise ValueError
            board = copy(parent)
            board.move_stack = parent.move_stack.copy()
            board.push(move)
            positions[prefix] = board
            if monotonic() >= deadline:
                await asyncio.sleep(0)
                deadline = monotonic() + VALIDATION_SLICE_SECONDS
    return plans


async def _validate_chu(game: Game, plans: Lines, play: str | None) -> None:
    # Chu Shogi tracks repetition across the whole game. A shallow board copy would
    # mutate the live engine. Snapshot the history before the first yield instead.
    board = chushogi.Game(game.board.initial_fen)
    history = tuple(game.board.move_stack)
    deadline = monotonic() + VALIDATION_SLICE_SECONDS

    async def push(move: str) -> None:
        nonlocal deadline
        # The engine accepts both USI and UCI. Saved replies match the round's exact UCI.
        if board.push(move).uci() != move:
            raise ValueError
        if monotonic() >= deadline:
            await asyncio.sleep(0)
            deadline = monotonic() + VALIDATION_SLICE_SECONDS

    for move in history:
        await push(move)
    if play is not None:
        await push(play)

    # Sorted branches share prefixes. Undo only the previous branch's suffix
    # on this private board, preserving the player's original display order.
    previous: list[str] = []
    for line in sorted(plans):
        shared = 0
        for old_move, new_move in zip(previous, line):
            if old_move != new_move:
                break
            shared += 1
        for _ in range(len(previous) - shared):
            board.pop()
        for move in line[shared:]:
            await push(move)
        previous = line


def key(game: Game, player: User) -> str:
    return f"{game.id}:{player.username}"


async def load(game: Game, player: User) -> Lines:
    doc = await game.app_state.db.forecast.find_one({"_id": key(game, player)})
    if doc and doc["ply"] == game.ply and doc["position"] == game.position_id():
        return doc["lines"]
    return []


async def save(game: Game, player: User, lines: Lines) -> None:
    # Game documents can be exported to spectators. Keep even the line count private.
    collection = game.app_state.db.forecast
    selector = {"_id": key(game, player)}
    if not lines:
        await collection.delete_one(selector)
        return
    await collection.replace_one(
        selector,
        {**selector, "ply": game.ply, "position": game.position_id(), "lines": lines},
        upsert=True,
    )


async def clear(game: Game) -> None:
    if game.corr and not game.bot_game:
        try:
            await game.app_state.db.forecast.delete_many(
                {"_id": {"$in": [key(game, game.wplayer), key(game, game.bplayer)]}}
            )
        except Exception:
            log.exception("Failed to clear conditional premoves in %s", game.id)


async def after_move(
    game: Game, mover: User, previous_position: str, move: str, continuations: Lines | None
) -> tuple[str, Lines] | None:
    try:
        if continuations:
            await save(game, mover, continuations)
        return await reply(game, previous_position, move)
    except Exception:
        # The move is already durable. A forecast failure must never adjudicate it.
        log.exception("Failed to process conditional premoves for %s", game.id)
        return None


async def reply(game: Game, previous_position: str, move: str) -> tuple[str, Lines] | None:
    """Consume the waiting player's plan. Only continuations of the played pair survive."""
    player = game.get_player_at(game.board.color, game.board)
    doc = await game.app_state.db.forecast.find_one_and_delete(
        {"_id": key(game, player), "ply": game.ply - 1, "position": previous_position}
    )
    if not doc:
        return None
    matches = [line for line in doc["lines"] if len(line) >= 2 and line[0] == move]
    if not matches or matches[0][1] not in game.legal_moves:
        return None
    answer = matches[0][1]
    return answer, [line[2:] for line in matches if line[1] == answer and len(line) > 2]
