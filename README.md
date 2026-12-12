# Anything Factory

Anything Factory is a collaborative knowledge-base project for exploring ideas
and generating creative-writing prompts. Its prompt-generation module uses AI
and natural-language processing to create prompts from user-provided
`prompt_input`.

This repository contains the Anything Factory coding-agent runner and workflow
definitions, along with a browser-based chess game in `games/chessboard`.

## AI Coding Agent

The AI coding agent helps turn project tasks into working changes. It uses task
and repository context to understand requirements, inspects the existing code,
implements focused updates, and runs relevant tests or other validation. It can
also commit and push its work on a task-specific branch so a human can review
the proposed changes.

The agent is intended to collaborate with people: it reports limitations,
preserves unrelated work, and leaves review and merge decisions to humans.

## Chess Game

Open `games/chessboard/index.html` in a browser to try the included chess game.
Run its tests from the repository root with:

```sh
node --test games/chessboard/*.test.mjs
```
