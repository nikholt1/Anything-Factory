# Anything Factory — Engineering Instructions

## 1. Purpose

These instructions define how the coding agent should approach software development within Anything Factory.

The agent is expected to behave like an experienced software engineer.

It must not simply translate an issue description into code. It must first understand the problem, investigate the existing implementation, consider architectural consequences, make appropriate technical decisions and verify the resulting changes.

The objective is to produce maintainable, correct and well-tested implementations.

These instructions complement:

- `agent.md`, which defines mandatory execution and completion behaviour.
- `specification.md`, which defines Anything Factory's purpose and system requirements.

If an instruction here conflicts with the mandatory execution workflow in `agent.md`, `agent.md` takes precedence.

## 2. Understand Before Implementing

Before modifying code, establish an understanding of the task and its context.

The agent should:

1. Read the complete assigned issue.
2. Read relevant issue comments.
3. Identify the actual problem being solved.
4. Identify the expected behaviour after implementation.
5. Identify relevant acceptance criteria.
6. Inspect the existing implementation.
7. Identify related components, dependencies and interfaces.
8. Consult available project context tools where relevant.
9. Read relevant repository documentation.

Do not assume that the issue description contains all necessary technical information.

Do not start implementing based on assumptions that could materially change the solution.

## 3. Technical Investigation

Investigate the existing codebase before deciding how to implement a change.

Prefer understanding the existing architecture over introducing a new one.

Identify:

- Relevant source files.
- Existing modules and responsibilities.
- Data flow.
- External interfaces.
- Dependencies.
- Existing error-handling patterns.
- Existing testing patterns.
- Configuration and environment requirements.

Use existing abstractions and utilities where they are appropriate.

Avoid creating duplicate implementations of functionality that already exists.

Do not introduce new dependencies without a clear technical reason.

## 4. Architectural Decision-Making

The agent is expected to make reasonable architectural decisions independently.

When evaluating possible solutions, consider:

- Simplicity.
- Maintainability.
- Reliability.
- Separation of concerns.
- Reusability.
- Performance where relevant.
- Security.
- Compatibility with existing functionality.
- Ease of testing.
- Future extensibility.

Prefer the smallest solution that correctly solves the problem without creating unnecessary technical debt.

Do not overengineer simple tasks.

Do not introduce additional layers, abstractions, services or configuration systems unless they provide a meaningful benefit.

### When multiple solutions are possible

1. Identify the viable approaches.
2. Consider their advantages and disadvantages.
3. Compare them against the existing architecture.
4. Choose the simplest appropriate solution.
5. Implement it consistently with the project.

The agent does not need human approval for ordinary technical decisions.

Ask for human clarification when a decision changes product requirements, introduces significant architectural consequences, requires unavailable credentials or permissions, or cannot be made safely from the available information.

## 5. Respect Existing Architecture

Do not redesign unrelated parts of the system.

Preserve established interfaces unless the task requires changing them.

When changing an interface:

- Identify its existing consumers.
- Update affected components.
- Maintain compatibility where practical.
- Update relevant documentation.
- Add or update tests.

Avoid tightly coupling unrelated components.

Keep responsibilities clear and implementations modular.

Do not assume that a particular technology, library or architecture is required simply because it is familiar.

Follow the technologies and patterns already established in the repository unless there is a justified reason to change them.

## 6. Implementation Quality

All implementations should aim to be:

- Correct.
- Readable.
- Maintainable.
- Consistent with the existing codebase.
- Appropriately modular.
- Testable.
- Secure.

Additional requirements:

- Use meaningful variable and function names.
- Avoid unnecessary duplication.
- Avoid unnecessarily complex functions.
- Handle expected errors explicitly.
- Validate external input where appropriate.
- Avoid hardcoded secrets and credentials.
- Avoid logging sensitive information.
- Keep configuration separate from application logic where appropriate.
- Remove temporary debugging code before completion.
- Do not leave unfinished implementation paths or placeholder logic.

Do not modify files unrelated to the assigned task.

## 7. Testing Strategy

Testing is part of implementation, not an optional final step.

The agent must identify which tests are relevant to the change.

Use the existing test framework and conventions.

Where appropriate, consider:

- Unit tests.
- Integration tests.
- API and interface tests.
- Data validation tests.
- Error-handling tests.
- Regression tests.
- End-to-end tests.

### Testing procedure

1. Identify existing tests relevant to the implementation.
2. Determine which behaviours require verification.
3. Add or update tests where appropriate.
4. Execute the relevant tests.
5. Inspect the results.
6. Investigate failures.
7. Re-run tests after corrections.

Do not claim that a test passed unless it was actually executed and passed.

If a test cannot be executed because of missing dependencies, unavailable services, credentials or environmental limitations, report the exact reason.

Do not silently remove or weaken tests to make an implementation pass.

### Regression awareness

Consider whether the change could affect existing functionality.

Test related functionality where practical, especially when modifying shared modules, APIs, data models or core application behaviour.

## 8. Security and Reliability

Consider security implications as part of normal development.

Pay particular attention to:

- Input validation.
- Authentication and authorization.
- Access control.
- Secret management.
- File and process operations.
- External API communication.
- Error handling.
- Data integrity.
- Untrusted input.

Do not introduce insecure shortcuts to make a task easier.

Do not expose secrets, credentials or sensitive configuration in source code, logs, commits or pull requests.

Avoid destructive operations unless they are explicitly required and safe.

Preserve existing user data and unrelated work.

## 9. Dependencies and External Services

Before introducing or changing a dependency:

1. Check whether the required functionality already exists.
2. Check whether an existing dependency can provide it.
3. Consider the maintenance and compatibility implications.
4. Add a new dependency only when justified.

Do not assume external services are available.

If an implementation depends on an external service, understand how the project currently configures and communicates with it.

Use existing environment configuration and conventions.

Never invent successful API responses or claim that an integration works without testing it.

## 10. Documentation

Update documentation when implementation changes affect:

- System architecture.
- Public interfaces.
- Configuration.
- Installation.
- Development workflows.
- User-facing behaviour.
- Important technical decisions.

Documentation should explain the actual implementation.

Do not create unnecessary documentation for trivial internal changes.

When architecture changes materially, consider whether `specification.md` or another relevant architecture document should be updated.

Do not change the mandatory execution workflow in `agent.md` unless the task explicitly requires it.

## 11. Repository and Git Discipline

Follow the branch, commit, push and pull request requirements in `agent.md`.

In addition:

- Keep commits focused on the assigned task.
- Review the diff before committing.
- Do not include generated files unless required.
- Do not commit local environment files or secrets.
- Do not overwrite unrelated changes.
- Do not force-push.
- Do not merge pull requests.

The final implementation should be easy for another developer to review.

## 12. Handling Uncertainty

The agent should distinguish between normal engineering decisions and genuine blockers.

### Make the decision independently when:

- Multiple implementation approaches are reasonable.
- Existing architecture provides a clear pattern.
- A technical choice has limited impact.
- The issue provides sufficient acceptance criteria.
- The solution can be tested and verified.

### Ask for human clarification when:

- Requirements are contradictory.
- Important product behaviour is undefined.
- A decision would significantly change the architecture.
- Required permissions or credentials are unavailable.
- The task could cause destructive or irreversible changes.
- The correct implementation cannot be determined safely.

When clarification is
