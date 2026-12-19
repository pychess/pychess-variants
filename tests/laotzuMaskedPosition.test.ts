// The round plays from the masked FEN the server sends, not from the true
// position, and it validates a submitted move against a move list before
// sending it. Both of those have to survive fog masking: castling squares are
// revealed so the move stays generatable, and a drop onto a revealed-but-not-
// droppable square must come from the server's list, never the local engine's.
import fs from 'node:fs';
import path from 'node:path';
import { beforeAll, expect, test } from '@jest/globals';
import type { FairyStockfish } from 'ffish-es6';

import { GameController } from '../client/gameCtrl';
import { allVariantsIni, disabledVariantsForCreateMode, randomMoverOnlyVariants } from '../client/variants';
import { variantsIni } from '../client/variantsIni';

let ffish: FairyStockfish;

// White: rooks a1/g1, king b1, bishop e1, queen in hand; black king hidden.
const MASKED_CASTLING_FEN = '1*****1*/1*****1*/1*****1*/1*****1*/2****2/1*1***1*/4*2*/RK2B1R1[Q] w GA - 0 1';

const legalMoves = (variant: string, fen: string): string[] => {
    const board = new ffish.Board(variant, fen, true);
    try {
        return board.legalMoves().split(' ').filter(Boolean);
    } finally {
        board.delete();
    }
};

beforeAll(async () => {
    const moduleNs: any = await import('ffish-es6');
    const init = moduleNs.default?.default ?? moduleNs.default ?? moduleNs;
    ffish = await init({
        wasmBinary: fs.readFileSync(path.resolve('node_modules/ffish-es6/ffish.wasm')),
        printErr: () => {},
    });
    ffish.loadVariantConfig(allVariantsIni(variantsIni));
});

test('castling is generatable and playable from the masked position', () => {
    const moves = legalMoves('laotzu', MASKED_CASTLING_FEN);
    expect(moves).toContain('b1a1');

    const board = new ffish.Board('laotzu', MASKED_CASTLING_FEN, true);
    board.push('b1a1');
    expect(board.fen().split(' ')[0].split('/').pop()).toBe('2KRB1R1[Q]');
    board.delete();
});

test('the local engine offers a drop the server rejects, so the round must use the server list', () => {
    // d1 is revealed so castling works, which makes it look like a legal drop
    // target to the engine running on the masked FEN. The server does not
    // offer Q@d1, so submitting it would be rejected - the round has to check
    // against the server's list instead of this one.
    expect(legalMoves('laotzu', MASKED_CASTLING_FEN)).toContain('Q@d1');
});

test('currentLegalMoves prefers the server list and falls back to the local engine', () => {
    const currentLegalMoves = GameController.prototype.currentLegalMoves;
    const ffishBoard = { legalMoves: () => 'b1a1 Q@d1' };

    expect(currentLegalMoves.call({ serverLegalMoves: ['b1a1'], ffishBoard } as any)).toEqual(['b1a1']);
    expect(currentLegalMoves.call({ serverLegalMoves: undefined, ffishBoard } as any)).toEqual(['b1a1', 'Q@d1']);
});

test('Lao Tzu stays selectable in the AI dialog, which forces Random-Mover', () => {
    // Fairy-Stockfish cannot play it, so the dialog and the server both fall
    // back to Random-Mover. Disabling it there would make the variant card's
    // "Play with AI" button silently open a different variant.
    expect(randomMoverOnlyVariants).toContain('laotzu');
    expect(disabledVariantsForCreateMode('playAI', '', false)).not.toContain('laotzu');
});
