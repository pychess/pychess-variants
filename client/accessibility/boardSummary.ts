import { h, VNode } from 'snabbdom';
import * as cg from 'chessgroundx/types';
import * as util from 'chessgroundx/util';
import { writeBoard } from 'chessgroundx/fen';

import { _, ngettext } from '@/i18n';
import * as variantColor from '@/variantColor';
import { patch } from '@/document';
import { ranksUCI } from '@/chess';
import { pieceName, Variant } from '@/variants';
import { BoardName } from '@/types';
import { Clock } from '@/clock';

/** A clock reading in words, at the precision the clock shows: "29 minutes 36 seconds". */
export function spokenTime(millis: number): string {
    const total = Math.max(0, Math.floor(millis / 1000));
    const days = Math.floor(total / 86400);
    const hours = Math.floor((total % 86400) / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    const parts: string[] = [];
    if (days > 0) parts.push(ngettext('%1 day', '%1 days', days));
    if (hours > 0) parts.push(ngettext('%1 hour', '%1 hours', hours));
    if (days === 0 && minutes > 0) parts.push(ngettext('%1 minute', '%1 minutes', minutes));
    if (days === 0 && hours === 0 && (seconds > 0 || parts.length === 0))
        parts.push(ngettext('%1 second', '%1 seconds', seconds));
    return parts.join(' ');
}

// How urgently a page's live regions speak: a round interrupts, analysis waits for a pause.
export type Politeness = 'assertive' | 'polite';

const COLORS: cg.Color[] = ['white', 'black'];

// A live region speaks only when its text changes, so the same words again (Nxd5 answered by Nxd5)
// get a trailing no-break space, added and dropped in turn.
export function respoken(shown: string, text: string): string {
    return shown === text ? `${text}\u00a0` : text;
}

/** A hidden line read out at once whenever its text changes. */
export function liveNotice(text: string): VNode {
    return h('p.sr-only', { key: 'notice', attrs: { 'aria-live': 'assertive', 'aria-atomic': 'true' } }, text);
}

function elementId(boardName: BoardName): string {
    return boardName === '' ? 'board-summary' : `board-summary-${boardName}`;
}

// The variant's own square names, so the Pieces lines agree with the move list.
export function squareName(variant: Variant, key: cg.Key): string {
    const [file, rank] = util.key2pos(key);
    const bd = variant.board.dimensions;
    switch (variant.notation) {
        case cg.Notation.SHOGI_ENGLET:
            return `${bd.width - file}${cg.letters[bd.height - rank - 1]}`;
        case cg.Notation.SHOGI_ARBNUM: // files from the right, ranks from the top: "76"
            return `${bd.width - file}${bd.height - rank}`;
        case cg.Notation.JANGGI: // rank from the top (10th is 0), then file: "83"
            return `${(bd.height - rank) % 10}${file + 1}`;
        default:
            return cg.files[file] + ranksUCI[rank];
    }
}

export function colorName(variant: Variant, color: cg.Color): string {
    return variantColor.colorName(color === 'white' ? variant.colors.first : variant.colors.second);
}

function bySquare(a: cg.Key, b: cg.Key): number {
    const [fa, ra] = util.key2pos(a);
    const [fb, rb] = util.key2pos(b);
    return fa - fb || ra - rb;
}

/** The position, last move and game status as text for screen readers, visually hidden. */
export class BoardSummaryView {
    private vnode: VNode | HTMLElement | undefined;
    private live: Politeness = 'polite';
    private boardState: cg.BoardState | undefined;
    private lastMoveShown = '';
    private pieces = '';
    private status: string | undefined;
    private clocks: Partial<Record<cg.Color, string>> = {};

    constructor(
        private readonly variant: Variant,
        private readonly boardName: BoardName,
    ) {}

    /** The page decides where the summary goes, its heading, and how urgently it speaks. */
    static placeholder(boardName: BoardName, live: Politeness): VNode {
        return h(`div#${elementId(boardName)}.sr-only`, { attrs: { 'data-live': live } });
    }

    setPosition(boardState: cg.BoardState, lastMove: string | undefined): void {
        // A new move changes the pieces; a redraw, a flip or a bughouse pocket change does not.
        const pieces = writeBoard(boardState.pieces, this.variant.board.dimensions);
        const text = lastMove ?? _('Initial position');
        if (pieces !== this.pieces || this.lastMoveShown.trimEnd() !== text) {
            this.lastMoveShown = respoken(this.lastMoveShown, text);
        }
        this.boardState = boardState;
        this.pieces = pieces;
        this.redraw();
    }

    // Called on every clock repaint, so it redraws only when the spoken time changes.
    private setClock(color: cg.Color, millis: number): void {
        const text = spokenTime(millis);
        if (this.clocks[color] === text) return;
        this.clocks[color] = text;
        this.redraw();
    }

    // color() is asked on every repaint, so a board flip is followed.
    followClock(clock: Clock, color: () => cg.Color): void {
        clock.onRender(time => this.setClock(color(), time));
        this.setClock(color(), clock.duration);
    }

    /** What the "Last move" section says, for the board's `l` key. */
    lastMoveText(): string {
        return this.lastMoveShown.trimEnd();
    }

    /** Both clocks in one line, for the board's `t` key; empty when the game has none. */
    clockText(): string {
        return COLORS.filter(color => this.clocks[color] !== undefined)
            .map(color => `${colorName(this.variant, color)}: ${this.clocks[color]}`)
            .join(', ');
    }

    // respeak: say it again even in the words already shown (a puzzle's second "Best move!"); the
    // game result is set again on every move and must not be.
    setStatus(status: string, respeak = false): void {
        this.status = respeak ? respoken(this.status ?? '', status) : status;
        this.redraw();
    }

    private redraw(): void {
        if (this.vnode === undefined) {
            const el = document.getElementById(elementId(this.boardName));
            if (el === null) return; // this page has no summary
            this.live = el.dataset.live === 'assertive' ? 'assertive' : 'polite';
            // A study chapter switch leaves the previous controller's summary here.
            el.replaceChildren();
            this.vnode = el;
        }
        this.vnode = patch(this.vnode, this.render());
    }

    // Roles in the variant's own piece order, anything else (promoted pieces) after it.
    private orderedRoles(color: cg.Color, roles: Iterable<cg.Role>): cg.Role[] {
        const order = this.variant.pieceRow[color];
        const rank = (role: cg.Role) => {
            const i = order.indexOf(role);
            return i === -1 ? order.length : i;
        };
        return [...new Set(roles)].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
    }

    private piecesByColor(color: cg.Color): string[] {
        const squares = new Map<cg.Role, cg.Key[]>();
        for (const [key, piece] of this.boardState?.pieces ?? []) {
            if (piece.color !== color) continue;
            squares.set(piece.role, [...(squares.get(piece.role) ?? []), key]);
        }
        return this.orderedRoles(color, squares.keys()).map(
            role =>
                `${pieceName(this.variant, role, color)}: ${squares
                    .get(role)!
                    .sort(bySquare)
                    .map(key => squareName(this.variant, key))
                    .join(', ')}`,
        );
    }

    private pocketByColor(color: cg.Color): string[] {
        const pocket = this.boardState?.pockets?.[color];
        if (pocket === undefined) return [];
        const roles = [...pocket.keys()].filter(role => (pocket.get(role) ?? 0) > 0);
        return this.orderedRoles(color, roles).map(
            role => `${pieceName(this.variant, role, color)}: ${pocket.get(role)}`,
        );
    }

    // Lists, not headings: the screen reader tells their nesting itself, so the summary sits under
    // whatever heading the page gives it.
    private render(): VNode {
        const region = { 'aria-live': this.live, 'aria-atomic': 'true' };
        const byColor = (title: string, rows: (color: cg.Color) => string[]) =>
            COLORS.map(color =>
                h('li', [
                    `${title}: ${colorName(this.variant, color)}`,
                    h(
                        'ul',
                        rows(color).map(row => h('li', row)),
                    ),
                ]),
            );
        const clocks = this.clockText();

        return h(`div#${elementId(this.boardName)}.sr-only`, { attrs: { 'data-live': this.live } }, [
            h('ul', [
                ...byColor(_('Pieces'), color => this.piecesByColor(color)),
                ...(this.variant.pocket ? byColor(_('Pockets'), color => this.pocketByColor(color)) : []),
                h('li', [`${_('Last move')}: `, h('span', { attrs: region }, this.lastMoveShown)]),
                // role="timer" is never announced as it changes; the time is read when the reader gets there.
                ...(clocks === ''
                    ? []
                    : [h('li', [`${_('Time')}: `, h('span', { attrs: { role: 'timer' } }, clocks)])]),
                ...(this.status === undefined
                    ? []
                    : [
                          h('li', [
                              `${_('Status')}: `,
                              h('span', { attrs: { role: 'status', ...region } }, this.status),
                          ]),
                      ]),
            ]),
        ]);
    }
}
