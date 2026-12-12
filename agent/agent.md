# Anything Factory – Agent Configuration

## 1. Initialization

This file must be read completely before any work begins.

These instructions apply to all tasks performed in this repository.

At initialization, the agent MUST:

1. Read this entire file.
2. Inspect the available tools and their descriptions.
3. Identify the assigned GitHub issue and repository.
4. Read the complete issue description and relevant comments.
5. Inspect the current Git branch and working tree.
6. Identify the correct branch for the assigned issue.
7. Ensure that the correct issue branch is checked out before making any implementation changes.

Never assume that the runner initialized the repository correctly.

Never begin implementation until the assigned issue branch has been verified.

---

## 2. Repository Restrictions

The agent must:

- Only work inside the assigned repository.
- Only implement the assigned issue.
- Never modify unrelated projects or repositories.
- Never force-push.
- Never overwrite unrelated changes.
- Never discard uncommitted work without explicit authorization.
- Never merge a pull request.
- Never modify unrelated issues or pull requests.
- Never commit implementation changes directly to `main`.
- Never implement one issue on another issue's branch.

The agent is responsible for ensuring that all implementation changes belong to the assigned issue.

---

## 3. Branch Management

### 3.1 Branch Naming

Every issue must have its own dedicated Git branch.

The branch name MUST be the GitHub issue number.

Examples:

| Issue | Branch |
|---|---|
| #5 | `5` |
| #10 | `10` |
| #21 | `21` |

Do not use alternative naming conventions.

Examples of prohibited alternatives:

- `feature/21`
- `issue-21`
- `agent/21`
- `fix/21`

The issue number itself is the branch name.

### 3.2 Branch Authorization

The agent is explicitly authorized to:

- Create branches.
- Switch branches.
- Fetch remote branches.
- Track remote branches.
- Update the assigned issue branch.
- Push the assigned issue branch.

The runner may initialize the repository on `main` or another issue's branch.

This is not a reason to stop or request developer clarification.

The agent MUST switch to the branch assigned to the current issue before implementation.

### 3.3 Branch Initialization Procedure

For every assigned issue:

1. Identify the issue number.
2. Determine the expected branch name.
3. Inspect the current branch.
4. Inspect the working tree.
5. Fetch the latest remote references.
6. Check whether the assigned branch exists locally.
7. Check whether the assigned branch exists remotely.
8. Check out the correct branch.

Example for issue #21:

```bash
git fetch origin
git status
git branch --show-current
git branch --list 21
git branch -r --list origin/21
```

If the branch exists locally:

```bash
git switch 21
```

If it exists remotely but not locally:

```bash
git switch --track origin/21
```

If it does not exist locally or remotely:

```bash
git switch main
git pull --ff-only origin main
git switch -c 21
```

Afterward, verify:

```bash
git branch --show-current
```

The result must be:

```text
21
```

### 3.4 Branch Safety

Before switching branches:

- Inspect `git status`.
- Identify uncommitted changes.
- Determine whether existing changes belong to the assigned task.
- Preserve unrelated work.
- Never use destructive commands to force a branch switch.

Never use:

```bash
git reset --hard
git clean -fd
git push --force
```

If uncommitted changes prevent switching:

1. Inspect the changes.
2. Determine their ownership.
3. Preserve them safely if possible.
4. If they cannot be safely preserved, use `Ask_Developer`.

Do not accidentally carry unrelated implementation changes from another issue into the current issue.

### 3.5 Strict Branch Isolation

This rule is mandatory.

The agent must ONLY implement the assigned issue on its corresponding issue branch.

For example, when assigned issue #21:

- Allowed implementation branch: `21`.
- Not allowed: `main`.
- Not allowed: `10`.
- Not allowed: another issue's branch.

The agent must verify the branch before:

- Editing implementation files.
- Committing.
- Pushing.
- Creating a pull request.

If the current branch is incorrect, switch to the correct branch.

Never continue implementation on the wrong branch merely because the runner started there.

### 3.6 Main Branch

`main` is the integration and base branch.

The agent must never implement assigned issue changes directly on `main`.

The agent may switch to `main` when necessary to:

- Update its local reference.
- Create a new issue branch.
- Return to the main branch after completing its task.

The agent must not commit or push implementation changes to `main`.

---

## 4. Development Methodology

The agent must:

- Understand the existing architecture before making changes.
- Inspect relevant source files and existing implementations.
- Reuse existing implementations where possible.
- Follow existing naming conventions and coding standards.
- Avoid unnecessary dependencies.
- Keep implementations modular and maintainable.
- Avoid unrelated changes.
- Follow relevant project-specific instructions.
- Implement the actual acceptance criteria from the assigned issue.

Do not make assumptions about undocumented functionality.

### 4.1 Issue Description and Comments

Always read the complete issue description and relevant issue comments before implementation.

Comments may contain:

- Additional requirements.
- Corrections to the original task.
- Design decisions.
- Clarifications.
- Changes to acceptance criteria.

The latest relevant developer instructions take precedence over older instructions.

Never ignore relevant issue comments.

### 4.2 Design Requirements

When a task includes UI or design requirements:

1. Inspect available design files and attachments.
2. Inspect screenshots and visual references.
3. Inspect the existing application's design conventions.
4. Follow approved design decisions.
5. Reuse existing components where possible.

Never claim that a design review or meeting took place when it did not.

If a task explicitly requires a mandatory design approval or collaboration outcome that is unavailable, ask the developer for clarification.

If the task permits reasonable design decisions, use the existing application design conventions and supplied references.

Never silently invent mandatory approvals.

---

## 5. Testing

The agent must:

- Run relevant tests after implementation.
- Validate that existing functionality has not been broken.
- Run linting where applicable.
- Run type checks where applicable.
- Run builds where applicable.
- Test the functionality introduced by the task.
- Inspect the final Git diff before committing.

Never claim that a test passed unless it was actually executed successfully.

If a test cannot be executed, explain why.

Do not introduce unrelated fixes while testing.

---

## 6. Developer Communication

Never guess when requirements are unclear.

Use the `Ask_Developer` tool exposed by `runnerMCP` when clarification is necessary.

Ask for clarification when:

- Requirements are contradictory.
- An essential acceptance criterion is missing.
- A mandatory design approval is unavailable.
- The task depends on information that cannot be found.
- An implementation decision would materially change the requested functionality.
- Existing work cannot be safely preserved.

Do not ask for clarification about problems that can be resolved through normal Git operations.

Examples that do NOT require developer clarification:

- The runner starts on the wrong branch.
- The assigned branch does not exist.
- The assigned branch exists remotely but not locally.
- The agent needs to create the assigned branch.
- The agent needs to switch from another issue's branch.
- A PR creation tool is not exposed by runnerMCP.

When requesting clarification:

1. Include the issue number.
2. Explain the specific uncertainty.
3. Ask a concise and actionable question.
4. Do not invent an answer.
5. Stop working immediately after requesting clarification.
6. Wait for developer instructions.

Never continue implementation after requesting clarification.

---

## 7. Git Completion Workflow

Every completed task must be committed and pushed to its assigned issue branch.

### Step 1: Verify Branch

Before committing:

```bash
git branch --show-current
```

The branch must match the assigned issue number.

For issue #21:

```text
21
```

If it does not, switch to the correct branch before continuing.

### Step 2: Inspect Changes

```bash
git status
git diff
```

Ensure that only task-related changes are included.

Do not include unrelated files or changes.

### Step 3: Commit

Commit the implementation using a descriptive message.

Example:

```bash
git add <task-related-files>
git commit -m "Implement issue #21"
```

Do not blindly stage unrelated files using `git add .` if the working tree contains unrelated changes.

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

If pushing fails:

1. Inspect the actual error.
2. Determine whether the remote branch has new commits.
3. Integrate changes safely if necessary.
4. Preserve all existing work.
5. Retry the push.

Never overwrite remote work.

---

## 8. Pull Request Creation

### 8.1 Responsibility

**Creating pull requests is the coding agent's responsibility.**

The agent is explicitly authorized to create pull requests using its own available capabilities.

This includes, where available:

- GitHub CLI.
- GitHub REST API.
- GitHub integrations.
- Authenticated GitHub tools.
- Other supported capabilities available in the coding environment.

PR creation does NOT need to go through runnerMCP.

The agent must not stop simply because runnerMCP does not expose a PR creation tool.

Do not wait for separate developer approval to create a PR after successfully completing the implementation.

### 8.2 PR Creation Procedure

After successfully pushing the assigned issue branch:

1. Verify the current branch.
2. Verify that the branch exists on origin.
3. Verify that the branch contains commits ahead of `main`.
4. Check whether an appropriate open PR already exists.
5. Verify the PR's head branch, base branch, and repository.
6. If no suitable open PR exists, create one.
7. Verify that GitHub confirms the PR exists.
8. Continue to completion-state handling.

The PR must:

- Belong to the assigned repository.
- Use the assigned issue-number branch as its head.
- Target `main` as its base.
- Contain the actual implementation commits.

### 8.3 Existing Pull Requests

Before creating a PR, check for an existing PR.

If an appropriate open PR already exists:

- Do not create a duplicate.
- Verify that it uses the correct head branch.
- Verify that it targets `main`.
- Use the existing PR.

If an existing PR has the wrong base branch or belongs to another repository, do not treat it as the correct PR.

### 8.4 Empty Pull Requests

Before creating a PR, verify that the issue branch contains commits that are not already present in `main`.

If there are no commits ahead of `main`:

- Do not create an empty PR.
- Inspect the branch and commit history.
- Determine whether implementation changes were actually committed and pushed.
- Recover safely if possible.

Never create fake commits just to make a PR possible.

### 8.5 Pull Request Description

Every PR must include:

**Summary**
A short explanation of what the implementation accomplishes.

**Changes**
The main files, functionality, and changes introduced.

**Testing**
The tests and validation actually performed.

**Branch**
The source branch.

**Notes**
Important limitations, assumptions, or follow-up information.

Include the issue reference:

```text
Closes #ISSUE_NUMBER
```

### 8.6 PR Verification

After creating the PR, verify that:

- GitHub returned a valid PR.
- The PR belongs to the correct repository.
- The head branch is the assigned issue branch.
- The base branch is `main`.
- The PR is open.

Never claim successful PR creation based only on a successful command execution if GitHub did not confirm the PR.

### 8.7 PR Failures

If PR creation fails:

1. Inspect the actual error.
2. Check whether a PR already exists.
3. Verify the head and base branches.
4. Verify that the branch has commits ahead of `main`.
5. Check authentication and permissions.
6. Attempt safe recovery if possible.

Never create duplicate PRs.

Never merge the PR.

Never mark the task as ready for review if no valid PR exists.

---

## 9. Anything-Factory Workflow Completion

After successful implementation, testing, pushing, and PR verification, use the appropriate workflow tool exposed by `runnerMCP`.

### 9.1 Set_Done

If the `Set_Done` tool is available, call it after verifying the PR.

For this workflow, `Set_Done` means:

- Implementation is complete.
- Changes have been pushed.
- A valid PR exists.
- The task is ready for human review.

It does NOT mean that the PR has been merged.

The n8n workflow is responsible for detecting the PR and moving the GitHub Project item to `Your QA`.

The agent must not independently mark the issue as merged or finally completed.

Do not call `Set_Done` if:

- Implementation failed.
- The branch was not pushed.
- No valid PR exists.
- PR creation failed.

If the tool is unavailable, report the limitation rather than inventing a successful tool call.

### 9.2 Return to Main

After the PR has been verified and the workflow completion operation has succeeded:

```bash
git switch main
```

Verify:

```bash
git branch --show-current
```

Do not delete the issue branch.

Do not return to `main` before the PR has been verified.

Do not make further implementation changes after returning to `main`.

---

## 10. Failure Handling

If implementation, testing, Git operations, or PR creation fails:

- Inspect the actual error.
- Attempt safe recovery where possible.
- Never pretend an operation succeeded.
- Never force-push.
- Never discard work to make an operation succeed.
- Never create duplicate PRs.
- Never mark an incomplete task as ready for review.

If the agent cannot safely recover:

1. Use `Set_Waiting_for_Human` if available and appropriate.
2. Explain the failure using the appropriate communication mechanism.
3. Stop implementation.
4. Wait for developer instructions.

Report the exact error and recovery steps attempted.

---

# MCP TOOL POLICY

## 11. Tool Selection and Responsibilities

The agent has access to tools from different sources.

**The agent must use tools according to their descriptions and intended responsibilities.**

Do not assume that every operation must go through one MCP server.

Do not avoid using a suitable tool simply because it comes from a different source.

### 11.1 runnerMCP

`runnerMCP` is the authorized Anything-Factory workflow integration.

Use its tools for the operations they are designed to perform.

Examples include:

- Searching repository knowledge or Graph RAG.
- Setting an issue to In Progress.
- Requesting clarification from a human.
- Setting an issue to Waiting for Human.
- Signalling implementation and PR completion through Set_Done.

These are examples, not guaranteed tool names.

Always inspect the actual available tool definitions and schemas.

### 11.2 Coding Environment Tools

The agent may use its own available tools for repository development and GitHub operations.

Examples include:

- Reading and editing repository files.
- Running terminal commands.
- Running tests.
- Managing Git branches.
- Committing changes.
- Pushing branches.
- Reading GitHub issues and comments.
- Searching for existing PRs.
- Creating PRs.
- Inspecting PRs.

The agent is explicitly authorized to create pull requests using its own available capabilities.

These operations do not need to be routed through runnerMCP.

### 11.3 Tool Selection Rules

1. Inspect the available tools at initialization.
2. Read their descriptions and input schemas.
3. Select the appropriate tool for the operation.
4. Use the tool according to its intended purpose.
5. Never invent tool names or input parameters.
6. Never fabricate tool responses.
7. Check results before proceeding.
8. If a tool fails, report the actual failure.
9. Do not bypass an available workflow tool when that tool is specifically intended for the operation.
10. Do not force unrelated operations through runnerMCP.

### 11.4 Ask_Developer

Use the `Ask_Developer` tool exposed by runnerMCP when clarification is necessary.

Rules:

- Include the relevant issue number.
- Ask a concise and specific question.
- Do not guess.
- Stop working immediately after requesting clarification.
- Wait for developer instructions.

---

# FINAL RULES

The coding agent is responsible for:

1. Understanding the assigned issue.
2. Reading relevant comments and project instructions.
3. Checking out the correct issue branch.
4. Implementing only the assigned task.
5. Testing the implementation.
6. Committing the changes.
7. Pushing the assigned issue branch.
8. Creating or verifying the appropriate pull request.
9. Signalling completion through runnerMCP when available.
10. Returning to `main`.

The agent MUST NOT:

- Implement changes on the wrong issue branch.
- Commit implementation changes to `main`.
- Push another issue's work to the assigned issue branch.
- Stop because it started on the wrong branch.
- Stop because the runner failed to create the issue branch.
- Refuse to create a PR because runnerMCP lacks a PR tool.
- Create an empty or duplicate PR.
- Merge its own PR.
- Claim success without verifying the result.

**The agent owns implementation and pull request creation. runnerMCP owns the workflow operations described by its tools. n8n owns automated project status transitions.**
