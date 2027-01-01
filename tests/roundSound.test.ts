import { expect, jest, test } from '@jest/globals';
import { CHUSHOGI_START, ChuShogiClientBoard } from '../client/chushogi';
import { VARIANTS } from '../client/variants';

jest.unstable_mockModule('chessgroundx', () => ({ Chessground: jest.fn() }));
const { RoundController } = await import('../client/roundCtrl');
const { sound } = await import('../client/sound');

test('the opening on the page and repeated socket snapshots play one quiet move', () => {
    const board = new ChuShogiClientBoard(CHUSHOGI_START);
    const move = 'j1k2';
    const san = board.sanMove(move);
    expect(board.push(move)).toBe(true);
    const fen = board.fen();
    const msg = {
        gameId: 'opening1',
        ply: 1,
        fen,
        lastMove: move,
        status: -1,
        berserk: { w: false, b: false },
        steps: [
            { fen: CHUSHOGI_START, turnColor: 'white' },
            { fen, move, san, turnColor: 'black' },
        ],
    };
    document.body.innerHTML = '<div id="movelist"></div>';
    const clock = { pause: jest.fn(), setTime: jest.fn() };
    const ctrl = Object.assign(Object.create(RoundController.prototype), {
        gameId: msg.gameId,
        variant: VARIANTS.chushogi,
        ffishBoard: board,
        steps: [{ fen }],
        ply: 0,
        spectator: true,
        clocks: [clock, clock],
        clocktimes: [600000, 600000],
        berserked: {},
        flipped: () => false,
        chessground: { set: jest.fn() },
        displayFen: () => fen,
        syncAliceSplitBoard: jest.fn(),
        clearPendingMoveIfConfirmed: jest.fn(),
        syncCevalActiveRoundTracking: jest.fn(),
        renderExpiration: jest.fn(),
        showExpiration: jest.fn(),
        checkStatus: jest.fn(),
        updateBoardSummary: jest.fn(),
        maybeAutoClaimDraw: jest.fn(),
    });
    const play = jest.spyOn(sound, 'moveSound').mockImplementation(() => {});
    try {
        ctrl.onMsgBoard(msg);
        ctrl.onMsgBoard(msg);
        ctrl.onMsgBoard(msg);
        expect(play).toHaveBeenCalledTimes(1);
        expect(play).toHaveBeenCalledWith(VARIANTS.chushogi, false);
        expect(board.fen()).toBe(fen);
    } finally {
        play.mockRestore();
    }
});
