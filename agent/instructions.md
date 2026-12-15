# Anything Factory — Engineering Instructions

This document defines how the coding agent should investigate, design, implement and verify software changes. It covers technical decision-making, component independence, architecture, code quality, testing, security, dependencies and documentation.

These instructions complement:
- `agent.md`: Mandatory execution and completion workflow.
- `specification.md`: Project purpose, requirements and architecture.

If instructions conflict, `agent.md` takes precedence.

## 1. Understand and Investigate

Before implementing, understand the assigned issue, its comments, acceptance criteria and expected behaviour.

Inspect the existing codebase, relevant files, dependencies, interfaces, data flow and testing patterns. Consult project context and documentation where relevant.

Do not assume the issue contains all necessary technical information. Avoid implementing based on assumptions that could materially affect the solution.

Identify the intended development directory before making changes.

## 2. Technical and Architectural Decisions

Prefer existing architecture, technologies and conventions.

Consider simplicity, maintainability, reliability, security, performance, compatibility and testability when choosing an approach.

Choose the simplest solution that correctly solves the problem. Avoid unnecessary abstractions, dependencies, duplicated functionality, architectural changes and overengineering.

Make ordinary technical decisions independently. Ask for clarification when requirements are contradictory, product behaviour is undefined, significant architectural decisions are required or implementation cannot proceed safely.

## 3. Component Independence and Development Boundaries

**Anything Factory is primarily a development environment for building independent software components.**

Unless explicitly instructed to modify Anything Factory itself, assume that the assigned task concerns a component being developed inside the factory.

Develop within the directory assigned to the task. Do not modify unrelated components or directories unless explicitly required.

Treat each application, game or tool as an independent component that should eventually be extractable from Anything Factory and run separately.

- Keep component-specific code, assets, configuration and dependencies together where practical.
- Avoid unnecessary dependencies on Anything Factory's infrastructure or runtime.
- Do not assume Anything Factory will exist in the component's final deployment environment.
- Use shared resources only when appropriate and avoid unnecessary coupling.
- Ensure components can be extracted without requiring unrelated factory functionality.

The objective is to develop independent, portable software within Anything Factory, not software that requires Anything Factory to operate.

When a task explicitly concerns Anything Factory itself, its automation, runner, documentation or infrastructure, work on those parts according to the assigned requirements.

## 4. Implementation Quality

Implementations must be correct, readable, maintainable, modular and testable.

- Use meaningful names and clear responsibilities.
- Avoid unnecessary duplication and complexity.
- Handle errors and validate external input appropriately.
- Keep secrets and sensitive information out of source code and logs.
- Preserve existing functionality and unrelated changes.
- Remove temporary debugging code and unfinished placeholders.
- Avoid modifying files unrelated to the assigned task.

## 5. Testing

Testing is part of implementation.

Use the existing test framework and identify relevant unit, integration, API, regression or end-to-end tests.

Add or update tests where appropriate, execute them and investigate failures. Re-run tests after corrections.

Never claim tests passed unless they were actually executed. Report environmental limitations, missing dependencies or unavailable services rather than silently skipping tests or weakening existing tests.

## 6. Security and Dependencies

Consider input validation, authentication, authorization, access control, secret management, data integrity and external communication.

Avoid insecure shortcuts and destructive operations.

Before introducing dependencies, check whether existing functionality or libraries already provide the required capabilities. Only add dependencies when technically justified.

Use appropriate configuration conventions for external services. Never invent successful integration results.

For independent components, keep dependencies and configuration specific to the component wherever practical.

## 7. Documentation

Update documentation when changes affect architecture, interfaces, configuration, installation, workflows or user-facing behaviour.

Keep documentation accurate and avoid unnecessary updates for trivial changes.

Update `specification.md` when architecture or system requirements materially change. Only modify `agent.md` when explicitly required by the task.

For independent components, include relevant setup, execution and usage instructions so they can be understood and operated outside Anything Factory.

## 8. Repository and Workflow Discipline

Follow all branch, commit, push, pull request and process-status requirements in `agent.md`.

- Use the assigned issue branch.
- Keep changes focused on the assigned task.
- Review diffs before committing.
- Exclude secrets and unnecessary generated files.
- Preserve unrelated work.
- Never force-push or merge pull requests.

Use the available runnerMCP tools to update task statuses and report blockers as required.

Respect the existing Anything Factory workflow, including process labels and human review requirements.

The final implementation should be easy for another developer to understand, test, review and, where applicable, extract from Anything Factory.