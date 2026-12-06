import type { VNode } from 'snabbdom';
import type { Api } from 'chessgroundx/api';

import { patch } from '../document';
import type { Variant } from '../variants';
import { BoardSummaryView } from './boardSummary';
import { ChessgroundKeyboard } from './chessgroundKeyboard';
import type { KeyboardMove } from './keyboardMove';

/** Renders view as the element right after anchor. */
export function placeAfter(anchor: Element, view: VNode): void {
    const spot = document.createElement('div');
    anchor.after(spot);
    patch(spot, view);
}

/**
 * The keyboard board and the summary for a chessground no game controller owns (the forum
 * captcha), rendered into host: an element the page's own redraws leave empty.
 */
export function accessibleBoard(chessground: Api, variant: Variant, host: Element) {
    const summary = new BoardSummaryView(variant, '');
    const keyboard = new ChessgroundKeyboard(variant, '');
    keyboard.attach(chessground, summary);
    host.replaceChildren(document.createElement('div'), document.createElement('div'));
    patch(host.children[0], keyboard.boardView());
    patch(host.children[1], BoardSummaryView.placeholder('', 'polite'));
    summary.setPosition(chessground.state.boardState, undefined);
    // A new position; the move that made it is written by its squares (the page has no notation).
    const update = (lastMove: string | undefined) => {
        summary.setPosition(chessground.state.boardState, lastMove);
        keyboard.update();
    };
    return { summary, update };
}

/** A new position for a board's summary, its keyboard board, and text typed ahead in its move input. */
export function showPosition(
    ctrl: { chessground: Api; boardSummary: BoardSummaryView; keyboard: ChessgroundKeyboard; keyboardMove: KeyboardMove },
    lastMove: string | undefined,
): void {
    ctrl.boardSummary.setPosition(ctrl.chessground.state.boardState, lastMove);
    ctrl.keyboard.update();
    ctrl.keyboardMove.positionChanged();
}
