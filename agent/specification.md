# Anything Factory — System Specification

## 1. Purpose

Anything Factory is an automated software development system designed to turn approved development tasks into implemented, tested and reviewable changes.

The system uses an AI coding agent to investigate a repository, understand the requested task, make implementation decisions, modify code, execute tests and prepare changes for human review.

The goal is to automate as much of the software development lifecycle as reasonably possible while maintaining:

- Human control over requirements and priorities.
- Consistent development practices.
- Traceable task execution.
- Reliable implementation and testing.
- Reviewable Git history.
- Pull requests for successful implementations.

Anything Factory should be extensible and capable of supporting different development tasks and projects without requiring the coding agent to be manually reconfigured for every individual task.

## 2. Core Concept

The system is built around a task-driven development workflow.

A task is supplied to the coding agent with relevant information, including:

- Task identifier.
- GitHub issue number.
- Repository.
- Issue title.
- Description.
- Comments and additional requirements.
- Priority.
- Relevant project context.

The agent uses this information together with the repository's documentation and existing implementation to determine how the task should be completed.

The assigned issue is the primary source of task-specific requirements.

The project documentation provides the broader system context.

## 3. System Components

Anything Factory consists of several cooperating components.

The exact implementation and responsibilities of each component must be verified against the current repository.

### 3.1 GitHub

GitHub acts as the source of truth for:

- Source code.
- Issues and requirements.
- Issue discussions and comments.
- Development branches.
- Commits.
- Pull requests.
- Human code review.

Tasks are associated with GitHub issues and must remain traceable to their corresponding issue.

### 3.2 GitHub Projects

GitHub Projects provides task organization and workflow visibility.

Tasks can have statuses and priorities that determine when and in which order they are processed.

The automation must respect the task's current status and only execute tasks that have been approved for implementation.

### 3.3 n8n

n8n coordinates the automation workflows.

Its responsibilities may include:

- Retrieving eligible tasks.
- Selecting tasks based on priority.
- Preparing task information.
- Starting agent executions.
- Handling communication between the agent and external services.
- Processing agent tool requests.
- Updating GitHub issue and project information.
- Detecting pull requests and updating workflow status.
- Handling timeouts and execution failures.

Business logic that belongs to the automation workflow should remain separate from the coding agent's implementation logic where practical.

### 3.4 Coding Agent

The coding agent is responsible for software development.

It must be capable of:

- Understanding the assigned task.
- Investigating the repository.
- Understanding existing architecture.
- Making technical decisions.
- Planning an implementation.
- Modifying source code.
- Executing tests.
- Diagnosing failures.
- Committing and pushing changes.
- Creating or verifying pull requests.

The agent must not assume that a task description contains every technical detail needed for implementation.

It is expected to investigate the repository and make reasonable engineering decisions.

### 3.5 Copilot CLI

The current implementation uses GitHub Copilot CLI as the coding agent runtime.

The runtime is responsible for executing the coding agent against the assigned repository and interacting with the available tools.

The specification describes the desired system behaviour rather than requiring the system to remain permanently tied to one particular AI model or runtime.

### 3.6 MCP and runnerMCP

MCP provides a tool interface between the coding agent and Anything Factory.

The agent uses available tools to interact with the automation system.

Examples of responsibilities include:

- Retrieving related task context.
- Updating task status.
- Reporting blockers.
- Requesting human assistance.
- Signalling task completion.

The agent must use the tools provided to it rather than attempting to bypass established workflow responsibilities.

Tool availability and exact argument schemas must be discovered from the active tool definitions.

### 3.7 Graph-Based Project Context

Anything Factory can use graph-based retrieval to provide the coding agent with additional project context.

This context may include:

- Parent issues.
- Related issues.
- Dependencies.
- Existing project decisions.
- Architectural relationships.
- Historical task information.

The purpose is to help the agent understand how a new implementation relates to the wider project.

Retrieved context is supplementary information. The current issue, repository implementation and authoritative project documentation remain important sources of truth.

## 4. Task Lifecycle

The intended development lifecycle is:

1. A task is created or refined.
2. The task is reviewed and approved.
3. The automation selects an eligible task.
4. The coding agent receives the task and its context.
5. The agent investigates and implements the task.
6. The agent executes relevant tests.
7. The agent commits and pushes the implementation.
8. The agent creates or verifies a pull request.
9. The task is marked ready for human review.
10. A human reviews the pull request and decides whether it should be merged.

The agent's successful completion does not mean that the implementation is automatically accepted or merged.

Human review remains the final quality and approval boundary.

## 5. Implementation Requirements

A successful implementation must:

- Satisfy the assigned issue's requirements.
- Respect the existing system architecture.
- Follow established repository conventions.
- Avoid unrelated modifications.
- Include appropriate tests where practical.
- Provide meaningful commit history.
- Be pushed to the correct issue branch.
- Have a verified pull request targeting the default integration branch.

A task must not be reported as successfully completed if the implementation or required GitHub operations have failed.

## 6. Architecture Principles

Anything Factory should follow these principles:

### Separation of responsibilities

Each component should have a clearly defined responsibility.

- n8n coordinates workflows.
- The coding agent makes development decisions and implements tasks.
- MCP exposes controlled interactions with the automation system.
- GitHub stores source code and development history.
- GitHub Projects provides task management.
- Graph retrieval provides additional project context.

Avoid unnecessary duplication of responsibilities.

### Extensibility

The system should be designed so that new tools, workflows, repositories and development capabilities can be introduced without requiring a complete redesign.

### Traceability

Every task execution should be traceable to its original issue.

The relationship between issues, branches, commits and pull requests should remain clear.

### Reliability

Operations that change task state or repository state must be verified.

The system should handle failures explicitly rather than silently continuing under incorrect assumptions.

### Human oversight

The system should automate implementation while preserving human control over requirements, review and merging.

### Maintainability

Prefer understandable and modular implementations over unnecessary complexity.

## 7. Scope and Boundaries

The coding agent is responsible for implementation and preparing changes for review.

The coding agent must not:

- Merge pull requests.
- Ignore task approval requirements.
- Modify unrelated repositories.
- Invent requirements that are not supported by the issue or project context.
- Treat a successful tool call as proof that an unrelated operation succeeded.
- Claim that tests or GitHub operations succeeded without verification.

The exact operational rules are defined in `agent.md`.

The engineering practices and decision-making rules are defined in `instructions.md`.

## 8. Source of Truth and Conflicts

When information differs, use the following principles:

1. Mandatory operational requirements in `agent.md` govern the agent's execution workflow.
2. The assigned GitHub issue and its relevant comments define the immediate task requirements.
3. This specification defines the broader purpose and intended behaviour of Anything Factory.
4. `instructions.md` defines implementation practices and engineering guidance.
5. The existing repository implementation is authoritative evidence of the current technical architecture, but existing code should not automatically be assumed to be correct.

If requirements cannot be reconciled, ask for human clarification instead of silently choosing an interpretation.
