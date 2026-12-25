import { expect, test } from '@jest/globals';

import {
    canRateCustomStart,
    canRateStart,
    cwdaArmyClassNames,
    cwdaEngineVariant,
    devVariants,
    VARIANTS,
    variantGroups,
} from '../client/variants';

test('hidden info metadata is set for fogofwar', () => {
    expect(VARIANTS.fogofwar.hiddenInfo).toBe(true);
    expect(VARIANTS.fogofwar.hiddenInfoMode).toBe('fog');
});

test('hidden info metadata is set for jieqi', () => {
    expect(VARIANTS.jieqi.hiddenInfo).toBe(true);
    expect(VARIANTS.jieqi.hiddenInfoMode).toBe('covered_pieces');
});

test('hidden info metadata defaults to none for normal variants', () => {
    expect(VARIANTS.chess.hiddenInfo).toBe(false);
    expect(VARIANTS.chess.hiddenInfoMode).toBe('none');
});

test('only curated alternate starts can be rated', () => {
    expect(canRateStart(VARIANTS.chess, '')).toBe(true);
    expect(canRateCustomStart(VARIANTS.chess, VARIANTS.chess.alternateStart!['No castle'].fen)).toBe(true);
    expect(canRateCustomStart(VARIANTS.chess, VARIANTS.chess.alternateStart!.UpsideDown.fen)).toBe(false);
    expect(canRateCustomStart(VARIANTS.capablanca, VARIANTS.capablanca.alternateStart!.Gothic.fen)).toBe(true);
});

test('custom start rating check normalizes whitespace', () => {
    const noCastle = VARIANTS.chess.alternateStart!['No castle'].fen;
    expect(canRateCustomStart(VARIANTS.chess, `  ${noCastle.replaceAll(' ', '   ')}  `)).toBe(true);
});

test('Chess with Different Armies exposes all 16 ordered matchups', () => {
    const starts = Object.values(VARIANTS.cwda.alternateStart!);

    expect(VARIANTS.cwda._displayName).toBe('cwda');
    expect(Object.keys(VARIANTS.cwda.alternateStart!)[0]).toBe('FIDE — Clobberers');
    expect(starts).toHaveLength(16);
    expect(new Set(starts.map(start => start.fen)).size).toBe(16);
    expect(starts.every(start => start.canRated)).toBe(true);
    expect(cwdaEngineVariant(VARIANTS.cwda.alternateStart!['FIDE — FIDE'].fen)).toBe('chess');
    expect(VARIANTS.cwda.ratingEnabled).toBe(false);
    expect(canRateStart(VARIANTS.cwda, '')).toBe(false);
    expect(canRateStart(VARIANTS.cwda, starts[0].fen)).toBe(false);
});

test('Chess with Different Armies remains DEV-only until approved', () => {
    expect(devVariants).toContain('cwda');
});

test('Chess with Different Armies resolves color reversals to one engine profile', () => {
    const normal = 'gihokhig/pppppppp/8/8/8/8/PPPPPPPP/DWACKAWD w KQkq - 0 1';
    const reversed = 'dwackawd/pppppppp/8/8/8/8/PPPPPPPP/GIHOKHIG w KQkq - 0 1';

    expect(cwdaEngineVariant(normal)).toBe('cwda-clobberers-knights');
    expect(cwdaEngineVariant(reversed)).toBe('cwda-clobberers-knights');
    expect(cwdaEngineVariant('')).toBe('cwda-fide-clobberers');
});

test('Chess with Different Armies identifies each side for army-specific artwork', () => {
    const fen = 'gihokhig/pppppppp/8/8/8/8/PPPPPPPP/DWACKAWD w KQkq - 0 1';

    expect(cwdaArmyClassNames(fen)).toEqual(['cwda-black-knights', 'cwda-white-clobberers']);
    expect(cwdaArmyClassNames('')).toEqual([]);
});

test('a double-random sibling is offered through its parent, not as its own entry', () => {
    const parent = VARIANTS.fogofwar;
    const sibling = VARIANTS[parent.doubleRandomVariant!];

    // The parent still offers the ordinary mirrored 960 choice...
    expect(parent.chess960).toBe(true);
    expect(parent.randomStart).toBe(false);

    // ...while the sibling is always randomized, so it must never render a
    // Chess960 checkbox of its own (lobby and study form both key off this).
    expect(sibling.randomStart).toBe(true);

    // It is reached through the parent's checkbox, so it is not a standalone
    // option in the shared variant picker.
    expect(variantGroups.chess.variants).toContain('fogofwar');
    expect(variantGroups.chess.variants).not.toContain('fogofwardouble');
});

test('the double-random sibling may differ from its parent in whether it is rated', () => {
    expect(VARIANTS.fogofwar.ratingEnabled).toBe(true);
    expect(VARIANTS.fogofwardouble.ratingEnabled).toBe(false);
});
