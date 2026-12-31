import { describe, expect, test } from '@jest/globals';
import type { AnalysisController } from '../client/analysis/analysisCtrl';
import { candidateLine, chuFourfold, collides, forecastExtension } from '../client/analysis/forecast';
import {
    addOrSelectChild,
    createAnalysisTree,
    getNodeList,
    mainlinePathAtPly,
    nodeAtPath,
    promoteNodePath,
} from '../client/analysis/analysisTree';
import { ChuShogiClientBoard } from '../client/chushogi';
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

    test('saved Chu Shogi branches replay from the same root with complete lion moves', () => {
        const fen = '1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 5';
        const lines = [
            ['d6d7e7', 'b12b11'],
            ['d6d7d6', 'e7e6'],
        ];
        const model = {
            variant: 'chushogi',
            board: { ply: 0, positionId: 'live', fen },
            forecast: { onMyTurn: false, lines },
        } as PyChessModel;
        const tree = createAnalysisTree([{ ...step(''), fen }]);
        let selected = '';
        const ctrl = {
            analysisTree: tree,
            status: -1,
            ply: 0,
            variant: { ui: {} },
            getTreeNodeList: () => [tree.root],
            activateTreePath: (path: string) => {
                selected = path;
            },
        } as unknown as AnalysisController;
        const original = globalThis.EventSource;
        globalThis.EventSource = class {
            close() {}
        } as unknown as typeof EventSource;
        document.body.innerHTML = '<div id="forecast"></div>';
        const extension = forecastExtension(model)!(ctrl);
        try {
            extension.onInitialBoardLoaded!();
            const buttons = document.querySelectorAll<HTMLButtonElement>('.forecast-show');
            expect(buttons).toHaveLength(2);
            for (const [i, button] of buttons.entries()) {
                expect(button.textContent).toMatch(/^3\. /);
                button.click();
                expect(
                    getNodeList(tree, selected)
                        .slice(1)
                        .map(n => n.step.move),
                ).toEqual(lines[i]);
            }
        } finally {
            extension.onDestroy?.();
            document.body.innerHTML = '';
            globalThis.EventSource = original;
        }
    });

    test('Chu Shogi repetition counts the played history and the selected branch, including lion restrictions', () => {
        const fen = '10k1/2r9/12/12/12/12/12/12/12/12/9R2/1K10 w - 1';
        const cycle = ['j2j3', 'c11c10', 'j3j2', 'c10c11'];
        const board = new ChuShogiClientBoard(fen);
        const steps = [{ ...step(''), fen }];
        for (const move of [...cycle, ...cycle, ...cycle]) {
            expect(board.push(move)).toBe(true);
            steps.push({ ...step(move), fen: board.fen() });
        }
        const tree = createAnalysisTree(steps);
        const path = getNodeList(tree, mainlinePathAtPly(tree, steps.length - 1));
        expect(chuFourfold(path.slice(0, -1))).toBe(false);
        expect(chuFourfold(path)).toBe(true);
        const last = path[path.length - 1];
        last.step.fen = last.step.fen.replace(' w - ', ' w c11 ');
        expect(chuFourfold(path)).toBe(false);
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
