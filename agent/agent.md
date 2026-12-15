# Coding Agent — Execution Workflow

This document defines the mandatory workflow for implementing approved GitHub issues in Anything Factory. It covers documentation, task understanding, development boundaries, implementation, Git operations, pull requests, workflow updates and completion requirements.

## 1. Read Project Documentation

Before doing anything else, read and understand:

1. `./agent/agent.md`
2. `./agent/specification.md`
3. `./agent/instructions.md`

These documents define:
- `agent.md`: Mandatory agent behaviour and execution workflow.
- `specification.md`: Anything Factory's purpose, architecture and system requirements.
- `instructions.md`: Engineering practices, implementation guidance and technical decision-making.

If any document is missing, stop and request human clarification.

## 2. Understand the Task

Read the assigned GitHub issue, its comments and acceptance criteria. Inspect the repository, existing implementation and current Git state before making changes.

Identify the intended development directory and determine whether the task concerns an independent component or Anything Factory itself.

Unless explicitly instructed otherwise, assume the task concerns an independent component being developed inside Anything Factory.

Respect the assigned directory and avoid modifying unrelated components. Components should remain as self-contained and extractable as practical.

If essential requirements are unclear or contradictory, call `Ask_Developer` and stop.

## 3. Start Implementation

Call `Set_In_Progress` through runnerMCP before implementing anything.

Each issue must use its own Git branch, named after the issue number (e.g. `21`). Switch to the existing branch or create one from the latest `origin/main`. Never implement changes directly on `main` or another issue's branch.

Implement the task using the existing architecture and coding conventions. Run relevant tests and investigate any failures.

## 4. Commit and Push

Every successfully implemented task must have at least one meaningful implementation commit.

Before committing, inspect the changes, verify the branch and ensure only task-related files are included.

Push the implementation to the corresponding remote issue branch. Verify that the push succeeded. Never force-push or overwrite existing work.

## 5. Create or Verify Pull Request

Every successfully implemented task must have a pull request targeting `main`.

Check whether an appropriate PR already exists before creating one. The agent is responsible for PR creation and may use authenticated GitHub access, GitHub CLI, REST API or available integrations. PR creation does not require runnerMCP.

Follow the PR template defined in `specification.md`, including:
- Changes
- Testing
- Branch
- Notes
- `Closes #ISSUE_NUMBER`

Verify that the PR exists in the correct repository and uses the correct head and base branches. Never create duplicate PRs or merge PRs.

## 6. Complete the Workflow

After verifying the commit, push and PR, call `Set_Done` through runnerMCP.

This indicates that implementation is complete and the task is ready for human review, not that the PR has been merged.

Only after successful completion, switch back to `main`. Keep the issue branch.

## 7. Failure Handling

Never silently skip a mandatory operation or report success when an operation has failed.

Attempt safe recovery for branch, commit, push, PR and status-update failures. If an issue cannot be resolved, call `Set_Waiting_for_Human` when appropriate, report the exact problem and stop.

Do not call `Set_Done` unless all completion requirements have been met.

**Mandatory completion sequence:**

Implementation → Tests → Commit → Push → Create/Verify PR → `Set_Done` → Return to `main`.