import { describe, expect, test } from '@jest/globals';
import { candidateLine, collides, forecastExtension } from '../client/analysis/forecast';
import {
    addOrSelectChild,
    createAnalysisTree,
    getNodeList,
    nodeAtPath,
    promoteNodePath,
} from '../client/analysis/analysisTree';
import type { Step } from '../client/messages';
import type { PyChessModel } from '../client/types';

function step(move: string): Step {
    return { move, fen: move, turnColor: 'white', check: false };
}

describe('correspondence analysis', () => {
    test('only the private correspondence page opts in', () => {
        const model = { board: { positionId: 'live', fen: 'start w - - 0 1' } } as PyChessModel;
        expect(forecastExtension(model)).toBeUndefined();
        expect(forecastExtension({ ...model, forecast: { onMyTurn: true, lines: [] } })).toBeDefined();
    });

    test('an earlier variation cannot be saved even after promotion to the main line', () => {
        const tree = createAnalysisTree([step(''), step('e2e4')]);
        const live = tree.root.children[0];
        let path = addOrSelectChild(tree, live.path, step('e7e5'));
        path = addOrSelectChild(tree, path, step('g1f3'));
        const other = addOrSelectChild(tree, '', step('d2d4'));
        const branch = addOrSelectChild(tree, other, step('d7d5'));
        const tip = addOrSelectChild(tree, branch, step('c2c4'));
        promoteNodePath(tree, tip, true);
        expect(candidateLine(getNodeList(tree, tip), live, false)).toEqual([]);
        expect(candidateLine(getNodeList(tree, path), live, false)).toEqual([step('e7e5'), step('g1f3')]);
        expect(candidateLine(getNodeList(tree, path), live, true)).toEqual([step('e7e5')]);
        expect(nodeAtPath(tree, path)?.ply).toBe(3);
    });

    test('drafts end on a player move within the ply limit', () => {
        const tree = createAnalysisTree([step(''), ...Array.from({ length: 32 }, (_, i) => step(String(i)))]);
        const path = Array.from(tree.byPath.values());
        expect(candidateLine(path, tree.root, true)).toHaveLength(29);
        expect(candidateLine(path, tree.root, false)).toHaveLength(30);
        expect(candidateLine(path.slice(0, 2), tree.root, false)).toEqual([]);
    });

    test('one response per trigger, with distinct opponent variations and first moves', () => {
        const first = [step('e2e4'), step('e7e5')];
        expect(collides(first, [...first, step('g1f3'), step('b8c6')], false)).toBe(true);
        expect(collides(first, [step('e2e4'), step('c7c5')], false)).toBe(true);
        expect(collides(first, [step('d2d4'), step('d7d5')], false)).toBe(false);
        expect(collides(first, [step('e2e4'), step('c7c5')], true)).toBe(false);
        expect(collides([...first, step('g1f3')], [...first, step('f1c4')], true)).toBe(true);
    });
});
