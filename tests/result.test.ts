import { describe, expect, test } from '@jest/globals';

import { aiDisplayName, aiLevel, gameResultText, result } from '../client/result';
import { VARIANTS } from '../client/variants';

describe('result text rendering', () => {
    test('does not announce a winner for unresolved unknown-finish results', () => {
        expect(result(VARIANTS.xiangqi, 11, '*')).toBe('Unknown reason');
    });

    test.each([
        ['royals_captured', '1-0', 'All royal pieces captured • Black won'],
        ['bare_king', '1-0', 'Bare king • Black won'],
        ['stalemate', '0-1', 'No legal moves • White won'],
        ['perpetual', '0-1', 'Perpetual attack • White won'],
        ['repetition', '1/2-1/2', 'Fourfold repetition • Draw'],
        ['insufficient_material', '1/2-1/2', 'Insufficient material • Draw'],
        [undefined, '1-0', 'Variant ending • Black won'],
    ])('renders Chu Shogi ending %s', (endReason, score, label) => {
        expect(gameResultText({ variant: VARIANTS.chushogi, status: 12, result: score, endReason })).toBe(label);
    });

    test('distinguishes the Chu Shogi move limit from an agreed draw', () => {
        const game = { variant: VARIANTS.chushogi, status: 5, result: '1/2-1/2' };
        expect(gameResultText({ ...game, endReason: 'move_limit' })).toBe('Move limit reached • Draw');
        expect(gameResultText(game)).toBe('Draw');
    });
});

describe('AI display rendering', () => {
    test('labels the built-in AI with the dedicated Alice engine name for Alice games', () => {
        expect(aiDisplayName('Fairy-Stockfish', 'alice')).toBe('Alice-Stockfish');
        expect(aiDisplayName('Fairy-Stockfish', 'chess')).toBe('Fairy-Stockfish');
        expect(aiDisplayName('Random-Mover', 'alice')).toBe('Random-Mover');
    });

    test('shows levels for built-in engine opponents', () => {
        expect(aiLevel('Fairy-Stockfish', 6)).toBe(' level 6');
        expect(aiLevel('Minase', 6)).toBe(' level 6');
        expect(aiLevel('Alice-Stockfish', 6)).toBe(' level 6');
        expect(aiLevel('Random-Mover', 0)).toBe('');
    });
});
