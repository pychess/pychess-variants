// Conditional premoves adapted from lichess-org/lila, ui/analyse/src/forecast.
import { h, type VNode } from 'snabbdom';
import { ChuShogiClientBoard } from '../chushogi';
import { _, ngettext } from '../i18n';
import type { Step } from '../messages';
import { patch } from '../document';
import { subscribeOngoingRealtime } from '../ongoingRealtime';
import type { PyChessModel } from '../types';
import type { AnalysisExtensionFactory } from './analysisExtension';
import { addOrSelectChild, mainlinePathAtPly, nodeAtPath, type AnalysisTreeNode } from './analysisTree';

type Line = Step[];
const moves = (line: Line) => line.map(step => step.move!);

export function candidateLine(path: AnalysisTreeNode[], root: AnalysisTreeNode, onMyTurn: boolean): Line {
    // Exploring past the game can extend the local mainline. Anchor to the exact
    // node loaded from the server, even when another line now has the same ply.
    const start = path.indexOf(root);
    if (start === -1) return [];
    const line = path.slice(start + 1, start + 31).map(node => node.step);
    if (line.length % 2 !== Number(onMyTurn)) line.pop();
    return line;
}

// A prefix or a different reply to an identical opponent sequence is replaced.
// Diverging opponent moves (and alternative first moves while drafting) coexist.
export function collides(a: Line, b: Line, onMyTurn: boolean): boolean {
    for (let i = 0; i < Math.min(a.length, b.length); i++) {
        if (a[i].move !== b[i].move) return i !== 0 && i % 2 === Number(!onMyTurn);
    }
    return true;
}

// The local Chu Shogi board starts from a FEN on each navigation. The server
// counts the whole game, including the side to move and the lion-capture restriction.
export function chuFourfold(path: AnalysisTreeNode[]): boolean {
    if (path.length < 4) return false;
    // Only the final field, the SFEN ply counter, changes on each occurrence.
    const key = (fen: string) => fen.slice(0, fen.lastIndexOf(' '));
    const current = key(path[path.length - 1].step.fen);
    let count = 0;
    for (const node of path) {
        if (key(node.step.fen) !== current) continue;
        count++;
        if (count === 4) return true;
    }
    return false;
}

export function forecastExtension(model: PyChessModel): AnalysisExtensionFactory | undefined {
    const config = model.forecast;
    const board = model.board;
    if (!config || typeof board === 'string' || !board.positionId) return;
    const { onMyTurn, lines: initialLines } = config;
    const { ply, positionId, fen } = board;
    const chu = model.variant === 'chushogi';
    // Chu Shogi increments the SFEN counter every ply.
    const counter = Number(fen.split(' ').pop()) || 1;
    const start = chu ? Math.ceil(counter / 2) : counter;
    const offset = fen.split(' ')[1] === 'b' ? 1 : 0;
    return ctrl => {
        let previous = initialLines;
        let panel: VNode | HTMLElement | null = document.getElementById('forecast');
        let root: AnalysisTreeNode | undefined;
        let lines: Line[] = [];
        let busy = false;
        let error = '';
        let stale = false;

        // Live correspondence analysis deliberately has no evaluation/round
        // socket. Listen to the site's shared game feed for position changes.
        const subscription = subscribeOngoingRealtime(data => {
            const msg = JSON.parse(data) as { gameId: string; positionId?: string; status?: number };
            if (msg.gameId !== model.gameId || busy || stale) return;
            if ((msg.positionId && msg.positionId !== positionId) || (msg.status ?? -1) >= 0) {
                stale = true;
                error = _('The game has changed.');
                redraw();
            }
        });

        function redraw() {
            if (panel && root) panel = patch(panel, h('div#forecast', render()));
        }

        function initialize() {
            const tree = ctrl.analysisTree;
            if (!tree) return;
            root = nodeAtPath(tree, mainlinePathAtPly(tree, ply));
            if (!root || root.ply !== ply || root.step.fen !== fen) {
                root = undefined;
                return;
            }
            if (previous.length) {
                const replay = chu
                    ? new ChuShogiClientBoard(fen)
                    : new ctrl.ffish.Board(ctrl.engineVariant, fen, ctrl.chess960);
                try {
                    lines = previous.map(line => {
                        replay.setFen(fen);
                        return line.map(move => {
                            const san = replay.sanMove(move, ctrl.notationAsObject);
                            replay.push(move);
                            const nextFen = replay.fen(ctrl.variant.ui.showPromoted, 0);
                            return {
                                move,
                                san,
                                fen: nextFen,
                                turnColor: nextFen.split(' ')[1] === 'w' ? 'white' : 'black',
                                check: replay.isCheck(),
                            };
                        });
                    });
                } finally {
                    replay.delete();
                }
            }
            redraw();
        }

        function show(line: Line) {
            if (!ctrl.analysisTree || !root) return;
            let path = root.path;
            for (const step of line) path = addOrSelectChild(ctrl.analysisTree, path, { ...step });
            ctrl.activateTreePath(path);
        }

        async function save(next: Line[], play?: string) {
            if (busy || stale) return;
            if (onMyTurn && !play) {
                lines = next;
                redraw();
                return;
            }
            busy = true;
            error = '';
            redraw();
            try {
                const response = await fetch('/corranalysis/' + model.gameId + '/forecasts', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ ply, positionId, play, lines: next.map(moves), previous }),
                });
                if (response.status === 409 || response.status === 403) {
                    stale = true;
                    error = _('The game or your conditional premoves have changed.');
                } else if (!response.ok || !(await response.json()).ok) {
                    throw new Error('Forecast request failed');
                } else if (play) {
                    window.location.assign('/' + model.gameId);
                    return;
                } else {
                    lines = next;
                    previous = next.map(moves);
                }
            } catch {
                // A failed response may follow a committed move. Never invite
                // the player to submit the same move twice.
                stale = !!play;
                error = play
                    ? _('Reload to check the move and saved replies.')
                    : _('Could not save conditional premoves.');
            }
            busy = false;
            redraw();
        }

        function notation(line: Line): VNode {
            return h(
                'span.forecast-moves',
                line.map((step, index) => {
                    const number = start + Math.floor((index + offset) / 2);
                    const prefix = (index + offset) % 2 === 0 ? number + '. ' : index === 0 ? number + '… ' : '';
                    return h('span', prefix + (step.san || step.move));
                }),
            );
        }

        function atFourfold(path?: AnalysisTreeNode[]): boolean {
            if (!chu || !root) return false;
            const active = path ?? ctrl.getTreeNodeList().slice(0, ctrl.ply + 1);
            return active[root.ply] === root && chuFourfold(active);
        }

        function render(): VNode[] {
            if (!root || ctrl.status >= 0) return [];
            const path = ctrl.getTreeNodeList().slice(0, ctrl.ply + 1);
            const line = candidateLine(path, root, onMyTurn);
            const first = line[0];
            const matching = lines.filter(saved => saved[0].move === first?.move);
            const candidate =
                line.length > 0 && !lines.some(saved => line.every((step, i) => step.move === saved[i]?.move));
            const next = lines.filter(saved => !collides(saved, line, onMyTurn));
            const enabled = candidate && next.length < 30;
            const locked = busy || stale;
            const continuations = matching.filter(saved => saved.length > 1).map(saved => saved.slice(1));
            return [
                h('section.forecast', { class: { loading: busy }, attrs: { 'aria-busy': String(busy) } }, [
                    h('div.forecast-box', [
                        h('h3', _('Conditional premoves')),
                        h(
                            'div.forecast-list',
                            lines.map((saved, index) =>
                                h('div.forecast-entry', [
                                    h('button.forecast-show', { on: { click: () => show(saved) } }, [
                                        h('i.icon.icon-play'),
                                        notation(saved),
                                    ]),
                                    h(
                                        'button.forecast-delete',
                                        {
                                            props: { disabled: locked, title: _('Delete') },
                                            attrs: { 'aria-label': _('Delete') },
                                            on: { click: () => save(lines.filter((_, i) => i !== index)) },
                                        },
                                        '×',
                                    ),
                                ]),
                            ),
                        ),
                        h(
                            'button.forecast-add',
                            {
                                props: { disabled: locked || !enabled },
                                on: { click: () => save([...next, line]) },
                            },
                            [
                                enabled
                                    ? h('i.icon.icon-plus-square')
                                    : h('span.forecast-info', { attrs: { 'aria-hidden': 'true' } }, 'i'),
                                enabled
                                    ? h('span', [_('Add current variation'), notation(line)])
                                    : h(
                                          'span',
                                          candidate
                                              ? _('You can save up to 30 lines.')
                                              : _('Play a variation to create conditional premoves.'),
                                      ),
                            ],
                        ),
                    ]),
                    onMyTurn && first && matching.length
                        ? h(
                              'button.forecast-play.button',
                              {
                                  props: { disabled: locked },
                                  on: { click: () => save(continuations, first.move) },
                              },
                              [
                                  h('i.icon.icon-check'),
                                  h('span', [
                                      h('strong', _('Play %1', first.san)),
                                      h(
                                          'span',
                                          continuations.length
                                              ? ngettext(
                                                    'and save %1 premove line',
                                                    'and save %1 premove lines',
                                                    continuations.length,
                                                )
                                              : _('No conditional premoves'),
                                      ),
                                  ]),
                              ],
                          )
                        : '',
                    atFourfold(path)
                        ? h('div.forecast-end', { attrs: { role: 'status' } }, _('Fourfold repetition'))
                        : '',
                    error
                        ? h('div.forecast-error', { attrs: { role: 'alert' } }, [
                              error,
                              h(
                                  'button',
                                  { on: { click: () => window.location.assign('/corranalysis/' + model.gameId) } },
                                  _('Reload'),
                              ),
                          ])
                        : '',
                ]),
            ];
        }

        return {
            preserveLineNavigation: true,
            boardInput: chu ? ({ turnColor }) => (atFourfold() ? false : turnColor) : undefined,
            beforeMoveApplied: chu ? () => !atFourfold() : undefined,
            onDestroy: subscription.close,
            onInitialBoardLoaded: initialize,
            onPositionChanged: redraw,
        };
    };
}
