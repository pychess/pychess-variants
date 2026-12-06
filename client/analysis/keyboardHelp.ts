import { _ } from '../i18n';
import type { AnalysisController } from './analysisCtrl';
import type { ShortcutSection } from '../keyboardHelp';
import { buildKeyboardMoveSections } from '../accessibility/keyboardMoveCommands';

export { isKeyboardHelpShortcut } from '../keyboardHelp';

// The analysis page's list for the keyboard help dialog (client/keyboardHelp.ts).
export function buildKeyboardHelpSections(ctrl: AnalysisController): ShortcutSection[] {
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

    sections.push(...buildKeyboardMoveSections(ctrl));
    return sections;
}
