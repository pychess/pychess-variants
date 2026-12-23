import { h, VNode } from 'snabbdom';

import gettext from 'gettext.js';

import { StringSettings } from './settings';
import { radioList } from './view';

export const i18n = gettext();
// The page's catalogue, which base.html loads before this bundle, so `_()` works at module load.
const catalogue = window.PYCHESS_I18N;
if (catalogue) {
    try {
        const lang = catalogue[''].language;
        i18n.loadJSON(catalogue, 'messages');
        i18n.setLocale(lang);
    } catch (error) {
        console.error('Could not load translations', error);
    }
}
export function _(msgid: string, ...vars: any): string {
    return i18n.gettext(msgid, vars);
}
export function ngettext(msgid: string, plural: string, n: number) {
    return i18n.ngettext(msgid, plural, n, n);
}
export function pgettext(msgctxt: string, msgid: string, ...vars: any) {
    return i18n.pgettext(msgctxt, msgid, vars);
}

export const LANGUAGES = {
    en: 'English',
    de: 'Deutsch',
    es: 'Español',
    fr: 'Français',
    gl_ES: 'Galego',
    hu: 'Magyar',
    it: 'Italiano',
    ja: '日本語',
    ko: '한국어',
    nl: 'Nederlands',
    pl: 'Polski',
    pt: 'Português',
    ru: 'Русский',
    th: 'ไทย',
    tr: 'Türkçe',
    vi: 'Tiếng Việt',
    zh_CN: '简体中文',
    zh_TW: '繁體中文',
};

const LANGUAGETEXT: { [key: string]: string } = {
    en: 'Language',
    de: 'Sprache',
    es: 'Idioma',
    fr: 'Langue',
    gl_ES: 'Lingua',
    hu: 'Nyelv',
    it: 'Lingua',
    ja: '言語',
    ko: '언어',
    nl: 'Taal',
    pl: 'Język ',
    pt: 'Lingua',
    ru: 'Язык',
    th: 'ภาษา',
    tr: 'Dil',
    vi: 'Ngôn ngữ',
    zh_CN: '语言',
    zh_TW: '語言',
};

const preferredLang = window.navigator.language.slice(0, 2);
export const translatedLanguage = LANGUAGETEXT[preferredLang] ?? 'Language';
export const translatedGameCategory = _('Game Category');

export const GAME_CATEGORY_LABELS: { [key: string]: string } = {
    all: _('All'),
    chess: _('Chess Variants'),
    makruk: _('Makruk Variants'),
    shogi: _('Shogi Variants'),
    xiangqi: _('Xiangqi Variants'),
    fairy: _('Fairy Piece Variants'),
    army: _('New Army Variants'),
    other: _('Other'),
};

export function gameCategoryLabel(key: string): string {
    return GAME_CATEGORY_LABELS[key] ?? key;
}

class LanguageSettings extends StringSettings {
    constructor() {
        super('lang', 'en');
    }

    update(): void {}

    view(): VNode {
        const langList = radioList(this, 'lang', LANGUAGES, (evt, key) => {
            this.value = key;
            (evt.target as HTMLInputElement).form!.submit();
        });
        return h('div#settings-lang', [
            h('form.radio-list', { props: { method: 'post', action: '/translation/select' } }, langList),
        ]);
    }
}

export const languageSettings = new LanguageSettings();
