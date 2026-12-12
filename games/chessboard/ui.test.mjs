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
    ["#reset-game", createElement()],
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
  play("e2", "e4");
  assert.equal(status.textContent, "Black to move");
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "0");
  reset.click();
  assert.equal(status.textContent, "White to move");

  play("f2", "f3");
  play("e7", "e5");
  play("g2", "g4");
  play("d8", "h4");
  assert.equal(status.textContent, "black wins by checkmate");
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "1");

  reset.click();
  assert.equal(status.textContent, "White to move");
  assert.equal(board.children.filter((square) =>
    square.attributes.get("aria-label").includes(", ")
      && !square.attributes.get("aria-label").endsWith(", empty")
  ).length, 32);
  assert.equal(whiteScore.textContent, "0");
  assert.equal(blackScore.textContent, "1");
});

test("responsive theme preserves a square board and adapts the game panel", async () => {
  const html = await readFile(new URL("./index.html", import.meta.url), "utf8");

  assert.match(html, /name="viewport"/);
  assert.match(html, /\.board\s*\{[^}]*aspect-ratio:\s*1;/s);
  assert.match(html, /\.game-layout\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/s);
  assert.match(html, /@media\s*\(min-width:\s*58rem\)/);
  assert.match(
    html,
    /grid-template-columns:\s*minmax\(0,\s*1\.35fr\)\s+minmax\(16rem,\s*0\.65fr\)/,
  );
  assert.match(html, /overflow-wrap:\s*anywhere/);
});
