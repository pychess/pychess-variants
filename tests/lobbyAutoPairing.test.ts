import { afterEach, expect, jest, test } from '@jest/globals';

jest.unstable_mockModule('../client/main', () => ({ model: {} }));
jest.unstable_mockModule('chessgroundx', () => ({ Chessground: jest.fn() }));

const { LobbyController } = await import('../client/lobby');
const { VARIANTS } = await import('../client/variants');

function lobby() {
    document.body.innerHTML = `
        <counter id="ap_cnt"></counter>
        <div class="seek-container"><table class="seeks"></table></div>
        <div class="corr-container"><table class="seeks"></table></div>
        <div class="auto-rating-range">
            <input id="auto-rating-min" value="-150"><input id="auto-rating-max" value="250">
        </div>
        <div class="variants"><input name="va_chess" type="checkbox" checked></div>
        <div class="timecontrols"><input name="tc_1+0" type="checkbox" checked></div>`;
    const doSend = jest.fn();
    const ctrl = Object.assign(Object.create(LobbyController.prototype), {
        anon: false, title: '', seeksRevision: 0, autoPairingQueued: false, autoPairingOptions: [], doSend,
    });
    const receive = (message: object) => ctrl.onMessage(new MessageEvent('message', { data: JSON.stringify(message) }));
    return { ctrl, receive, doSend };
}

const available = {
    type: 'ap_cnt', cnt: 2,
    options: [
        ['chess', false, 3, 2, 0], ['chess', true, 5, 5, 0], ['shogi', false, 2, 15, 3],
        ['bughouse', false, 3, 2, 0], ['unknown', false, 3, 2, 0], ['borderlands', false, 3, 2, 0],
    ],
};

afterEach(() => {
    document.body.innerHTML = '';
    localStorage.clear();
});

test('availability updates independently and respects variant filters and eligibility', () => {
    const { ctrl, receive } = lobby();
    receive(available);
    const labels = () => Array.from(document.querySelectorAll('option'), option => option.textContent);
    expect(labels()).toEqual([
        `${VARIANTS.chess.displayName(false)} 3+2`,
        `${VARIANTS.chess.displayName(true)} 5+5`,
        `${VARIANTS.shogi.displayName(false)} 2+3×15(b)`,
    ]);
    ctrl.allowedVariants = new Set(['shogi']);
    receive(available);
    expect(labels()).toEqual([`${VARIANTS.shogi.displayName(false)} 2+3×15(b)`]);
    ctrl.anon = true;
    receive(available);
    expect(labels()).toEqual([]);
    ctrl.anon = false;
    ctrl.title = 'BOT';
    receive(available);
    expect(labels()).toEqual([]);
});

test('live row survives seek refresh, joins only the selection and leaves saved choices intact', () => {
    const { receive, doSend } = lobby();
    localStorage.va_chess = 'true';
    localStorage['tc_1+0'] = 'true';
    receive(available);
    const select = document.querySelector('select')!;
    expect(select.labels[0].textContent).toBe('Auto pairing available');
    select.selectedIndex = 1;
    const seek = {
        user: 'Seeker', title: '', variant: 'chess', color: 'r', fen: '', target: '', chess960: false,
        base: 3, inc: 2, byoyomi: 0, rated: true, rating: 1500, bot: false,
    };
    receive({ type: 'get_seeks', seeks: [{ ...seek, day: 0 }, { ...seek, day: 2 }] });
    const rows = document.querySelectorAll('.seek-container tbody tr');
    expect(rows).toHaveLength(2);
    expect(rows[0].querySelector('select')).toBe(select);
    expect(rows[1].textContent).toContain('Seeker');
    expect(document.querySelectorAll('.corr-container tbody tr')).toHaveLength(1);
    expect(document.querySelectorAll('.seek-container .auto-pairing-available')).toHaveLength(1);
    expect(document.querySelector('.corr-container select')).toBeNull();
    const button = document.querySelector<HTMLButtonElement>('.auto-pairing-available button')!;
    button.click();
    expect(doSend).toHaveBeenCalledWith({
        type: 'create_auto_pairing', variants: [['chess', true]], tcs: [[5, 5, 0]], rrmin: -150, rrmax: 250,
    });
    expect(localStorage.va_chess).toBe('true');
    expect(localStorage['tc_1+0']).toBe('true');
    expect(localStorage.va_chess960).toBeUndefined();
    expect(document.querySelectorAll('input:checked')).toHaveLength(2);
    receive({ type: 'auto_pairing_on' });
    expect(button.disabled).toBe(true);
    button.click();
    expect(doSend).toHaveBeenCalledTimes(1);
    receive({ type: 'auto_pairing_off' });
    expect(button.disabled).toBe(false);
    receive({ type: 'ap_cnt', cnt: 0, options: [] });
    expect(document.querySelector('.auto-pairing-available')).toBeNull();
    expect(document.querySelector('.seek-container tbody tr')).toBe(rows[1]);
    expect(document.querySelector('#ap_cnt')!.textContent).toContain('0');
});
