import { h } from 'snabbdom';

import { _ } from '../i18n';
import { LobbyController } from '../lobby';
import { patch } from '../document';
import { VARIANTS, variantGroups } from '../variants';
import { goBackToLayer1, variantBoard } from './util';
import { layer3variant } from './layer3';

export function layer2shogi(lobbyCtrl: LobbyController, containerId: string, showBack: boolean = true): void {
    const variant = VARIANTS['shogi'];
    const shogiVariants = new Set(variantGroups.shogi.variants);
    const infoItems = [
        h('h4', _('Shogi Variants')),
        variantBoard(variant, variant.startFen),
        h(
            'p.variant-category-description.shogi-desc',
            _('The Japanese version of chess, which involves drops and promotions.'),
        ),
    ];

    if (showBack) {
        infoItems.push(
            h(
                'h5#shogil2back',
                {
                    class: { icon: true, 'icon-reply': true },
                    on: { click: () => goBackToLayer1(lobbyCtrl, 'layer2shogicont') },
                },
                _('Go Back'),
            ),
        );
    }

    const layer2cont = h('div#layer2shogicont.layer-2-container.fairy-grid', [
        h('button.layer-2-category generic-variant-info.generic-fairy', [h('div.layer-two-category-info', infoItems)]),
        h('div.button-grid', [
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'shogi') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['shogi'].icon(false) } }),
                        h('h3', VARIANTS['shogi'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('Original Shogi')),
                ],
            ),
            ...(shogiVariants.has('chushogi')
                ? [
                      h(
                          'button.layer-2-category',
                          { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'chushogi') } },
                          [
                              h('div.variant-title-l2', [
                                  h('div.icon', { attrs: { 'data-icon': VARIANTS.chushogi.icon() } }),
                                  h('h3', VARIANTS.chushogi.displayName()),
                              ]),
                              h('p.variant-extra-info', _('12×12 Shogi with lions')),
                          ],
                      ),
                  ]
                : []),
            ...(shogiVariants.has('shoshogi')
                ? [
                      h(
                          'button.layer-2-category',
                          { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'shoshogi') } },
                          [
                              h('div.variant-title-l2', [
                                  h('div.icon', { attrs: { 'data-icon': VARIANTS['shoshogi'].icon(false) } }),
                                  h('h3', VARIANTS['shoshogi'].displayName()),
                              ]),
                              h('p.variant-extra-info', _('9x9 without drops')),
                          ],
                      ),
                  ]
                : []),
            ...(shogiVariants.has('yokai')
                ? [
                      h(
                          'button.layer-2-category',
                          { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'yokai') } },
                          [
                              h('div.variant-title-l2', [
                                  h('div.icon', { attrs: { 'data-icon': VARIANTS['yokai'].icon(false) } }),
                                  h('h3', VARIANTS['yokai'].displayName()),
                              ]),
                              h('p.variant-extra-info', _('Modern 9x9 Shogi variant')),
                          ],
                      ),
                  ]
                : []),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'minishogi') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['minishogi'].icon(false) } }),
                        h('h3', VARIANTS['minishogi'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('5x5 Shogi')),
                ],
            ),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'kyotoshogi') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['kyotoshogi'].icon(false) } }),
                        h('h3', VARIANTS['kyotoshogi'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('5x5, pieces flip each turn')),
                ],
            ),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'dobutsu') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['dobutsu'].icon(false) } }),
                        h('h3', VARIANTS['dobutsu'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('3x4 game to teach Shogi')),
                ],
            ),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'gorogoroplus') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['gorogoroplus'].icon(false) } }),
                        h('h3', VARIANTS['gorogoroplus'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('5x6 with Generals')),
                ],
            ),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'torishogi') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['torishogi'].icon(false) } }),
                        h('h3', VARIANTS['torishogi'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('7x7, Bird Shogi')),
                ],
            ),
            h(
                'button.layer-2-category',
                { on: { click: () => layer3variant('layer2shogicont', lobbyCtrl, 'cannonshogi') } },
                [
                    h('div.variant-title-l2', [
                        h('div.icon', { attrs: { 'data-icon': VARIANTS['cannonshogi'].icon(false) } }),
                        h('h3', VARIANTS['cannonshogi'].displayName()),
                    ]),
                    h('p.variant-extra-info', _('Shogi with Cannons')),
                ],
            ),
        ]),
    ]);

    const container = document.getElementById(containerId) as HTMLElement;
    if (container) patch(container, layer2cont);
}
