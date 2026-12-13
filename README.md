# Anything Factory

Anything Factory is a collaborative knowledge-base project for exploring ideas
and generating creative-writing prompts from knowledge contributed by a
community. Its longer-term concept includes using natural-language processing
and language-model services to work with that knowledge.

## Table of Contents

- [Project history, goals, and current status](#project-history-goals-and-current-status)
- [Repository structure](#repository-structure)
- [Contributing](#contributing)
- [Code of conduct](#code-of-conduct)
- [Human Reviewer Guide](#human-reviewer-guide)
- [Chess game](#chess-game)
- [MIT License](#mit-license)

## Project history, goals, and current status

The project began with the idea of making community-contributed knowledge
useful for creative exploration and AI-assisted prompt generation. The
repository has grown to include coding-agent tooling and a browser-based chess
game alongside that original concept. It remains a work in progress: the
knowledge-base and language-model integrations are not implemented in the
tracked application code yet.

## Repository structure

| Path | Contents |
| --- | --- |
| `agent/agent.md` | Coding-agent workflow, development, testing, and pull-request instructions |
| `games/chessboard/` | Browser chess game, implementation, assets, and tests |
| `workflows/` | n8n workflow definitions for the project agent and task automation |
| `Development_Images/` | Screenshots used as project references |
| `runner.py`, `runner_state.json` | Agent runner and its state/configuration |

## Contributing

Keep changes focused, follow the repository's [development and testing
instructions](agent/agent.md), and run the relevant checks before proposing a
change. Contributions should be submitted as pull requests.

There is no standalone contribution guide in this repository yet; the linked
agent instructions describe the available development workflow. Browse
[open issues](https://github.com/nikholt1/Anything-Factory/issues) to find or
discuss work. See the [Human Reviewer Guide](#human-reviewer-guide) before
reviewing a proposed change.

## Code of conduct

Be respectful and constructive when collaborating. This repository does not
currently have a project-specific code-of-conduct document; contributors are
expected to follow [GitHub's Community Guidelines](https://docs.github.com/en/site-policy/github-terms/github-community-guidelines).

## Human Reviewer Guide

All proposed changes should be reviewed by a person before they are merged.
Reviewers should check that the change addresses its stated goal, inspect the
diff for unrelated edits, and confirm that relevant tests and documentation are
included. The [agent pull-request workflow](agent/agent.md#8-pull-request-creation)
describes how changes are prepared for review. Review and merge decisions remain
with the human reviewers.

## Chess game

Open `games/chessboard/index.html` in a browser to try the included game. Run
its tests from the repository root with:

```sh
node --test games/chessboard/*.test.mjs
```

## MIT License

Copyright (c) 2026 Anything Factory contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
