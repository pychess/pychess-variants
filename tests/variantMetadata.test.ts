import { expect, test } from '@jest/globals';

import {
    canRateCustomStart,
    canRateStart,
    cwdaArmyClassNames,
    cwdaEngineVariant,
    devVariants,
    enabledVariants,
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
    expect(starts.every(start => canRateStart(VARIANTS.cwda, start.fen))).toBe(true);
});

test.each(['cwda', 'chushogi', 'laotzu'])('%s is available for rated games in production', name => {
    expect(devVariants).not.toContain(name);
    expect(enabledVariants).toContain(name);
    expect(canRateStart(VARIANTS[name], '', VARIANTS[name].randomStart)).toBe(true);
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

test('ordinary Fog of War is the only selectable Fog of War start', () => {
    expect(variantGroups.chess.variants).toContain('fogofwar');
    expect(VARIANTS.fogofwar.chess960).toBe(false);
    expect(canRateStart(VARIANTS.fogofwar, '')).toBe(true);
    expect(canRateStart(VARIANTS.fogofwar, '', true)).toBe(false);
    expect(enabledVariants).not.toContain('fogofwardouble');
    expect(variantGroups.chess.variants).not.toContain('fogofwardouble');
    expect(VARIANTS.fogofwardouble.ratingEnabled).toBe(false);
    expect(VARIANTS.laotzu.randomStart).toBe(true);
});
