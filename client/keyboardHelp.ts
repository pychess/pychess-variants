import { h, type VNode } from 'snabbdom';
import type * as cg from 'chessgroundx/types';

import { _ } from './i18n';
import { patch } from './document';
import type { Variant } from './variants';
import { POCKET_HOTKEYS } from './pocketHotkeys';
import { buildKeyboardMoveSections, type KeyboardMoveHost } from './accessibility/keyboardMoveCommands';

interface ShortcutItem {
    keys: string[];
    description: string;
    compactKeys?: boolean;
}

interface ShortcutSection {
    title: string;
    items: ShortcutItem[];
    wide?: boolean;
}

/** What the lists read from the page's controller. */
interface KeyboardHelpHost extends KeyboardMoveHost {
    variant: Variant;
    pocketHotkeyRoles?: readonly cg.Role[];
}

export function isKeyboardHelpShortcut(event: KeyboardEvent) {
    return event.key === '?' || (event.key === '/' && event.shiftKey);
}

// Whole words only: the move input's words ("upv", "downv") are keys too.
function formatKeyLabel(key: string) {
    return key
        .replace(/\bleft\b/i, _('Left arrow'))
        .replace(/\bright\b/i, _('Right arrow'))
        .replace(/\bup\b/i, _('Up arrow'))
        .replace(/\bdown\b/i, _('Down arrow'))
        .replace(/\bhome\b/i, _('Home'))
        .replace(/\bend\b/i, _('End'))
        .replace(/\bshift\b/i, _('Shift'))
        .replace(/\benter\b/i, _('Enter'))
        .replace(/\bspace\b/i, _('Space'))
        .replace(/\bescape\b/i, _('Escape'));
}

function renderKey(key: string): VNode {
    return h('kbd', formatKeyLabel(key));
}

function renderKeys(keys: string[], compact = false): VNode {
    return h(
        compact ? 'div.keys.compact' : 'div.keys',
        compact
            ? keys.map(renderKey)
            : keys.flatMap((key, index) =>
                  index === 0 ? [renderKey(key)] : [h('span.sep', _('or')), renderKey(key)],
              ),
    );
}

function buildPocketShortcutSection(ctrl: KeyboardHelpHost): ShortcutSection | null {
    const roles = ctrl.pocketHotkeyRoles;
    if (!roles?.length) return null;

    return {
        title: _('Drops'),
        wide: true,
        items: [
            {
                keys: POCKET_HOTKEYS.slice(0, roles.length),
                description: _('Select pocket piece by position'),
                compactKeys: true,
            },
        ],
    };
}

function buildGameKeyboardHelpSections(
    ctrl: KeyboardHelpHost,
    options: { flipDescription?: string } = {},
): ShortcutSection[] {
    const sections: ShortcutSection[] = [
        {
            title: _('Navigation'),
            items: [
                { keys: ['left'], description: _('Previous move') },
                { keys: ['right'], description: _('Next move') },
                { keys: ['up'], description: _('First move') },
                { keys: ['down'], description: _('Last move') },
            ],
        },
        {
            title: _('Board'),
            items: [
                { keys: ['f'], description: options.flipDescription || _('Flip board') },
                ...(ctrl.variant.name === 'alice' ? [{ keys: ['s'], description: _('Split boards') }] : []),
                { keys: ['?'], description: _('Show keyboard shortcuts') },
            ],
        },
    ];

    const pocketShortcutSection = buildPocketShortcutSection(ctrl);
    if (pocketShortcutSection) sections.push(pocketShortcutSection);

    if (ctrl.variant.rules.gate || ctrl.variant.name === 'duck' || ctrl.variant.name === 'supply') {
        sections.push({
            title: _('Input'),
            items: [{ keys: ['enter'], description: _('Confirm current move input') }],
        });
    }

    return sections;
}

function buildAnalysisKeyboardHelpSections(ctrl: KeyboardHelpHost): ShortcutSection[] {
    const sections: ShortcutSection[] = [
        {
            title: _('Navigation'),
            items: [
                { keys: ['left'], description: _('Previous move') },
                { keys: ['right'], description: _('Next move') },
                { keys: ['up', 'home', '0'], description: _('First move') },
                { keys: ['down', 'end', '$'], description: _('Last move') },
                { keys: ['shift+left'], description: _('Previous variation') },
                { keys: ['shift+right'], description: _('Next variation') },
                { keys: ['shift+up'], description: _('Start of variation') },
                { keys: ['shift+down'], description: _('End of variation') },
            ],
        },
        {
            title: _('Board'),
            items: [
                { keys: ['f'], description: _('Flip board') },
                { keys: ['p'], description: _('Copy position reference') },
                { keys: ['?'], description: _('Show keyboard shortcuts') },
            ],
        },
    ];

    if (ctrl.variant.rules.gate || ctrl.variant.name === 'duck' || ctrl.variant.name === 'supply') {
        sections.push({
            title: _('Input'),
            items: [{ keys: ['enter'], description: _('Confirm current move input') }],
        });
    }

    return sections;
}

/**
 * The keyboard shortcuts dialog; each kind of page has its subclass, below. While it is open it
 * keeps every key but Tab; Escape or `?` closes it and gives focus back.
 */
export abstract class KeyboardHelp {
    private vnode: VNode | null = null;
    private returnFocus: HTMLElement | null = null;

    constructor(protected readonly host: KeyboardHelpHost) {}

    /** The page's own shortcuts; the move input's follow them. */
    protected abstract pageSections(): ShortcutSection[];

    /** The controller whose move input the dialog describes. */
    protected moveInput(): KeyboardMoveHost {
        return this.host;
    }

    sections(): ShortcutSection[] {
        return [...this.pageSections(), ...buildKeyboardMoveSections(this.moveInput())];
    }

    toggle(): void {
        if (this.vnode) this.hide();
        else this.show();
    }

    show(): void {
        const container = ensureContainer();
        const vnode = view(() => this.hide(), this.sections());

        if (this.vnode === null) {
            this.returnFocus = document.activeElement as HTMLElement | null;
            document.addEventListener('keydown', this.onKeyDown, true);
            container.innerHTML = '';
            const placeholder = document.createElement('div');
            container.appendChild(placeholder);
            this.vnode = patch(placeholder, vnode);
        } else {
            this.vnode = patch(this.vnode, vnode);
        }
    }

    hide(): void {
        if (this.vnode === null) return;
        document.removeEventListener('keydown', this.onKeyDown, true);
        const container = document.getElementById('keyboard-help');
        if (container) container.style.display = 'none';
        this.vnode = null;
        this.returnFocus?.focus();
        this.returnFocus = null;
    }

    private onKeyDown = (event: KeyboardEvent) => {
        if (event.key === 'Tab') return;
        event.preventDefault();
        event.stopPropagation();
        if (event.key === 'Escape' || isKeyboardHelpShortcut(event)) this.hide();
    };
}

export class GameKeyboardHelp extends KeyboardHelp {
    protected pageSections(): ShortcutSection[] {
        return buildGameKeyboardHelpSections(this.host);
    }
}

export class AnalysisKeyboardHelp extends KeyboardHelp {
    protected pageSections(): ShortcutSection[] {
        return buildAnalysisKeyboardHelpSections(this.host);
    }
}

/** One dialog for a two-board page: its keys, then the move input of the viewer's own board. */
export class TwoBoardKeyboardHelp extends KeyboardHelp {
    constructor(
        host: KeyboardHelpHost,
        private readonly ownBoard: () => KeyboardMoveHost,
    ) {
        super(host);
    }

    protected pageSections(): ShortcutSection[] {
        return buildGameKeyboardHelpSections(this.host, { flipDescription: _('Flip boards') });
    }

    protected moveInput(): KeyboardMoveHost {
        return this.ownBoard();
    }
}

function view(close: () => void, sections: ShortcutSection[]): VNode {
    return h(
        'div.keyboard-help',
        {
            attrs: {
                role: 'dialog',
                'aria-modal': 'true',
                'aria-labelledby': 'keyboard-help-title',
            },
            on: {
                click: (event: MouseEvent) => {
                    if (event.target === event.currentTarget) close();
                },
            },
        },
        [
            h('div.keyboard-help__content', [
                h('div.keyboard-help__header', [
                    h('h2#keyboard-help-title', _('Keyboard shortcuts')),
                    h(
                        'button.keyboard-help__close',
                        {
                            attrs: { type: 'button', 'aria-label': _('Close') },
                            on: { click: () => close() },
                            hook: {
                                insert: vnode => {
                                    (vnode.elm as HTMLButtonElement).focus();
                                },
                            },
                        },
                        '×',
                    ),
                ]),
                h(
                    'div.keyboard-help__grid',
                    sections.map(section => {
                        const selector = section.wide
                            ? 'section.keyboard-help__section.keyboard-help__section--wide'
                            : 'section.keyboard-help__section';
                        return h(selector, [
                            h('h3', section.title),
                            h('table', [
                                h(
                                    'tbody',
                                    section.items.map(item =>
                                        h('tr', [
                                            h('td.keys-cell', renderKeys(item.keys, item.compactKeys)),
                                            h('td.description-cell', item.description),
                                        ]),
                                    ),
                                ),
                            ]),
                        ]);
                    }),
                ),
            ]),
        ],
    );
}

function ensureContainer() {
    let element = document.getElementById('keyboard-help');
    if (!element) {
        element = document.createElement('div');
        element.id = 'keyboard-help';
        document.body.appendChild(element);
    }
    element.style.display = 'flex';
    return element;
}
