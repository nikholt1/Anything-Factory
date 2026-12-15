# Anything Factory — System Specification

This document defines Anything Factory's purpose, architecture, components, responsibilities and expected behaviour. It describes the development environment, how its components interact and what constitutes a successful task execution.

## 1. Purpose

Anything Factory is an automated software development environment where a coding agent develops independent software components within a shared repository.

The purpose is to build applications, tools and features inside designated project folders while using Anything Factory's infrastructure, automation and development capabilities.

Each component should be developed so it can eventually be extracted from Anything Factory and operate independently.

For example, a chess game developed inside `./games/chessboard/` should contain everything necessary for the game to function independently of Anything Factory once extracted.

Anything Factory provides the development environment; it is not necessarily part of the final product.

## 2. Development Structure and Boundaries

Every task must specify or establish its intended development environment, typically a directory within the repository.

The coding agent must respect that boundary:

- Work within the assigned directory.
- Keep component-specific code, assets and dependencies together where practical.
- Avoid modifying unrelated components or directories.
- Reuse shared resources only when appropriate.
- Avoid introducing unnecessary dependencies on Anything Factory itself.

Components should maintain clear boundaries and remain as self-contained as reasonably possible.

The goal is to make individual components portable, reusable and independently executable.

## 3. System Architecture

Anything Factory consists of the following components:

- **GitHub:** Stores source code, issues, branches, commits and pull requests.
- **GitHub Projects:** Organises tasks, priorities and workflow statuses.
- **n8n:** Orchestrates automation and manages task execution.
- **Coding Agent:** Investigates, designs, implements and tests components.
- **Copilot CLI:** Provides the coding agent runtime.
- **MCP / runnerMCP:** Provides tools for communication with Anything Factory.
- **Graph Retrieval:** Provides additional context through relationships between issues, dependencies and project history.

These components provide the infrastructure for developing independent software projects.

## 4. Task Lifecycle

1. Tasks are created or refined as GitHub issues.
2. Tasks are reviewed and approved.
3. n8n selects eligible tasks.
4. The coding agent receives the issue and its assigned development directory.
5. The agent investigates, implements and tests the solution.
6. Changes are committed and pushed to an issue-specific branch.
7. A pull request is created or verified.
8. The task is marked ready for human review.
9. A human reviews and decides whether to merge.

## 5. Implementation Requirements

Every successful implementation must:
- Satisfy the assigned issue.
- Respect its designated development directory.
- Follow existing architecture and conventions.
- Maintain component independence where practical.
- Include relevant tests and reported results.
- Have a meaningful commit and verified push.
- Have a pull request targeting `main`.

All operations must be verified.

## 6. Pull Request Template

Every pull request must follow this structure:

**Changes**
- Describe implemented functionality and important files.

**Testing**
- List executed tests and results.

**Branch**
- Include the issue branch and GitHub URL.

**Notes**
- Include relevant limitations, decisions or usage instructions.

End with:

`Closes #ISSUE_NUMBER`

## 7. Architecture Principles and Boundaries

Anything Factory prioritises separation of responsibilities, component independence, portability, extensibility, traceability, reliability and human oversight.

The coding agent must not merge pull requests, bypass approval requirements or modify unrelated components.

Detailed execution requirements are defined in `agent.md`, while engineering practices are defined in `instructions.md`.