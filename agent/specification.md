# Anything Factory — System Specification

This document defines Anything Factory's purpose, architecture, components, responsibilities and expected behaviour. It describes what the system does, how its components interact and what constitutes a successful task execution.

## 1. Purpose

Anything Factory is an automated software development system that turns approved GitHub issues into implemented, tested and reviewable code changes.

Its objective is to automate software development while maintaining human control over requirements, priorities, code review and merging.

## 2. System Architecture

Anything Factory consists of the following components:

- **GitHub:** Stores source code, issues, branches, commits and pull requests.
- **GitHub Projects:** Organises tasks, priorities and workflow statuses.
- **n8n:** Orchestrates automation, selects tasks, starts agent executions and manages workflow transitions.
- **Coding Agent:** Investigates repositories, makes technical decisions, implements changes and executes tests.
- **Copilot CLI:** Provides the runtime for executing the coding agent.
- **MCP / runnerMCP:** Provides tools for retrieving project context, updating task statuses and communicating with Anything Factory.
- **Graph Retrieval:** Provides additional context through relationships between issues, dependencies and historical project information.

Each component should maintain its own responsibilities and communicate through established interfaces.

## 3. Task Lifecycle

The intended workflow is:

1. Tasks are created or refined as GitHub issues.
2. Tasks are reviewed and approved.
3. n8n selects eligible tasks according to priority.
4. The coding agent receives the issue and relevant project context.
5. The agent investigates, implements and tests the solution.
6. Changes are committed and pushed to an issue-specific branch.
7. A pull request is created or verified.
8. The task is marked ready for human review.
9. A human reviews and decides whether to merge the pull request.

Successful implementation does not imply automatic acceptance or merging.

## 4. Implementation Requirements

Every successfully implemented task must:
- Satisfy the assigned issue's requirements.
- Respect existing architecture and repository conventions.
- Include relevant tests and reported test results.
- Have a meaningful implementation commit.
- Be pushed to the correct issue branch.
- Have a verified pull request targeting `main`.

All operations must be verified. Failed operations must not be reported as successful.

## 5. Pull Request Template

Every pull request must follow this structure:

**Changes**
- Describe the implemented functionality.
- Identify important modified or added files.

**Testing**
- List executed tests and their results.
- Report relevant verification commands.

**Branch**
- Include the issue branch and its GitHub URL.

**Notes**
- Include relevant limitations, implementation decisions or usage instructions.

End every pull request with:

`Closes #ISSUE_NUMBER`

The description must accurately reflect the actual implementation and executed tests.

## 6. Architecture Principles and Boundaries

Anything Factory should prioritise:

- **Separation of responsibilities:** Components have clearly defined roles.
- **Extensibility:** New tools, workflows and repositories can be introduced.
- **Traceability:** Issues, branches, commits and pull requests remain connected.
- **Reliability:** Failures are handled explicitly and operations are verified.
- **Human oversight:** Requirements, review and merging remain under human control.

The coding agent must not merge pull requests, bypass approval requirements or modify unrelated repositories.

Detailed execution requirements are defined in `agent.md`, while engineering practices are defined in `instructions.md`.