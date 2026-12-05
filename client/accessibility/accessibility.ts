import type { VNode } from 'snabbdom';
import type { Api } from 'chessgroundx/api';

import { patch } from '../document';
import type { Variant } from '../variants';
import { BoardSummaryView } from './boardSummary';
import { ChessgroundKeyboard } from './chessgroundKeyboard';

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
    return { keyboard, summary };
}
