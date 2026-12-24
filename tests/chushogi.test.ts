import { Notation } from 'chessgroundx/types';

import { squareName } from '../client/accessibility/boardSummary';
import { ChuShogiClientBoard, chuFenToSfen, chuUciToUsi, chuUsiToUci, validChuFen } from '../client/chushogi';
import { uci2cg, cg2uci, uci2LastMove } from '../client/chess';
import { disabledVariantsForCreateMode, VARIANTS } from '../client/variants';

const lionFen = '1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 1';

test('Chu Shogi appears in Play with AI with Fairy-Stockfish disabled', () => {
    expect(disabledVariantsForCreateMode('playAI', 'Fairy-Stockfish', false)).not.toContain('chushogi');
    expect(VARIANTS.chushogi.aiDisabled).toBe(true);
    expect(disabledVariantsForCreateMode('playBOT', 'other-bot', false)).toContain('chushogi');
});

test('Chu Shogi board labels match the numeric files and letter ranks in moves', () => {
    expect(VARIANTS.chushogi.notation).toBe(Notation.SHOGI_ENGLET);
    const board = new ChuShogiClientBoard(VARIANTS.chushogi.startFen);
    expect(board.sanMove('c1b2')).toBe(`C-${squareName(VARIANTS.chushogi, 'b2')}`);
    expect(squareName(VARIANTS.chushogi, 'l<')).toBe('1a');
    expect(squareName(VARIANTS.chushogi, 'a1')).toBe('12l');
});

test('Chu Shogi preserves both lion legs and ranks 10 through 12', () => {
    for (const move of ['d6d7d6', 'j12k11l10', 'a4a5', 'j11l12+']) {
        expect(chuUsiToUci(chuUciToUsi(move))).toBe(move);
        expect(cg2uci(uci2cg(move))).toBe(move);
    }
    expect(chuUciToUsi('d6d7e7')).toBe('9g9f8f');
    expect(uci2LastMove('j12k11l10')).toEqual(['j<', 'k;', 'l:']);
    expect(chuFenToSfen(lionFen.replace('w - 1', 'w g5 42'))).toMatch(/ b 6h 42$/);
});

test('Chu Shogi replays a double capture and reverses it', () => {
    const board = new ChuShogiClientBoard(lionFen);
    expect(board.legalMoves().split(' ')).toContain('d6d7e7');
    expect(board.push('d6d7e7')).toBe(true);
    expect(board.fen()).toBe('1r9k/12/12/12/12/4N7/12/12/12/12/12/K11 b - 2');
    board.pop();
    expect(board.fen()).toBe(lionFen);
    board.setServerMoves(lionFen, ['d6d7e7']);
    expect(board.legalMoves()).toBe('d6d7e7');
});

test('Chu Shogi custom starts can use a prince instead of a king', () => {
    expect(validChuFen(lionFen.replace('K11', '+E11'))).toBe(true);
    expect(validChuFen(lionFen.replace('K11', 'KK10'))).toBe(false);
    const highCounter = new ChuShogiClientBoard(lionFen.replace(' - 1', ' - 9999'));
    expect(highCounter.push('d6d7e7')).toBe(true);
    expect(highCounter.fen()).toMatch(/- 10000$/);
    expect(new ChuShogiClientBoard(highCounter.fen()).fen()).toBe(highCounter.fen());
});
