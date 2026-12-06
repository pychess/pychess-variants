import { _ } from '../i18n';
import type { RoundController } from '../roundCtrl';
import type { PuzzleController } from '../puzzleCtrl';
import type { RoundControllerBughouse } from '../two-board/round/roundCtrl';
import type { GameControllerBughouse } from '../two-board/common/gameCtrl';
import type { KeyboardMove } from './keyboardMove';

/** Lichess's typed commands, each offered only by a page that can do it. */
type KeyboardMoveCommand = 'clock' | 'who' | 'draw' | 'resign' | 'zerk' | 'next' | 'upv' | 'downv';

/** A command's action; a text it returns is read out. */
export type KeyboardMoveCommands = Partial<Record<KeyboardMoveCommand, () => string | void>>;

// Typed "draw" and "resign" send at once, as lichess's; the buttons ask first.
export function roundCommands(ctrl: RoundController): KeyboardMoveCommands {
    const playing = !ctrl.spectator && ctrl.status < 0;
    const send = (type: string) => ctrl.doSend({ type, gameId: ctrl.gameId });
    return {
        clock: () => ctrl.boardSummary.clockText(),
        ...(ctrl.spectator ? {} : { who: () => (ctrl.mycolor === 'white' ? ctrl.bplayer : ctrl.wplayer) }),
        ...(playing
            ? {
                  draw: () => {
                      send('draw');
                      return _('Draw offer sent');
                  },
                  resign: () => send('resign'),
              }
            : {}),
        ...(playing && ctrl.berserkable ? { zerk: ctrl.goBerserk } : {}),
    };
}

// The same words for the board this user plays; draw and resign never ask here.
export function bughouseRoundCommands(ctrl: RoundControllerBughouse, board: GameControllerBughouse): KeyboardMoveCommands {
    const color = ctrl.seats.myColor(board.boardName);
    if (color === undefined) return {};
    const opponent = ctrl.seats.byBoardAndColor(board.boardName, color === 'white' ? 'black' : 'white').player.username;
    const send = (type: string) => {
        ctrl.socket.doSend({ type, gameId: ctrl.gameId });
    };
    return {
        clock: () => board.boardSummary.clockText(),
        who: () => opponent,
        ...(ctrl.isGameOver() ? {} : { draw: () => send('draw'), resign: () => send('resign') }),
    };
}

// Lichess's puzzle words, once the puzzle is over and its vote and continue links are shown.
export function puzzleCommands(ctrl: PuzzleController): KeyboardMoveCommands {
    if (!ctrl.completed) return {};
    return {
        next: () => ctrl.continueTraining(ctrl.variant.name),
        upv: () => ctrl.postVote(true),
        downv: () => ctrl.postVote(false),
    };
}

export interface KeyboardMoveHost {
    keyboardMove?: KeyboardMove;
    keyboardMoveCommands?(): KeyboardMoveCommands;
}

// Lichess's help for its keyboard move input, when this page shows one: the moves, with an example
// from the current position so that it is in the variant's own notation, and the page's words.
export function buildKeyboardMoveSections(ctrl: KeyboardMoveHost): { title: string; items: { keys: string[]; description: string }[] }[] {
    if (!ctrl.keyboardMove?.active()) return [];
    const [san, uci] = ctrl.keyboardMove.example() ?? ['Nc3', 'b1c3'];
    const words: Record<string, string> = {
        clock: _('Read out the clocks'),
        who: _("Read out the opponent's name"),
        draw: _('Offer a draw'),
        resign: _('Resign'),
        zerk: _('Berserk'),
        next: _('Next puzzle'),
        upv: _('Vote up'),
        downv: _('Vote down'),
    };
    const offered = Object.keys(ctrl.keyboardMoveCommands?.() ?? {});
    return [
        {
            title: _('Typing moves'),
            items: [
                { keys: ['m'], description: _('Focus the move input') },
                { keys: [san, uci], description: _('Play a move, as the move list writes it or by its squares') },
                { keys: ['enter'], description: _('Play the move typed so far, or confirm a correspondence move') },
                { keys: ['escape'], description: _('Leave the move input') },
            ],
        },
        {
            title: _('Typing commands'),
            items: [
                ...offered.map(word => ({ keys: [word], description: words[word] })),
                ...(document.getElementById('chat-entry') ? [{ keys: ['/'], description: _('Focus the chat') }] : []),
                { keys: ['help', '?'], description: _('Show keyboard shortcuts') },
            ],
        },
    ];
}
