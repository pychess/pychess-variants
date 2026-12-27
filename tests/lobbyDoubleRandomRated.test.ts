import { expect, jest, test } from '@jest/globals';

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

test.each(['fogofwar', 'laotzu', 'cwda', 'chushogi'])('%s restores Rated with its supported start', name => {
    localStorage.clear();
    localStorage.seek_rated = '1';
    localStorage.seek_double_random = 'true';
    document.body.innerHTML = lobbyDom(name);
    const ctrl = makeController();
    const chess960 = document.getElementById('chess960') as HTMLInputElement;
    chess960.checked = true;
    ctrl.setVariant();

    const rated = document.getElementById('rated') as HTMLInputElement;
    expect(rated.disabled).toBe(false);
    expect(rated.checked).toBe(true);
    expect(chess960.checked).toBe(false);
    expect(ctrl.selectedSeekChess960(VARIANTS[name], '')).toBe(name === 'laotzu');
});
