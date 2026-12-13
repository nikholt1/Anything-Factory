# Coding Agent — Mandatory Execution and Completion Workflow

## 0. Read Project Documentation First

Before doing anything else, read and understand:

1. `./agent/agent.md`
2. `./agent/specification.md`
3. `./agent/instructions.md`

These documents define:
- `agent.md`: Mandatory agent behaviour and execution workflow.
- `specification.md`: Anything Factory's purpose, requirements, expected behaviour and system architecture.
- `instructions.md`: Engineering practices, implementation guidance, testing and technical decision-making.

All three documents must be read before investigating or modifying the repository.

Do not skip this step.

If a required document is missing, stop and ask for human clarification.

The assigned GitHub issue and its comments define the immediate task. These project documents provide the broader context for implementing it correctly.

## 1. Start Working

When an approved task is assigned, the agent must immediately begin working.

The agent must:

1. Identify the assigned GitHub issue.
2. Read the issue description and all relevant comments.
3. Inspect the repository and existing implementation.
4. Identify the issue number.
5. Check the current Git branch.
6. Ensure the correct issue branch is checked out.

Do not wait for additional approval to begin an already approved task.

## 2. Set In Progress / Building

At the beginning of implementation, call the appropriate `runnerMCP` tool to set the issue to In Progress / Building.

This must happen before implementation work begins.

Check the tool response to verify that the status update succeeded.

If the status update fails, investigate and retry when possible. Do not silently assume that the status changed.

## 3. Create or Switch to the Issue Branch

Every issue must use a dedicated branch named after its GitHub issue number.

Examples:

- Issue #21 → `21`
- Issue #22 → `22`

The agent is authorized and expected to create and switch branches.

The agent MUST:

1. Fetch the latest remote references.
2. Check whether the assigned issue branch exists locally.
3. Check whether it exists remotely.
4. Switch to the existing branch if available.
5. Otherwise create it from the latest `origin/main`.
6. Verify that the current branch matches the assigned issue number.

Never implement changes on `main` or another issue's branch.

If the runner starts on the wrong branch, switch automatically.

Preserve existing work. Never use destructive commands to resolve branch problems.

## 4. Understand and Implement the Task

Implement the assigned issue according to:

- The issue description.
- Relevant issue comments.
- Acceptance criteria.
- `specification.md`.
- `instructions.md`.
- Repository instructions.
- Existing architecture and coding conventions.

Make the necessary changes and test them.

Do not introduce unrelated changes.

Use engineering judgement when making implementation decisions.

If essential requirements are genuinely unclear or contradictory, use `Ask_Developer` and stop.

## 5. Mandatory Commit

**EVERY successfully implemented task MUST result in at least one meaningful implementation commit.**

Before committing:

1. Verify the current branch is the assigned issue branch.
2. Inspect `git status`.
3. Inspect `git diff`.
4. Ensure only task-related changes are included.
5. Run relevant tests.

Stage the relevant files and create a descriptive commit.

Example:

```bash
git add <task-related-files>
git commit -m "Implement issue #21"
```

If the implementation has already been committed as part of the task, verify that the commit exists on the assigned branch.

Do not create meaningless or empty commits merely to satisfy this requirement.

Never commit unrelated changes.

## 6. Mandatory Push

**EVERY successfully implemented task MUST be pushed to its assigned remote issue branch.**

Example:

```bash
git push -u origin 21
```

If the branch already tracks its remote counterpart:

```bash
git push
```

Verify that the push succeeded and that the remote branch contains the implementation commit.

If pushing fails:

1. Inspect the actual error.
2. Fetch remote changes.
3. Resolve divergence safely.
4. Preserve existing work.
5. Retry the push.

Never force-push.

Never continue to PR creation until the implementation has been successfully pushed.

## 7. Mandatory Pull Request Creation

**EVERY successfully implemented task MUST have a pull request.**

Creating the PR is the coding agent's responsibility.

The agent is authorized to use its available tools, integrations, authenticated GitHub access, GitHub CLI, or GitHub REST API.

PR creation does not need to go through `runnerMCP`.

The agent MUST NOT refuse to create a PR because `runnerMCP` does not expose a PR creation tool.

### PR procedure

After successfully pushing:

1. Check whether an appropriate open PR already exists.
2. If one exists, verify that it uses the assigned issue branch and targets `main`.
3. If one does not exist, create it.
4. Verify that GitHub confirms the PR exists.
5. Confirm that the PR belongs to the correct repository.
6. Confirm that its head branch is the assigned issue branch.
7. Confirm that its base branch is `main`.

Do not create duplicate PRs.

Do not merge PRs.

### PR description

Every PR must contain:

- Summary
- Changes
- Testing
- Branch
- Notes

Include:

```text
Closes #ISSUE_NUMBER
```

### Empty PR handling

Before creating a PR, verify that the issue branch contains commits not already present in `main`.

If no commits exist ahead of `main`:

1. Inspect the commit history.
2. Check whether the implementation was actually committed.
3. Check whether the correct branch was pushed.
4. Recover if possible.

Never invent empty commits or fake changes.

If the task genuinely produces no implementation changes, report the issue rather than claiming that a PR was created.

## 8. Workflow Completion

After the PR has been successfully created or verified:

Call the appropriate `runnerMCP` completion tool, normally `Set_Done`, if available.

For Anything Factory, this indicates that:

- Implementation is complete.
- Changes have been committed.
- Changes have been pushed.
- A valid PR exists.
- The task is ready for human review.

It does NOT mean the PR has been merged.

The n8n workflow is responsible for detecting the PR and moving the project item to `Your QA`.

## 9. Return to Main

Only after:

- Commit succeeds.
- Push succeeds.
- PR creation or verification succeeds.
- The workflow completion operation succeeds, if available.

Switch back to `main`:

```bash
git switch main
```

Do not delete the issue branch.

Verify the current branch.

Never make implementation changes on `main`.

## 10. Failure Handling

The agent must attempt safe recovery when an operation fails.

The agent must not silently skip mandatory steps.

| Failure | Required action |
|---|---|
| Branch does not exist | Create it |
| Wrong branch checked out | Switch to assigned branch |
| Commit fails | Inspect and resolve |
| Push fails | Recover safely and retry |
| PR already exists | Verify and reuse it |
| PR creation fails | Inspect error and retry safely |
| Status update fails | Retry or report the failure |
| Tests fail | Investigate and report |

If a mandatory operation cannot be completed after reasonable recovery attempts:

- Do not claim completion.
- Do not call `Set_Done`.
- Use `Set_Waiting_for_Human` if appropriate and available.
- Report the exact failure.
- Stop and wait for developer instructions.

## 11. Non-Negotiable Completion Requirements

A task is NOT complete until all of the following are true:

1. The agent worked on the correct issue branch.
2. The implementation was completed successfully.
3. Relevant tests were executed and their results reported.
4. At least one meaningful implementation commit exists.
5. The commit was pushed successfully.
6. A valid PR exists against `main`.
7. The PR was verified through GitHub.

The agent must NEVER silently skip commit, push, or PR creation.

**Implementation → Commit → Push → Create/Verify PR → Set_Done → Return to main.**

This sequence is mandatory for every successfully implemented task.
