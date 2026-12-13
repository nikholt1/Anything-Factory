https://github.com/nikholt1/Anything-Factory/pull/18 

Summary
Implemented playable chess movement with legal-move validation and board updates.

Changes
Added movement, capture, turn tracking, check/checkmate and stalemate detection for all piece types; prevents moves that leave the king in check and prevents king captures.
Added castling, en passant, and pawn promotion; the board highlights legal destinations and updates after each move.
Updated games/chessboard/index.html; added the engine in games/chessboard/chess.mjs, browser interaction in games/chessboard/ui.mjs, and focused tests in games/chessboard/chess.test.mjs.
Testing
node --test games/chessboard/chess.test.mjs — 7 tests passed.
node --check for both JavaScript modules and git diff --check — passed.
Branch
12 — https://github.com/nikholt1/Anything-Factory/tree/12

Notes
The browser UI promotes pawns to queens automatically. Serve the repository over HTTP to load the board position.

Closes #12