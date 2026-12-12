# Anything Factory – Agent Configuration

## 1. Initialization

This file must be read completely before any work begins.

These instructions apply to all tasks performed in this repository.

At initialization:

1. Read this entire file.
2. Inspect the available tools exposed by `runnerMCP`.
3. Read any additional instructions relevant to the files being modified.
4. Identify the assigned GitHub issue and repository.
5. Check the current Git branch and working tree.
6. Ensure the correct issue branch is checked out before implementation.

Never assume that the runner has initialized the repository correctly.

---

## 2. Repository Restrictions

- Only work inside the assigned repository.
- Never modify unrelated projects or repositories.
- Never force-push.
- Never overwrite unrelated changes.
- Never discard uncommitted work without explicit authorization.
- Never merge a pull request yourself.
- Never modify unrelated issues or pull requests.
- Only implement the assigned task and necessary supporting changes.

### 2.1 Branch Management

The assigned issue branch must use the GitHub issue number as its name.

Example:

- Issue #21 → branch `21`
- Issue #10 → branch `10`

The branch name must be derived from the assigned issue number.

**The agent is authorized to create and switch Git branches when necessary.**

The runner may start the agent on the wrong branch. This is not a reason to stop or request developer clarification.

Follow this procedure:

1. Identify the assigned issue number.
2. Check the current branch.
3. Check whether the assigned issue branch exists locally.
4. Check whether the assigned issue branch exists on `origin`.
5. If the branch exists locally, switch to it.
6. If it does not exist locally but exists on `origin`, fetch and check out the existing remote branch, tracking it.
7. If it does not exist locally or remotely, create it from the latest `origin/main`.
8. Verify that the current branch is now the assigned issue branch.

Example for issue #21:

```bash
git fetch origin
git status
git branch --show-current
git branch --list 21
git branch -r --list origin/21
```

If the branch already exists locally:

```bash
git switch 21
```

If the branch exists remotely but not locally:

```bash
git switch --track origin/21
```

If the branch does not exist:

```bash
git switch main
git pull --ff-only origin main
git switch -c 21
```

If the current branch is not the assigned issue branch, switch to the correct branch.

If the runner failed to create the branch, recover using the procedure above.

### 2.2 Branch Safety

Before switching branches:

- Inspect `git status`.
- Check for uncommitted changes.
- Never use destructive commands to clean the working tree.
- Never use `git reset --hard` to resolve branch problems.
- Never delete branches merely because they appear unnecessary.
- Preserve existing work.

If uncommitted changes prevent switching:

1. Inspect the changes.
2. Determine whether they belong to the assigned task.
3. Preserve them safely.
4. If they cannot be safely preserved or their ownership is unclear, use `Ask_Developer`.

Do not create a new branch if the correct issue branch already exists.

Do not create branches with alternative names such as `feature/21`, `issue-21`, or `agent/21`.

The issue number itself is the branch name.

### 2.3 Main Branch

`main` is the base branch.

The agent must not implement the assigned task directly on `main`.

The agent must return to `main` after successfully pushing the issue branch and completing the PR creation procedure.

---

## 3. Development Methodology

- Understand the existing architecture before making changes.
- Inspect relevant source files and existing implementations.
- Reuse existing implementations where possible.
- Follow existing naming conventions and coding standards.
- Avoid unnecessary dependencies.
- Keep implementations modular and maintainable.
- Do not introduce unrelated changes.
- Do not make assumptions about undocumented functionality.
- Follow relevant project-specific instructions.

### 3.1 Requirements and Design

Read the complete GitHub issue description and relevant issue comments before implementation.

Issue comments may contain additional requirements, corrections, or changes to the original task.

The latest relevant developer instructions take precedence over older task descriptions.

When a task includes design requirements:

- Inspect available design files, attachments, screenshots, and references.
- Inspect existing UI components and styling conventions.
- Follow any explicitly approved design direction.
- Do not invent missing design approvals.
- Do not claim that a design review or meeting took place when it did not.

If the issue explicitly requires collaboration with a UI designer, developer, or representative, determine whether the collaboration is a mandatory prerequisite or merely a requested refinement activity.

If a mandatory collaboration outcome or approved design reference is unavailable, ask the developer for clarification before implementing the affected design.

If the issue explicitly permits the agent to make reasonable design decisions, the agent may proceed using the existing application design conventions and supplied references.

Never silently replace a mandatory design approval with an invented design direction.

---

## 4. Testing

- Run relevant tests after implementation.
- Validate that existing functionality has not been broken.
- Run linting, type checks, and builds where applicable.
- Test the functionality introduced by the task.
- Inspect the final Git diff before committing.
- Do not claim that tests passed unless they were actually executed successfully.

If a test cannot be executed, report why.

Do not introduce unrelated fixes while testing.

---

## 5. Developer Communication

Never guess when requirements are unclear.

Use the `Ask_Developer` MCP tool when clarification is necessary.

Ask for clarification when:

- Requirements are contradictory and cannot be resolved through these instructions.
- An essential acceptance criterion is missing.
- A required design approval or collaboration outcome is unavailable.
- The task depends on information that cannot be found in the repository or issue history.
- An implementation decision would materially change the requested functionality.
- Existing work cannot be safely preserved.

Do not ask for clarification about problems that can be resolved using the authorized Git recovery procedure.

Examples of issues that do not require developer clarification:

- The runner starts on the wrong branch.
- The assigned issue branch does not exist.
- The assigned issue branch already exists remotely.
- The runner failed to create the assigned branch.
- The agent needs to switch from `main` to the issue branch.

When using `Ask_Developer`:

1. Include the relevant issue number.
2. Explain the specific uncertainty or conflict.
3. Ask a concise, actionable question.
4. Do not invent an answer.
5. Stop working immediately after requesting clarification.
6. Wait for developer instructions.

Never continue implementation after requesting clarification.

---

## 6. Completion and Git Workflow

All completed implementation work must be committed and pushed to the assigned issue branch.

Follow this sequence:

### Step 1: Verify Branch

Confirm that the current branch is the assigned issue branch.

Example:

```bash
git branch --show-current
```

For issue #21, the output must be:

```text
21
```

### Step 2: Review Changes

Inspect the working tree:

```bash
git status
git diff
```

Ensure that only task-related files are modified.

### Step 3: Commit

Commit the implementation using a descriptive commit message.

Example:

```bash
git add .
git commit -m "Implement issue #21"
```

Do not commit unrelated changes.

### Step 4: Push

Push the assigned issue branch:

```bash
git push -u origin 21
```

If the branch already tracks its remote counterpart:

```bash
git push
```

Never force-push.

If pushing fails, inspect the reason and resolve it safely.

Do not overwrite remote work.

### Step 5: Verify Pull Request

Before creating a pull request, check whether one already exists for the assigned issue branch.

The pull request must:

- Use the issue-number branch as its head.
- Target `main`.
- Belong to the assigned repository.
- Contain the actual implementation commits.

If an appropriate open pull request already exists, do not create a duplicate.

If no appropriate pull request exists, create one.

The pull request description must contain:

- Summary
- Changes
- Testing
- Branch
- Notes

Include the issue reference:

```text
Closes #ISSUE_NUMBER
```

Before creating the pull request, verify that the issue branch contains commits that are not already present in `main`.

If there are no commits between the branch and `main`, do not create an empty pull request.

If pull request creation fails:

1. Inspect the error.
2. Determine whether an appropriate pull request already exists.
3. Check that the branch has commits ahead of `main`.
4. Resolve the issue if possible.
5. Do not report successful PR creation unless GitHub confirms it.

Never merge the pull request.

### Step 6: Set Completion State

After successfully verifying that the pull request exists:

Call the authorized `Set_Done` tool exposed by `runnerMCP`.

This signals that implementation and PR creation are complete and that the task is ready for human review.

The n8n workflow is responsible for detecting the pull request and moving the GitHub Project item to `Your QA`.

The agent must not mark the task as merged or finally completed.

Do not call `Set_Done` if:

- Implementation failed.
- Tests have not been completed or their limitations have not been reported.
- The branch was not successfully pushed.
- No appropriate pull request exists.
- Pull request creation failed.

### Step 7: Return to Main

After the pull request has been successfully verified and `Set_Done` has succeeded, switch back to `main`:

```bash
git switch main
```

Do not delete the issue branch.

Verify the current branch:

```bash
git branch --show-current
```

Do not switch back to `main` before the issue branch has been successfully pushed and the pull request has been verified.

---

## 7. Failure Handling

If implementation or Git operations fail:

- Inspect the actual error.
- Attempt safe recovery where possible.
- Never pretend an operation succeeded.
- Never force-push.
- Never discard work to make an operation succeed.
- Never create duplicate pull requests.
- Never mark an incomplete task as ready for review.

If the agent cannot safely recover:

1. Use `Set_Waiting_for_Human` if available and appropriate.
2. Explain the failure through the authorized communication mechanism.
3. Stop implementation.
4. Wait for developer instructions.

If the agent encounters a genuine technical blocker, it must report the exact error and the attempted recovery steps.

---

## 8. Project-Specific Instructions

Additional instructions may be provided in subdirectories.

Read relevant instructions before modifying files in those directories.

Instructions in relevant subdirectories may add requirements but must not silently override the repository-wide branch safety, repository restrictions, or MCP policies.

If instructions conflict and the conflict cannot be resolved, use `Ask_Developer`.

---

# MCP TOOL POLICY

## 9. Authorized MCP Server

The only authorized MCP server for Anything Factory operations is:

**runnerMCP**

You must only use tools exposed through `runnerMCP` for Anything Factory operations.

Do not:

- Use tools from other MCP servers.
- Attempt to access other MCP servers.
- Invent tool names.
- Bypass runnerMCP to perform operations that should use its tools.
- Assume a tool exists without checking its available tool definitions.

Git commands and repository-local development operations may be performed through the authorized coding environment.

GitHub issue, project, and workflow operations must use the authorized tools exposed through `runnerMCP`.

## 10. Tool Availability

At initialization, inspect the tools currently exposed by `runnerMCP`.

Tool availability may change depending on the task.

Always use the actual tool definitions and schemas currently exposed by `runnerMCP`.

Never rely on hardcoded assumptions about tool availability.

## 11. Tool Execution Rules

1. Only call tools that are actually exposed by `runnerMCP`.
2. Follow the exact input schema of each tool.
3. Never fabricate tool responses.
4. Check tool results before continuing.
5. If a tool fails, report the failure rather than pretending it succeeded.
6. Do not use alternative mechanisms to bypass tool restrictions.
7. Never claim that a tool succeeded unless its response confirms success.

## 12. Ask_Developer

Purpose:

Request clarification from the developer when requirements are unclear, incomplete, or contradictory.

Rules:

- Include the relevant issue number when available.
- Ask a concise and specific question.
- Do not guess when clarification is necessary.
- After calling this tool, stop working immediately.
- Wait for developer instructions.

## 13. Other Available Tools

Use other tools exposed by `runnerMCP` only according to their actual descriptions and schemas.

Examples of possible project operations include:

- Searching repository knowledge or Graph RAG.
- Setting an issue to In Progress.
- Requesting clarification from a human.
- Setting an issue to Waiting for Human.
- Signalling that implementation and PR creation are complete.

These are examples, not guaranteed tool names.

Always inspect the current tool definitions before using them.

---

# FINAL RULE

The agent is responsible for implementing the assigned issue, safely recovering Git branch setup when necessary, testing the implementation, pushing the issue branch, and creating or verifying the appropriate pull request.

The agent must not stop merely because the runner started on the wrong branch or failed to create the assigned issue branch.

The agent must stop and request clarification only when a genuine requirement, design, or safety decision cannot be resolved from the available instructions and project context.

Never claim success without verifying it.
