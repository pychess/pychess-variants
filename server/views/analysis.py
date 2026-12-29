import aiohttp_jinja2
import forecast
from aiohttp import web
from catalogued.variants import catalogued_variant_client_doc_for_name
from const import STARTED
from fairy import FairyBoard
from game import Game
from json_utils import json_dumps, json_response
from pychess_global_app_state_utils import get_app_state
from typing_defs import ViewContext
from utils import load_game, play_move
from variants import ALL_VARIANTS, is_catalogued_variant

from views import (
    add_catalogued_client_docs_context,
    add_catalogued_variant_context,
    add_game_context,
    get_user_context,
)


@aiohttp_jinja2.template("analysis.html")
async def analysis(request: web.Request) -> ViewContext:
    user, context = await get_user_context(request, include_catalogued_variants=True)

    gameId = request.match_info.get("gameId")
    variant_key = request.match_info.get("variant") or "chess"
    catalogued_doc = None
    if is_catalogued_variant(variant_key):
        catalogued_doc = catalogued_variant_client_doc_for_name(
            get_app_state(request.app), variant_key, user.username if not user.anon else None
        )
        if catalogued_doc is None:
            variant_key = "chess"
    server_variant = ALL_VARIANTS.get(variant_key)
    if server_variant is None:
        server_variant = ALL_VARIANTS["chess"]
    elif catalogued_doc is not None:
        add_catalogued_client_docs_context(
            get_app_state(request.app), user, context, [catalogued_doc]
        )
    chess960 = bool(server_variant.chess960)
    variant = server_variant.uci_variant
    ply = request.rel_url.query.get("ply")

    if gameId is None:
        fen = request.rel_url.query.get("fen")
        if fen is None:
            fen = FairyBoard.start_fen(variant, chess960)
        else:
            fen = fen.replace(".", "+").replace("_", " ")
        context["fen"] = fen
        context["variant"] = variant
        context["chess960"] = chess960
    else:
        app_state = get_app_state(request.app)
        game = await load_game(app_state, gameId, cache_finished=False)
        if game is None:
            raise web.HTTPNotFound()

        await add_catalogued_variant_context(app_state, user, context, game.variant, game=game)

        context["view"] = "analysis"
        context["view_css"] = "analysis.css"

        correspondence = request.path.startswith("/corranalysis/")
        if correspondence and isinstance(game, Game) and forecast.allowed(game, user):
            async with game.move_lock:
                if forecast.available(game):
                    if ply is None:
                        ply = str(game.ply)
                    context["forecast"] = json_dumps(
                        {
                            "onMyTurn": game.turn_player == user.username,
                            "lines": await forecast.load(game, user),
                        }
                    )
        add_game_context(game, ply, user, context)
        if not correspondence:
            context["ct"] = json_dumps(game.crosstable)

    return context


async def save_forecasts(request: web.Request) -> web.Response:
    user, _ = await get_user_context(request)
    app_state = get_app_state(request.app)
    game = await load_game(app_state, request.match_info["gameId"], cache_finished=False)
    if not isinstance(game, Game) or not forecast.allowed(game, user):
        raise web.HTTPForbidden()
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType()
    try:
        data = await request.json()
    except ValueError as exc:
        raise web.HTTPBadRequest() from exc
    if not isinstance(data, dict):
        raise web.HTTPBadRequest()
    play = data.get("play")
    if play is not None and not isinstance(play, str):
        raise web.HTTPBadRequest()

    if (
        data.get("ply") != game.ply
        or data.get("positionId") != game.position_id()
        or (game.turn_player == user.username) != (play is not None)
    ):
        raise web.HTTPConflict()
    try:
        lines = await forecast.validate(game, data.get("lines"), play)
    except ValueError as exc:
        raise web.HTTPBadRequest() from exc

    # Validation yields without holding up live moves. Recheck the snapshot before writing.
    async with game.move_lock:
        if (
            app_state.games.get(game.id) is not game
            or not forecast.available(game)
            or data.get("ply") != game.ply
            or data.get("positionId") != game.position_id()
            or data.get("previous") != await forecast.load(game, user)
        ):
            raise web.HTTPConflict()
        if play is None:
            await forecast.save(game, user, lines)
        else:
            ply = game.ply + 1
            await play_move(
                app_state,
                user,
                game,
                play,
                ply=ply,
                position_id=game.position_id(),
                continuations=lines,
            )
            if game.ply < ply or (
                game.status <= STARTED and app_state.games.get(game.id) is not game
            ):
                raise web.HTTPConflict()
            # A play-and-save can commit the move before forecast storage fails.
            # Report uncertainty to the player instead of acknowledging a lost plan.
            if (
                lines
                and game.ply == ply
                and game.status <= STARTED
                and not await forecast.load(game, user)
            ):
                raise web.HTTPServiceUnavailable()
    return json_response({"ok": True})
