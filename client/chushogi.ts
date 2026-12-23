import type { Board } from 'ffish-es6';
import { makeWesternEngineMoveOrDrop } from 'shogiops/notation/move/western-engine';
import { type Chushogi, secondLionStepDests } from 'shogiops/position/rules/chushogi';
import { pieceCanPromote } from 'shogiops/position/util';
import { makeSfen, parseSfen } from 'shogiops/sfen';
import { isMove, makeUsi, parseUsi } from 'shogiops/util';

export const CHUSHOGI_START =
    'lfcsgekgscfl/a1b1txot1b1a/mvrhdqndhrvm/pppppppppppp/3i4i3/12/12/3I4I3/PPPPPPPPPPPP/MVRHDNQDHRVM/A1B1TOXT1B1A/LFCSGKEGSCFL w - 1';

export type ClientBoard = Pick<
    Board,
    | 'delete'
    | 'fen'
    | 'isBikjang'
    | 'isCapture'
    | 'isCheck'
    | 'isGameOver'
    | 'legalMoves'
    | 'moveStack'
    | 'pop'
    | 'push'
    | 'result'
    | 'sanMove'
    | 'setFen'
    | 'turn'
    | 'variationSan'
>;

const files = 'abcdefghijkl';
const boardSize = files.length;
const uciSquare = /[a-l](?:1[0-2]|[1-9])/g;
const usiSquare = /(?:1[0-2]|[1-9])[a-l]/g;

export function chuUciToUsi(uci: string): string {
    return uci.replace(uciSquare, square => {
        const file = boardSize - files.indexOf(square[0]);
        const rank = files[boardSize - Number(square.slice(1))];
        return `${file}${rank}`;
    });
}

export function chuUsiToUci(usi: string): string {
    return usi.replace(usiSquare, square => {
        const file = files[boardSize - Number(square.slice(0, -1))];
        const rank = boardSize - files.indexOf(square[square.length - 1]);
        return `${file}${rank}`;
    });
}

export function chuFenToSfen(fen: string): string {
    const fields = fen.trim().split(/\s+/);
    if (fields.length < 2 || fields.length > 4) throw new Error('Invalid Chu Shogi FEN');
    const [board, side, lion = '-', ply = '1'] = fields;
    if (!/^[1-9][0-9]*$/.test(ply)) throw new Error('Invalid Chu Shogi step number');
    if (side !== 'w' && side !== 'b') throw new Error('Invalid Chu Shogi side to move');
    return `${board} ${side === 'w' ? 'b' : 'w'} ${chuUciToUsi(lion)} ${ply}`;
}

function parseMove(text: string) {
    const move = parseUsi(chuUciToUsi(text));
    return move && isMove(move) && chuUsiToUci(makeUsi(move)) === text ? move : undefined;
}

function parseChuFen(fen: string) {
    const [board, side, lion, ply] = chuFenToSfen(fen).split(' ');
    // shogiops's SFEN reader accepts four digits. A game starting at 9999 can
    // legitimately reach a higher step number while it is being played.
    return parseSfen('chushogi', `${board} ${side} ${lion}`, false)
        .unwrap()
        .update({ moveNumber: Number(ply) });
}

export function validChuFen(fen: string): boolean {
    try {
        const pos = parseChuFen(fen);
        if (pos.moveNumber > 9999) return false;
        return (['sente', 'gote'] as const).every(color => {
            const royals = pos.kingsOf(color);
            return (
                royals.nonEmpty() &&
                royals.intersect(pos.board.byRole('king')).size() <= 1 &&
                royals.intersect(pos.board.byRole('prince')).size() <= 1
            );
        });
    } catch {
        return false;
    }
}

export class ChuShogiClientBoard implements ClientBoard {
    private position: Chushogi;
    private history: Array<{ position: Chushogi; move: string }> = [];
    private serverMoves?: { fen: string; moves: string[] };

    constructor(fen: string) {
        this.position = parseChuFen(fen || CHUSHOGI_START);
    }

    setFen(fen: string): void {
        this.position = parseChuFen(fen);
        this.history = [];
    }

    fen(_showPromoted?: boolean, _countStarted?: number): string {
        const [board, side, lion] = makeSfen(this.position).split(' ');
        return `${board} ${side === 'b' ? 'w' : 'b'} ${chuUsiToUci(lion)} ${this.position.moveNumber}`;
    }

    setServerMoves(fen: string, moves: string[]): void {
        this.serverMoves = { fen, moves };
    }

    legalMoves(): string {
        if (this.serverMoves?.fen === this.fen()) return this.serverMoves.moves.join(' ');
        const position = this.position;
        const canPromote = pieceCanPromote('chushogi');
        const moves: string[] = [];
        for (const [from, dests] of position.allMoveDests()) {
            const piece = position.board.pieceAt(from)!;
            for (const to of dests) {
                moves.push(makeUsi({ from, to }));
                if (canPromote(piece, from, to, position.board.pieceAt(to)))
                    moves.push(makeUsi({ from, to, promotion: true }));
                for (const end of secondLionStepDests(position, from, to))
                    moves.push(makeUsi({ from, midStep: to, to: end }));
            }
        }
        return moves.map(chuUsiToUci).join(' ');
    }

    push(text: string): boolean {
        const move = parseMove(text);
        if (!move || !this.position.isLegal(move)) return false;
        this.history.push({ position: this.position, move: text });
        this.position = this.position.play(move);
        return true;
    }

    pop(): void {
        const previous = this.history.pop();
        if (previous) this.position = previous.position;
    }

    moveStack(): string {
        return this.history.map(entry => entry.move).join(' ');
    }

    sanMove(text: string, _notation?: Parameters<Board['sanMove']>[1]): string {
        const move = parseMove(text);
        return move ? (makeWesternEngineMoveOrDrop(this.position, move) ?? '') : '';
    }

    variationSan(text: string, notation?: Parameters<Board['sanMove']>[1], moveNumbers = true): string {
        const board = new ChuShogiClientBoard(this.fen());
        const tokens: string[] = [];
        for (const move of text.split(' ').filter(Boolean)) {
            const san = board.sanMove(move, notation);
            if (!san) break;
            const ply = board.position.moveNumber;
            const white = board.turn();
            if (!board.push(move)) break;
            if (moveNumbers && (white || !tokens.length)) tokens.push(`${Math.ceil(ply / 2)}${white ? '.' : '...'}`);
            tokens.push(san);
        }
        return tokens.join(' ');
    }

    isCapture(text: string): boolean {
        const move = parseMove(text);
        if (!move) return false;
        return [move.midStep, move.to].some(
            square =>
                square !== undefined && this.position.board.pieceAt(square)?.color === (this.turn() ? 'gote' : 'sente'),
        );
    }

    turn(): boolean {
        return this.position.turn === 'sente';
    }

    isCheck(): boolean {
        return false; // Chu Shogi does not require a response to check.
    }

    isBikjang(): boolean {
        return false;
    }

    isGameOver(_claimDraw?: boolean): boolean {
        return this.position.outcome() !== undefined;
    }

    result(_claimDraw?: boolean): string {
        const outcome = this.position.outcome();
        return !outcome ? '*' : outcome.winner === 'sente' ? '1-0' : outcome.winner === 'gote' ? '0-1' : '1/2-1/2';
    }

    delete(): void {
        this.history = [];
    }
}
