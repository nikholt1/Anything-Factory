import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import {
  createGame,
  getGameStatus,
  getLegalMoves,
  isInCheck,
  makeMove,
  parsePositions,
  surrender,
  squareToIndex,
} from "./chess.mjs";

const square = squareToIndex;

function game(pieces, turn = "white") {
  return createGame(pieces.map(([piece, position]) => ({ piece, square: position })), turn);
}

function move(state, from, to, promotion) {
  return makeMove(state, { from: square(from), to: square(to), promotion });
}

test("initial position provides standard legal moves and blocks pieces", async () => {
  const positions = parsePositions(await readFile(
    new URL("./initial_board/pieces.txt", import.meta.url),
    "utf8",
  ));
  const state = createGame(positions);

  assert.equal(state.board.filter(Boolean).length, 32);
  assert.equal(state.board.flatMap((_, from) => getLegalMoves(state, from)).length, 20);
  assert.deepEqual(getLegalMoves(state, square("a1")), []);
  assert.deepEqual(
    getLegalMoves(state, square("e2")).map(({ to }) => to).sort((a, b) => a - b),
    [square("e3"), square("e4")].sort((a, b) => a - b),
  );
});

test("a legal capture updates both squares and passes the turn", () => {
  let state = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white rook", "a1"], ["black bishop", "a5"],
  ]);
  state = move(state, "a1", "a5");

  assert.equal(state.board[square("a1")], null);
  assert.deepEqual(state.board[square("a5")], { color: "white", type: "rook", moved: true });
  assert.equal(state.turn, "black");
  assert.deepEqual(getGameStatus(state).current_score, { white: 5, black: 0 });
  assert.equal(getGameStatus(state).near_to_win, "white");
});

test("en passant removes the captured pawn and expires after one reply", () => {
  let state = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white pawn", "e5"], ["black pawn", "d7"],
  ], "black");
  state = move(state, "d7", "d5");
  assert.ok(getLegalMoves(state, square("e5")).some(({ to }) => to === square("d6")));
  state = move(state, "e5", "d6");
  assert.equal(state.board[square("d5")], null);
  assert.equal(state.board[square("d6")].type, "pawn");

  state = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white pawn", "e5"], ["black pawn", "d7"],
  ], "black");
  state = move(state, "d7", "d5");
  state = move(state, "e1", "e2");
  state = move(state, "e8", "e7");
  assert.ok(!getLegalMoves(state, square("e5")).some(({ to }) => to === square("d6")));
});

test("castling moves both pieces and is forbidden through check", () => {
  let state = game([
    ["white king", "e1"], ["white rook", "h1"], ["black king", "e8"],
  ]);
  assert.ok(getLegalMoves(state, square("e1")).some(({ to }) => to === square("g1")));
  state = move(state, "e1", "g1");
  assert.equal(state.board[square("g1")].type, "king");
  assert.equal(state.board[square("f1")].type, "rook");
  assert.equal(state.board[square("h1")], null);

  state = game([
    ["white king", "e1"], ["white rook", "h1"],
    ["black king", "a8"], ["black rook", "f8"],
  ]);
  assert.ok(!getLegalMoves(state, square("e1")).some(({ to }) => to === square("g1")));
});

test("a move cannot expose its king or capture the opposing king", () => {
  const state = game([
    ["white king", "e1"], ["white rook", "e2"],
    ["black king", "a8"], ["black rook", "e8"],
  ]);
  assert.ok(!isInCheck(state, "white"));
  assert.ok(!getLegalMoves(state, square("e2")).some(({ to }) => to === square("d2")));

  const kingPosition = game([
    ["white king", "e1"], ["black king", "e3"],
  ]);
  assert.ok(!getLegalMoves(kingPosition, square("e1")).some(({ to }) => to === square("e3")));
});

test("promotion defaults to queen and supports the other legal choices", () => {
  let state = game([
    ["white king", "e1"], ["black king", "e8"], ["white pawn", "a7"],
  ]);
  state = move(state, "a7", "a8");
  assert.equal(state.board[square("a8")].type, "queen");

  state = game([
    ["white king", "e1"], ["black king", "e8"], ["white pawn", "a7"],
  ]);
  state = move(state, "a7", "a8", "knight");
  assert.equal(state.board[square("a8")].type, "knight");
});

test("checkmate and stalemate are distinguished", () => {
  const checkmate = game([
    ["white king", "f6"], ["white queen", "g7"], ["black king", "h8"],
  ], "black");
  assert.deepEqual(getGameStatus(checkmate), {
    current_score: { white: 9, black: 0 },
    leader: "white",
    near_to_win: "white",
    over: true,
    check: true,
    result: "white wins by checkmate",
    winner: "white",
    loser: "black",
  });

  const stalemate = game([
    ["white king", "f7"], ["white queen", "g6"], ["black king", "h8"],
  ], "black");
  assert.deepEqual(getGameStatus(stalemate), {
    current_score: { white: 9, black: 0 },
    leader: "white",
    near_to_win: "white",
    over: true,
    check: false,
    result: "Draw by stalemate",
    winner: null,
    loser: null,
  });
});

test("surrender awards the win to the opponent and rejects a leading player", () => {
  const evenPosition = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white rook", "a1"], ["black rook", "a8"],
  ]);
  const resigned = surrender(evenPosition);
  assert.equal(getGameStatus(resigned).result, "black wins by resignation");
  assert.equal(getGameStatus(resigned).loser, "white");
  assert.throws(() => surrender(resigned), /already over/);
  assert.throws(() => move(resigned, "e1", "e2"), /already over/);

  const blackToResign = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white queen", "a1"],
  ], "black");
  const whiteWins = surrender(blackToResign);
  assert.equal(getGameStatus(whiteWins).winner, "white");
  assert.equal(getGameStatus(whiteWins).loser, "black");

  const winningPosition = game([
    ["white king", "e1"], ["black king", "e8"],
    ["white queen", "a1"],
  ]);
  assert.equal(getGameStatus(winningPosition).near_to_win, "white");
  assert.throws(() => surrender(winningPosition), /cannot surrender/);
});
