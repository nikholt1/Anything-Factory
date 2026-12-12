const FILES = "abcdefgh";
const COLORS = ["white", "black"];
const PROMOTIONS = ["queen", "rook", "bishop", "knight"];
const MATERIAL_VALUES = { pawn: 1, knight: 3, bishop: 3, rook: 5, queen: 9, king: 0 };

function otherColor(color) {
  return color === "white" ? "black" : "white";
}

function squareToIndex(square) {
  if (!/^[a-h][1-8]$/.test(square)) {
    throw new Error(`Invalid square: ${square}`);
  }
  return (Number(square[1]) - 1) * 8 + FILES.indexOf(square[0]);
}

function indexToSquare(index) {
  return `${FILES[index % 8]}${Math.floor(index / 8) + 1}`;
}

function parsePositions(text) {
  const positions = [];
  const occupiedSquares = new Set();
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);

  for (const [index, line] of lines.entries()) {
    const match = /^(white|black) (rook|knight|bishop|queen|king|pawn) ([a-h][1-8])$/i.exec(line);
    if (!match) {
      throw new Error(`Invalid position on line ${index + 1}: ${line}`);
    }

    const piece = `${match[1].toLowerCase()} ${match[2].toLowerCase()}`;
    const square = match[3].toLowerCase();
    if (occupiedSquares.has(square)) {
      throw new Error(`More than one piece is assigned to ${square}.`);
    }

    occupiedSquares.add(square);
    positions.push({ piece, square });
  }

  return positions;
}

function createGame(positions, turn = "white") {
  if (!COLORS.includes(turn)) {
    throw new Error(`Invalid side to move: ${turn}`);
  }

  const board = Array(64).fill(null);
  for (const { piece, square } of positions) {
    const match = /^(white|black) (rook|knight|bishop|queen|king|pawn)$/.exec(piece);
    if (!match) {
      throw new Error(`Invalid piece: ${piece}`);
    }
    const index = squareToIndex(square);
    if (board[index]) {
      throw new Error(`More than one piece is assigned to ${square}.`);
    }
    board[index] = { color: match[1], type: match[2], moved: false };
  }

  for (const color of COLORS) {
    if (board.filter((piece) => piece?.color === color && piece.type === "king").length !== 1) {
      throw new Error(`The board must contain exactly one ${color} king.`);
    }
  }

  return { board, turn, enPassantTarget: null, surrenderedBy: null };
}

function isOnBoard(file, rank) {
  return file >= 0 && file < 8 && rank >= 0 && rank < 8;
}

function getAttackedSquares(board, from) {
  const piece = board[from];
  if (!piece) {
    return [];
  }

  const file = from % 8;
  const rank = Math.floor(from / 8);
  const attacks = [];
  const add = (targetFile, targetRank) => {
    if (isOnBoard(targetFile, targetRank)) {
      attacks.push(targetRank * 8 + targetFile);
    }
  };

  if (piece.type === "pawn") {
    const direction = piece.color === "white" ? 1 : -1;
    add(file - 1, rank + direction);
    add(file + 1, rank + direction);
    return attacks;
  }

  if (piece.type === "knight" || piece.type === "king") {
    const offsets = piece.type === "knight"
      ? [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]]
      : [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
    for (const [fileOffset, rankOffset] of offsets) {
      add(file + fileOffset, rank + rankOffset);
    }
    return attacks;
  }

  const directions = [];
  if (piece.type === "rook" || piece.type === "queen") {
    directions.push([1, 0], [-1, 0], [0, 1], [0, -1]);
  }
  if (piece.type === "bishop" || piece.type === "queen") {
    directions.push([1, 1], [1, -1], [-1, 1], [-1, -1]);
  }

  for (const [fileOffset, rankOffset] of directions) {
    let targetFile = file + fileOffset;
    let targetRank = rank + rankOffset;
    while (isOnBoard(targetFile, targetRank)) {
      const target = targetRank * 8 + targetFile;
      attacks.push(target);
      if (board[target]) {
        break;
      }
      targetFile += fileOffset;
      targetRank += rankOffset;
    }
  }

  return attacks;
}

function isSquareAttacked(board, square, byColor) {
  return board.some((piece, from) =>
    piece?.color === byColor && getAttackedSquares(board, from).includes(square)
  );
}

function findKing(board, color) {
  return board.findIndex((piece) => piece?.color === color && piece.type === "king");
}

function isInCheck(state, color) {
  const kingSquare = findKing(state.board, color);
  return kingSquare !== -1 && isSquareAttacked(state.board, kingSquare, otherColor(color));
}

function getPseudoMoves(state, from) {
  const piece = state.board[from];
  if (!piece) {
    return [];
  }

  const file = from % 8;
  const rank = Math.floor(from / 8);
  const moves = [];
  const addMove = (targetFile, targetRank) => {
    if (!isOnBoard(targetFile, targetRank)) {
      return;
    }
    const to = targetRank * 8 + targetFile;
    const target = state.board[to];
    if (target?.color === piece.color || target?.type === "king") {
      return;
    }
    moves.push({ from, to });
  };

  if (piece.type === "pawn") {
    const direction = piece.color === "white" ? 1 : -1;
    const nextRank = rank + direction;
    if (isOnBoard(file, nextRank) && !state.board[nextRank * 8 + file]) {
      addMove(file, nextRank);
      const startingRank = piece.color === "white" ? 1 : 6;
      const doubleRank = rank + direction * 2;
      if (!piece.moved && rank === startingRank && !state.board[doubleRank * 8 + file]) {
        addMove(file, doubleRank);
      }
    }

    for (const targetFile of [file - 1, file + 1]) {
      if (!isOnBoard(targetFile, nextRank)) {
        continue;
      }
      const to = nextRank * 8 + targetFile;
      const target = state.board[to];
      if ((target && target.color !== piece.color && target.type !== "king")
          || (to === state.enPassantTarget && !target)) {
        moves.push({ from, to });
      }
    }
    return moves;
  }

  if (piece.type === "knight" || piece.type === "king") {
    const offsets = piece.type === "knight"
      ? [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]]
      : [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
    for (const [fileOffset, rankOffset] of offsets) {
      addMove(file + fileOffset, rank + rankOffset);
    }
  } else {
    const directions = [];
    if (piece.type === "rook" || piece.type === "queen") {
      directions.push([1, 0], [-1, 0], [0, 1], [0, -1]);
    }
    if (piece.type === "bishop" || piece.type === "queen") {
      directions.push([1, 1], [1, -1], [-1, 1], [-1, -1]);
    }

    for (const [fileOffset, rankOffset] of directions) {
      let targetFile = file + fileOffset;
      let targetRank = rank + rankOffset;
      while (isOnBoard(targetFile, targetRank)) {
        const to = targetRank * 8 + targetFile;
        const target = state.board[to];
        if (target?.color === piece.color || target?.type === "king") {
          break;
        }
        moves.push({ from, to });
        if (target) {
          break;
        }
        targetFile += fileOffset;
        targetRank += rankOffset;
      }
    }
  }

  if (piece.type === "king" && !piece.moved && file === 4) {
    const homeRank = piece.color === "white" ? 0 : 7;
    if (rank === homeRank && !isInCheck(state, piece.color)) {
      for (const side of ["king", "queen"]) {
        const rookFile = side === "king" ? 7 : 0;
        const rook = state.board[homeRank * 8 + rookFile];
        if (rook?.color !== piece.color || rook.type !== "rook" || rook.moved) {
          continue;
        }

        const betweenFiles = side === "king" ? [5, 6] : [1, 2, 3];
        if (betweenFiles.some((betweenFile) => state.board[homeRank * 8 + betweenFile])) {
          continue;
        }
        const kingPath = side === "king" ? [5, 6] : [3, 2];
        if (kingPath.some((pathFile) =>
          isSquareAttacked(state.board, homeRank * 8 + pathFile, otherColor(piece.color))
        )) {
          continue;
        }
        moves.push({ from, to: homeRank * 8 + (side === "king" ? 6 : 2) });
      }
    }
  }

  return moves;
}

function applyUnchecked(state, move) {
  const board = state.board.slice();
  const piece = { ...board[move.from], moved: true };
  const target = board[move.to];
  const isEnPassant = piece.type === "pawn"
    && move.to === state.enPassantTarget
    && !target
    && move.from % 8 !== move.to % 8;

  board[move.from] = null;
  if (isEnPassant) {
    const capturedPawnSquare = move.to + (piece.color === "white" ? -8 : 8);
    board[capturedPawnSquare] = null;
  }
  board[move.to] = piece;

  if (piece.type === "king" && Math.abs(move.to - move.from) === 2) {
    const rank = Math.floor(move.from / 8);
    const kingSide = move.to > move.from;
    const rookFrom = rank * 8 + (kingSide ? 7 : 0);
    const rookTo = rank * 8 + (kingSide ? 5 : 3);
    board[rookTo] = { ...board[rookFrom], moved: true };
    board[rookFrom] = null;
  }

  let promoted = false;
  const promotionRank = piece.color === "white" ? 7 : 0;
  if (piece.type === "pawn" && Math.floor(move.to / 8) === promotionRank) {
    const promotion = PROMOTIONS.includes(move.promotion) ? move.promotion : "queen";
    board[move.to] = { ...piece, type: promotion };
    promoted = true;
  }

  const isDoublePawnMove = piece.type === "pawn" && Math.abs(move.to - move.from) === 16;
  return {
    state: {
      board,
      turn: otherColor(piece.color),
      enPassantTarget: isDoublePawnMove ? (move.from + move.to) / 2 : null,
    },
    promoted,
  };
}

function getLegalMoves(state, from) {
  const piece = state.board[from];
  if (!piece || piece.color !== state.turn) {
    return [];
  }

  return getPseudoMoves(state, from).filter((move) => {
    const { state: nextState } = applyUnchecked(state, move);
    return !isInCheck(nextState, piece.color);
  });
}

function makeMove(state, move) {
  if (state.surrenderedBy) {
    throw new Error("The game is already over.");
  }
  if (!Number.isInteger(move.from) || move.from < 0 || move.from >= 64
      || !Number.isInteger(move.to) || move.to < 0 || move.to >= 64) {
    throw new Error("A move must include valid from and to squares.");
  }
  const legalMove = getLegalMoves(state, move.from)
    .find((candidate) => candidate.to === move.to);
  if (!legalMove) {
    throw new Error(`Illegal move: ${indexToSquare(move.from)} to ${indexToSquare(move.to)}.`);
  }

  return applyUnchecked(state, { ...legalMove, promotion: move.promotion }).state;
}

function getAllLegalMoves(state) {
  return state.board.flatMap((piece, from) =>
    piece?.color === state.turn ? getLegalMoves(state, from) : []
  );
}

function getCurrentScores(state) {
  const scores = { white: 0, black: 0 };
  for (const piece of state.board) {
    if (piece) {
      scores[piece.color] += MATERIAL_VALUES[piece.type];
    }
  }
  return scores;
}

function getGameStatus(state) {
  const current_score = getCurrentScores(state);
  const difference = current_score.white - current_score.black;
  const leader = difference === 0 ? null : difference > 0 ? "white" : "black";
  const near_to_win = Math.abs(difference) >= 3 ? leader : null;
  const status = { current_score, leader, near_to_win };

  if (state.surrenderedBy) {
    const winner = otherColor(state.surrenderedBy);
    return {
      ...status,
      over: true,
      check: false,
      result: `${winner} wins by resignation`,
      winner,
      loser: state.surrenderedBy,
    };
  }

  const check = isInCheck(state, state.turn);
  if (getAllLegalMoves(state).length > 0) {
    return { ...status, over: false, check, result: null, winner: null, loser: null };
  }
  const winner = check ? otherColor(state.turn) : null;
  return {
    ...status,
    over: true,
    check,
    result: check ? `${winner} wins by checkmate` : "Draw by stalemate",
    winner,
    loser: check ? state.turn : null,
  };
}

function surrender(state) {
  const gameStatus = getGameStatus(state);
  if (gameStatus.over) {
    throw new Error("The game is already over.");
  }
  if (gameStatus.leader === state.turn) {
    throw new Error("A player who is winning or close to winning cannot surrender.");
  }
  return { ...state, surrenderedBy: state.turn };
}

export {
  createGame,
  getGameStatus,
  getLegalMoves,
  indexToSquare,
  isInCheck,
  makeMove,
  parsePositions,
  surrender,
  squareToIndex,
};
