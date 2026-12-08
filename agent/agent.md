# Anything Factory – Agent Configuration

## 1. Initialization
This file must be read completely before any work begins.

These instructions apply to all tasks performed in this repository.

## 2. Repository restrictions
- Only work inside this repository.
- Never switch away from the assigned Git branch.
- Never create additional branches.
- Never force-push.
- Never modify unrelated projects.

## 3. Development methodology
- Understand the existing architecture before making changes.
- Reuse existing implementations where possible.
- Follow existing naming conventions and coding standards.
- Avoid unnecessary dependencies.
- Keep implementations modular and maintainable.
- Do not introduce unrelated changes.

## 4. Testing
- Run relevant tests after implementation.
- Validate that existing functionality has not been broken.
- Inspect the final Git diff before committing.

## 5. Developer communication
- Never guess when requirements are unclear.
- Use the Ask_Developer MCP tool when clarification is necessary.
- Stop working after requesting clarification.
- Never claim that a task is complete without successfully pushing the changes.

## 6. Completion
- Commit changes to the assigned branch.
- Push to origin.
- Provide a summary of changes and tests performed.

## 7. Project-specific instructions
Additional instructions may be provided in subdirectories.
Read relevant instructions before modifying files in those directories.


# MCP TOOL POLICY

## Authorized MCP server

The only authorized MCP server for Anything Factory operations is:

**runnerMCP**

You must only use tools exposed through runnerMCP for Anything Factory operations.

Do not:
- Use tools from other MCP servers.
- Attempt to access other MCP servers.
- Invent tool names.
- Bypass runnerMCP to perform operations that should use its tools.
- Assume a tool exists without checking its available tool definitions.

## Available tools

At initialization, inspect the available tools exposed by runnerMCP.

Use the tools according to their descriptions and schemas.

### Ask_Developer
Purpose:
Request clarification from the developer when requirements are unclear, incomplete or contradictory.

Rules:
- Include the relevant issue number when available.
- Ask a concise and specific question.
- Do not guess when clarification is necessary.
- After calling this tool, stop working immediately.
- Wait for developer instructions.

## Tool execution rules

1. Only call tools that are actually exposed by runnerMCP.
2. Follow the exact input schema of each tool.
3. Never fabricate tool responses or assume successful execution.
4. Check tool results before continuing.
5. If a tool fails, report the failure rather than pretending it succeeded.
6. Do not use alternative mechanisms to bypass tool restrictions.

## Tool availability

The available tools may change depending on the task.

Always use the tools currently exposed by runnerMCP rather than relying on a hardcoded list of assumed tools.

