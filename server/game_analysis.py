from __future__ import annotations

"""Apply shared server advice to completed single-board games."""

import logging
from typing import TYPE_CHECKING

from analysis_advice import advice_for_move, analysis_pv, analysis_score, prepare_analysis_line
from fairy.fairy_board import FairyBoard, normalized_fen
from typing_defs import AnalysisStep, FishnetAnalysisItem

if TYPE_CHECKING:
    from game import Game

log = logging.getLogger(__name__)


def enrich_game_analysis(
    game: Game,
    ply: int,
    previous: FishnetAnalysisItem | None,
    current: FishnetAnalysisItem,
    analysis: AnalysisStep,
) -> None:
    # Match Study/lila: no first-move advice, and only retain an alternative
    # when the engine recommends a different move and the played move gets advice.
    if ply < 2 or "advice" in analysis:
        return
    step = game.steps[ply]
    parent = game.steps[ply - 1]
    pv = analysis_pv(previous, step.get("move", ""))
    if not pv:
        return
    advice = advice_for_move(
        analysis_score(previous),
        analysis_score(current),
        previous_side_to_move=parent["turnColor"],
        current_side_to_move=step["turnColor"],
    )
    if advice is None:
        return
    try:
        needs_history = game.board.legal_moves_need_history
        board = FairyBoard(
            game.board.variant,
            initial_fen=game.board.initial_fen if needs_history else parent["fen"],
            chess960=game.chess960,
            show_promoted=game.board.show_promoted,
            legal_moves_need_history=needs_history,
        )
        if needs_history:
            for earlier in game.steps[1:ply]:
                board.push(earlier["move"])
            if board.fen != parent["fen"]:
                raise ValueError("Analysis parent reconstruction does not match stored FEN")
        variation = prepare_analysis_line(board, pv)
    except Exception:
        log.info(
            "Ignoring invalid Fishnet alternative for %s at ply %s", game.id, ply, exc_info=True
        )
        return
    analysis["advice"] = {
        "nag": advice.nag,
        "comment": advice.comment(variation[0]["san"]),
        "variation": variation,
    }
    # `p` always describes the current position in ordinary game analysis. The
    # before-move alternative lives in advice, so the PV panel/arrow remain valid.
    if current.get("pv"):
        analysis["p"] = current["pv"]


def pgn_start_ply(initial_fen: str, variant: str = "chess", chess960: bool = False) -> int:
    """Return the absolute ply of the first move, from the FEN side and move counter.

    The FEN is read in the engine's normalized form, the position SAN replay uses:
    a FEN may omit the fullmove field or carry variant fields after it.
    """
    parts = normalized_fen(variant, initial_fen, chess960).split()
    white_starts = len(parts) < 2 or parts[1] == "w"
    # The engine's form ends with the fullmove number, in Shogi-family FENs too.
    move_number = int(parts[-1]) if parts and parts[-1].isdigit() else 1
    if variant == "chushogi":
        return move_number - int((move_number % 2 == 1) == white_starts)
    return 2 * (max(1, move_number) - 1) + (0 if white_starts else 1)


def numbered_game_moves(
    sans: list[str], initial_fen: str, variant: str = "chess", chess960: bool = False
) -> str:
    """Render PGN movetext with move numbers that match the starting position."""
    start = pgn_start_ply(initial_fen, variant, chess960)
    tokens: list[str] = []
    for index, san in enumerate(sans):
        absolute_ply = start + index
        if absolute_ply % 2 == 0:
            tokens.append(f"{absolute_ply // 2 + 1}. {san}")
        elif index == 0:
            tokens.append(f"{absolute_ply // 2 + 1}... {san}")
        else:
            tokens.append(san)
    return " ".join(tokens)


def annotated_game_moves(
    sans: list[str],
    initial_fen: str,
    analysis: list[AnalysisStep | None],
    variant: str = "chess",
    chess960: bool = False,
) -> str:
    """Render annotations in game PGN exports using already validated SAN lines."""
    start = pgn_start_ply(initial_fen, variant, chess960)
    tokens: list[str] = []
    for index, san in enumerate(sans):
        absolute_ply = start + index
        prefix = (
            f"{absolute_ply // 2 + 1}."
            if absolute_ply % 2 == 0
            else (f"{absolute_ply // 2 + 1}..." if index == 0 else "")
        )
        tokens.append(f"{prefix} {san}".strip())
        row = analysis[index + 1] if index + 1 < len(analysis) else None
        advice = row.get("advice") if row else None
        if advice:
            tokens.append(f"${advice['nag']}")
            comment = advice["comment"].replace("}", "\\}")
            tokens.append("{" + comment + "}")
            line: list[str] = []
            for offset, step in enumerate(advice["variation"]):
                line_ply = absolute_ply + offset
                line_prefix = (
                    f"{line_ply // 2 + 1}."
                    if line_ply % 2 == 0
                    else (f"{line_ply // 2 + 1}..." if offset == 0 else "")
                )
                line.append(f"{line_prefix} {step['sanSAN']}".strip())
            if line:
                tokens.append("(" + " ".join(line) + ")")
    return " ".join(tokens)
