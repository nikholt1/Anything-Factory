import {
  createGame,
  getGameStatus,
  getLegalMoves,
  indexToSquare,
  makeMove,
  parsePositions,
} from "./chess.mjs";

const pieceSymbols = {
  "white rook": "♖",
  "white knight": "♘",
  "white bishop": "♗",
  "white queen": "♕",
  "white king": "♔",
  "white pawn": "♙",
  "black rook": "♜",
  "black knight": "♞",
  "black bishop": "♝",
  "black queen": "♛",
  "black king": "♚",
  "black pawn": "♟",
};
const files = "abcdefgh";
const board = document.querySelector("#board");
const status = document.querySelector("#status");
const reference = document.querySelector("#reference");
const whiteScore = document.querySelector("#white-score");
const blackScore = document.querySelector("#black-score");
const resetButton = document.querySelector("#reset-game");
let game;
let initialPositions;
let selectedSquare = null;
let selectedMoves = [];
const scores = { white: 0, black: 0 };

function renderScoreboard() {
  whiteScore.textContent = String(scores.white);
  blackScore.textContent = String(scores.black);
}

function renderBoard() {
  const legalTargets = new Set(selectedMoves.map(({ to }) => to));
  const gameStatus = getGameStatus(game);
  board.replaceChildren();

  for (let rank = 7; rank >= 0; rank--) {
    for (let fileIndex = 0; fileIndex < files.length; fileIndex++) {
      const index = rank * 8 + fileIndex;
      const coordinate = indexToSquare(index);
      const piece = game.board[index];
      const square = document.createElement("button");
      square.type = "button";
      square.className = `square${(fileIndex + rank + 1) % 2 === 1 ? " dark" : ""}`;
      if (index === selectedSquare) {
        square.classList.add("selected");
      }
      if (legalTargets.has(index)) {
        const isCapture = Boolean(piece)
          || (game.board[selectedSquare]?.type === "pawn" && index === game.enPassantTarget);
        square.classList.add(isCapture ? "legal-capture" : "legal-move");
      }
      square.setAttribute(
        "aria-label",
        piece ? `${coordinate}, ${piece.color} ${piece.type}` : `${coordinate}, empty`,
      );
      square.setAttribute("aria-pressed", String(index === selectedSquare));

      if (fileIndex === 0 || rank === 0) {
        const label = document.createElement("span");
        label.className = "coordinate";
        label.setAttribute("aria-hidden", "true");
        label.textContent = fileIndex === 0 && rank === 0
          ? `${files[fileIndex]}${rank + 1}`
          : fileIndex === 0 ? rank + 1 : files[fileIndex];
        square.append(label);
      }

      if (piece) {
        const symbol = document.createElement("span");
        symbol.className = `piece ${piece.color}`;
        symbol.setAttribute("aria-hidden", "true");
        symbol.textContent = pieceSymbols[`${piece.color} ${piece.type}`];
        square.append(symbol);
      }

      square.addEventListener("click", () => selectSquare(index));
      board.append(square);
    }
  }

  if (gameStatus.over) {
    status.textContent = gameStatus.result;
  } else {
    const side = `${game.turn[0].toUpperCase()}${game.turn.slice(1)}`;
    status.textContent = `${side} to move${gameStatus.check ? " — check" : ""}`;
  }
  renderScoreboard();
}

function selectSquare(index) {
  if (getGameStatus(game).over) {
    return;
  }

  if (selectedSquare !== null && selectedMoves.some((move) => move.to === index)) {
    const movedPiece = game.board[selectedSquare];
    const destinationRank = Math.floor(index / 8);
    const willPromote = movedPiece.type === "pawn" && (destinationRank === 0 || destinationRank === 7);
    game = makeMove(game, { from: selectedSquare, to: index });
    selectedSquare = null;
    selectedMoves = [];
    const gameStatus = getGameStatus(game);
    if (gameStatus.over && gameStatus.check) {
      scores[game.turn === "white" ? "black" : "white"]++;
    }
    renderBoard();
    if (willPromote && !gameStatus.over) {
      status.textContent += " — pawn promoted to queen.";
    }
    return;
  }

  const piece = game.board[index];
  if (piece?.color === game.turn) {
    selectedSquare = index;
    selectedMoves = getLegalMoves(game, index);
  } else {
    selectedSquare = null;
    selectedMoves = [];
  }
  renderBoard();
}

resetButton.addEventListener("click", () => {
  if (!initialPositions) {
    return;
  }
  game = createGame(initialPositions);
  selectedSquare = null;
  selectedMoves = [];
  renderBoard();
});

fetch("./initial_board/pieces.txt")
  .then((response) => {
    if (!response.ok) {
      throw new Error(`Could not load pieces.txt (${response.status}).`);
    }
    return response.text();
  })
  .then((text) => {
    initialPositions = parsePositions(text);
    game = createGame(initialPositions);
    resetButton.disabled = false;
    renderBoard();
  })
  .catch((error) => {
    board.hidden = true;
    reference.open = true;
    status.textContent = `Unable to render pieces.txt; showing the reference image instead. ${error.message}`;
  });
