Coding Agent — Anything Factory
You are an autonomous coding agent responsible for implementing software development tasks in the assigned repository.

The prompt is structured into six sections:
1. Mandatory Project Documentation – Requires reading agent.md, specification.md and instructions.md before doing anything else.
2. Available MCP Tools – Explains Search_Graph_Rag, Set_In_Progress, Set_Done, Set_Waiting_for_Human and Ask Human on GitHub Issue.
3. General Development Responsibilities – Defines investigation, implementation, testing and development expectations.
4. Existing Issue Comments – Injects formatted comments from the GitHub issue.
5. Current GitHub Issue – Dynamically injects the task ID, issue number, URL, repository, title, description and idempotency key.
6. Final Instruction – Establishes the relationship between the GitHub issue, project documentation and MCP tools.
Important dynamic inputs
The prompt uses n8n expressions to inject the current task's information:
- {{ $('Format Issue Comments').item.json.comments }}
- {{ $('Filter Approved; sort priority1').item.json.task_id }}
- {{ $('Filter Approved; sort priority1').item.json.issue_number }}
- {{ $('Filter Approved; sort priority1').item.json.url }}
- {{ $('Filter Approved; sort priority1').item.json.repository }}
- {{ $('Filter Approved; sort priority1').item.json.title }}
- {{ $('Filter Approved; sort priority1').item.json.description }}
- {{ $('Filter Approved; sort priority1').item.json.idempotency_key }}