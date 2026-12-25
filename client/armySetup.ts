import { h } from 'snabbdom';
import { boardSettings } from './boardSettings';
import { _ } from './i18n';
import { CWDA_ARMY_BY_BACK_RANK, VARIANTS } from './variants';

export function armySetupView(spectator: boolean, color: string, confirmed: string, choose: (army: string) => void) {
    const names: Record<string, string> = {
        fide: _('FIDE'),
        clobberers: _('Colorbound Clobberers'),
        knights: _('Nutty Knights'),
        rookies: _('Remarkable Rookies'),
    };
    const waiting = spectator || !!confirmed;
    const armies = spectator
        ? []
        : [...CWDA_ARMY_BY_BACK_RANK].filter(([rank]) => !confirmed || rank === confirmed);
    return h('div#army-setup', [
        h('form', {
            on: {
                submit: (event: SubmitEvent) => {
                    event.preventDefault();
                    const army = new FormData(event.currentTarget as HTMLFormElement).get('army');
                    if (typeof army === 'string') choose(army);
                },
            },
        }, [
            h(
                'h2',
                { attrs: { 'aria-live': 'polite' } },
                waiting ? _('Waiting for army selection') : _('Choose your army'),
            ),
            ...armies.map(([rank, army]) =>
                h('label.cwda', {
                    key: rank,
                    hook: {
                        insert: vnode => {
                            const preview = rank + '/8/8/8/8/8/8/' + rank.toUpperCase();
                            boardSettings.updateScopedPieceStyle(VARIANTS.cwda, vnode.elm as HTMLElement, preview);
                        },
                    },
                }, [
                    waiting
                        ? ''
                        : h('input', { attrs: { type: 'radio', name: 'army', value: rank, required: true } }),
                    h('span', names[army]),
                    h('div', { attrs: { 'aria-hidden': 'true' } },
                        [...(color === 'white' ? rank : rank.split('').reverse())].map(letter =>
                            h('piece.' + letter + '-piece.' + color),
                        ),
                    ),
                ]),
            ),
            waiting ? '' : h('button', { attrs: { type: 'submit' } }, _('Confirm army')),
        ]),
    ]);
}
