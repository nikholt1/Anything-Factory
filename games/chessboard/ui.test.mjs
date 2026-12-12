import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function createElement() {
  const listeners = new Map();
  const attributes = new Map();
  const classes = new Set();
  return {
    attributes,
    children: [],
    classList: { add: (name) => classes.add(name) },
    addEventListener: (type, listener) => listeners.set(type, listener),
    append(...children) {
      this.children.push(...children);
    },
    click() {
      listeners.get("click")?.();
    },
    replaceChildren(...children) {
      this.children = children;
    },
    setAttribute: (name, value) => attributes.set(name, value),
  };
}

test("scoreboard records checkmate wins and reset starts a new game", async (t) => {
  const elements = new Map([
    ["#board", createElement()],
    ["#status", createElement()],
    ["#reference", createElement()],
    ["#white-score", createElement()],
    ["#black-score", createElement()],
    ["#white-material-score", createElement()],
    ["#black-material-score", createElement()],
    ["#reset-game", createElement()],
    ["#surrender-game", createElement()],
  ]);
  const originalDocument = globalThis.document;
  const originalFetch = globalThis.fetch;
  globalThis.document = {
    createElement,
    querySelector: (selector) => elements.get(selector),
  };
  const pieces = await readFile(new URL("./initial_board/pieces.txt", import.meta.url), "utf8");
  globalThis.fetch = async () => ({ ok: true, status: 200, text: async () => pieces });
  t.after(() => {
    globalThis.document = originalDocument;
    globalThis.fetch = originalFetch;
  });

  await import(`./ui.mjs?test=${Date.now()}`);
  await new Promise(setImmediate);

  const board = elements.get("#board");
  const status = elements.get("#status");
  const whiteScore = elements.get("#white-score");
  const blackScore = elements.get("#black-score");
  const reset = elements.get("#reset-game");
  const surrenderButton = elements.get("#surrender-game");
  const clickSquare = (coordinate) => {
    const square = board.children.find((child) =>
      child.attributes.get("aria-label").startsWith(`${coordinate},`)
    );
    assert.ok(square, `expected a rendered square at ${coordinate}`);
    square.click();
  };
  const play = (from, to) => {
    clickSquare(from);
    clickSquare(to);
  };

  assert.equal(status.textContent, "White to move");
  assert.equal(reset.disabled, false);
  assert.equal(surrenderButton.disabled, false);
  assert.equal(elements.get("#white-material-score").textContent, "39");
  assert.equal(elements.get("#black-material-score").textContent, "39");
  play("e2", "e4");
  assert.equal(status.textContent, "Black to move");
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "0");
  reset.click();
  assert.equal(status.textContent, "White to move");

  play("e2", "e4");
  play("d7", "d5");
  play("e4", "d5");
  play("g8", "f6");
  assert.match(status.textContent, /White is ahead/);
  assert.equal(elements.get("#white-material-score").textContent, "39");
  assert.equal(elements.get("#black-material-score").textContent, "38");
  assert.equal(surrenderButton.disabled, true);

  reset.click();
  assert.equal(status.textContent, "White to move");
  surrenderButton.click();
  assert.equal(status.textContent, "black wins by resignation. white loses.");
  assert.equal(blackScore.textContent, "1");
  assert.equal(surrenderButton.disabled, true);

  reset.click();
  assert.equal(status.textContent, "White to move");
  assert.equal(blackScore.textContent, "1");

  play("f2", "f3");
  play("e7", "e5");
  play("g2", "g4");
  play("d8", "h4");
  assert.equal(status.textContent, "black wins by checkmate. white loses.");
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "2");

  reset.click();
  assert.equal(status.textContent, "White to move");
  assert.equal(board.children.filter((square) =>
    square.attributes.get("aria-label").includes(", ")
      && !square.attributes.get("aria-label").endsWith(", empty")
  ).length, 32);
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "2");
});
