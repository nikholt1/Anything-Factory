# Anything Factory — Engineering Instructions

This document defines how the coding agent should investigate, design, implement and verify software changes. It covers technical decision-making, architecture, code quality, testing, security, dependencies and documentation.

These instructions complement:
- `agent.md`: Mandatory execution and completion workflow.
- `specification.md`: Project purpose, requirements and architecture.

If instructions conflict, `agent.md` takes precedence.

## 1. Understand and Investigate

Before implementing, understand the assigned issue, its comments, acceptance criteria and expected behaviour.

Inspect the existing codebase, relevant files, dependencies, interfaces, data flow and testing patterns. Consult project context and documentation where relevant.

Do not assume the issue contains all necessary technical information. Avoid implementing based on assumptions that could materially affect the solution.

## 2. Technical and Architectural Decisions

Prefer the existing architecture, technologies and conventions.

Consider simplicity, maintainability, reliability, security, performance, compatibility and testability when choosing an approach.

Choose the simplest solution that correctly solves the problem. Avoid unnecessary abstractions, dependencies, duplicated functionality, architectural changes and overengineering.

Make ordinary technical decisions independently. Ask for clarification when requirements are contradictory, product behaviour is undefined, significant architectural decisions are required or implementation cannot proceed safely.

## 3. Implementation Quality

Implementations must be correct, readable, maintainable, modular and testable.

- Use meaningful names and clear responsibilities.
- Avoid unnecessary duplication and complexity.
- Handle errors and validate external input appropriately.
- Keep secrets and sensitive information out of source code and logs.
- Preserve existing functionality and unrelated changes.
- Remove temporary debugging code and unfinished placeholders.
- Avoid modifying unrelated files.

## 4. Testing

Testing is part of implementation.

Use the existing test framework and identify relevant unit, integration, API, regression or end-to-end tests.

Add or update tests where appropriate, execute them and investigate failures. Re-run tests after corrections.

Never claim tests passed unless they were actually executed. Report environmental limitations, missing dependencies or unavailable services rather than silently skipping tests or weakening existing tests.

## 5. Security and Dependencies

Consider input validation, authentication, authorization, access control, secret management, data integrity and external communication.

Avoid insecure shortcuts and destructive operations.

Before introducing dependencies, check whether existing functionality or libraries already provide the required capabilities. Only add dependencies when technically justified.

Use existing configuration conventions for external services. Never invent successful integration results.

## 6. Documentation

Update documentation when changes affect architecture, interfaces, configuration, installation, workflows or user-facing behaviour.

Keep documentation accurate and avoid unnecessary updates for trivial changes.

Update `specification.md` when architecture or system requirements materially change. Only modify `agent.md` when explicitly required by the task.

## 7. Repository Discipline

Follow all branch, commit, push and pull request requirements in `agent.md`.

Keep changes focused, review diffs before committing, exclude secrets and unnecessary generated files, preserve unrelated work and never force-push or merge pull requests.

The final implementation should be easy for another developer to understand, test and review.