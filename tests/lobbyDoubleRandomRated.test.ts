// Picking the 960² checkbox seeks a sibling variant that is casual-only, so
// the Rated radio has to follow the sibling and not the selected variant.
// Every control update has to agree on that, including the one setVariant()
// runs last.
import { beforeEach, expect, jest, test } from '@jest/globals';

jest.unstable_mockModule('../client/main', () => ({ model: {} }));
jest.unstable_mockModule('chessgroundx', () => ({ Chessground: jest.fn() }));

const { LobbyController } = await import('../client/lobby');
const { VARIANTS } = await import('../client/variants');

const lobbyDom = (variantName: string) => `
    <select id="variant"><option value="${variantName}" selected>${variantName}</option></select>
    <select id="tc"><option value="real">real</option><option value="corr">corr</option></select>
    <div id="rating-range-setting"></div>
    <input id="min" value="9">
    <input id="inc" value="3">
    <div id="alternate-start-block"></div>
    <div id="chess960-block"><input id="chess960" type="checkbox"></div>
    <div id="double-random-block"><input id="double-random" type="checkbox"></div>
    <div id="byoyomi-period"></div>
    <div id="corr"></div>
    <input id="fen" value="">
    <label id="incrementlabel"></label>
    <input id="rated" type="radio" name="mode" value="1">
    <input id="casual" type="radio" name="mode" value="0" checked>
    <div id="color-button-group"></div>
`;

function makeController() {
    const ctrl = Object.create(LobbyController.prototype);
    Object.assign(ctrl, {
        createMode: 'createGame',
        anon: false,
        title: '',
        profileid: '',
        tcMode: 'real',
        botSupportedVariants: null,
        minutesValues: [0, 1, 2, 3, 5, 10, 15, 20, 30, 5],
    });
    return ctrl;
}

const setVariant = (doubleRandom: boolean) => {
    const ctrl = makeController();
    (document.getElementById('double-random') as HTMLInputElement).checked = doubleRandom;
    ctrl.setVariant();
    return document.getElementById('rated') as HTMLInputElement;
};

beforeEach(() => {
    localStorage.clear();
    // The dialog restores a previously chosen Rated from here, which is what
    // used to switch the radio back on for the casual sibling.
    localStorage.seek_rated = '1';
    document.body.innerHTML = lobbyDom('fogofwar');
});

test('Rated stays disabled when the lobby restores a 960² selection', () => {
    expect(VARIANTS['fogofwar'].ratingEnabled).toBe(true);
    expect(VARIANTS['fogofwardouble'].ratingEnabled).toBe(false);

    const rated = setVariant(true);
    expect(rated.disabled).toBe(true);
    expect(rated.checked).toBe(false);
    expect((document.getElementById('casual') as HTMLInputElement).checked).toBe(true);
});

test('Rated comes back for the parent variant', () => {
    const rated = setVariant(false);
    expect(rated.disabled).toBe(false);
    expect(rated.checked).toBe(true);
});

test('Fog of War 960 is casual during DEV testing', () => {
    (document.getElementById('chess960') as HTMLInputElement).checked = true;
    const rated = setVariant(false);
    expect(rated.disabled).toBe(true);
    expect((document.getElementById('casual') as HTMLInputElement).checked).toBe(true);
});
