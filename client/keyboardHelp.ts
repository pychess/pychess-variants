import { h, type VNode } from 'snabbdom';
import type * as cg from 'chessgroundx/types';

import { _ } from './i18n';
import { patch } from './document';
import type { Variant } from './variants';
import { POCKET_HOTKEYS } from './pocketHotkeys';

export interface ShortcutItem {
    keys: string[];
    description: string;
    compactKeys?: boolean;
}

export interface ShortcutSection {
    title: string;
    items: ShortcutItem[];
    wide?: boolean;
}

/** What the game pages' list reads from the page's controller. */
export interface GameKeyboardHelpHost {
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

function buildPocketShortcutSection(ctrl: GameKeyboardHelpHost): ShortcutSection | null {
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

export function buildGameKeyboardHelpSections(
    ctrl: GameKeyboardHelpHost,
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

/**
 * The keyboard shortcuts dialog. The page supplies its sections; Escape or `?` closes it, the
 * other keys stay in it but Tab, and focus goes back to where it was.
 */
export class KeyboardHelp {
    private vnode: VNode | null = null;
    private returnFocus: HTMLElement | null = null;

    constructor(private readonly sections: () => ShortcutSection[]) {}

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
