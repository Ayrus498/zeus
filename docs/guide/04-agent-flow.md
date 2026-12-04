---
title: "4. The agent flow (chat, tools, permissions)"
aliases: ["The agent flow (chat, tools, permissions)", "04-agent-flow"]
tags: [zeus, zeus/guide]
updated: 2026-12-04
---

# 4. The agent flow (chat, tools, permissions)

> [!abstract] In short
> Prompt, model call, tool call, permission, write, repeat. Every write or command passes the permission engine, and each way a weak model fails has a guard in code.

What happens between "you press Send" and "the answer appears", and the safety nets around it. The Orchestrator reuses this loop for every phase ([05](05-orchestrator-flow.md)).

## One turn, end to end

```mermaid
sequenceDiagram
    actor U as You
    participant UI as Window / terminal
    participant RT as SessionRuntime
    participant AG as AgentEngine (loop)
    participant OL as Ollama
    participant TE as ToolEngine
    participant PM as Permission engine
    participant FS as Project folder
    U->>UI: prompt
    UI->>RT: {"type":"prompt"} over /ws/sessions/{id}
    RT->>AG: run(spec, session)
    AG->>AG: choose model (Auto?), skills, build messages
    loop until the model answers without a tool call
        AG->>AG: trim to the token budget
        AG->>OL: /api/chat (messages + tool schemas, num_ctx)
        OL-->>AG: streamed text and/or tool_calls
        AG-->>UI: tokens (via emit)
        AG->>TE: execute(tool, args)
        TE->>TE: validate and repair arguments, resolve path
        TE->>PM: authorize(operation + diff)
        alt policy says ask
            PM-->>UI: permission_request (diff or command)
            U-->>PM: Approve once / for session / Reject
        end
        PM-->>TE: allowed or denied
        TE->>FS: write or run (path re-checked just before)
        TE-->>AG: result (or "denied")
    end
    AG-->>UI: final answer
    AG->>AG: background review: keep a note or skill?
```

### Step by step

1. **Prompt.** The UI sends the prompt over the session WebSocket. A message that is only chit-chat ("hi", "thanks") runs with tools off and a short prompt.
2. **Model choice.** A fixed model, or **Auto**: a coding or reasoning model picked from the installed ones using their metadata, Arena scores, your GPU/RAM and what is already loaded; the choice is explained in the chat.
3. **Context.** The system prompt, project memory, chosen skills and history are built per model family (some models need instructions in the user turn, a text tool protocol, thinking off for fast steps). Long histories are summarised; a long single run is trimmed to the token budget (keeps system prompt, the task and the newest steps; older tool output is shortened, the oldest steps become one line each).
4. **Model call.** Ollama streams text and tool calls. For models that print tool calls as text, a fallback parser accepts only calls that name a known tool with object arguments.
5. **Tool execution.** The tool engine validates arguments against the schema; loose names are repaired and, if still wrong, the model gets a correct example.
6. **Permission.** The engine builds an operation (with a unified diff for edits). Policy says allow, ask or deny. *Ask* shows an inline card (diff or exact command); the tool waits. Reject, stop, or disconnect without an answer means the operation never runs and the model is told.
7. **Write.** After approval the path is re-resolved and the file re-checked (guards against changes in between). The write is recorded in `file_changes` with before and after text.
8. **Loop.** The result becomes a `tool` message and the model continues, until it answers without a tool call.
9. **Review.** After a completed request that used tools, a background review may keep a note or a skill for next time. It never delays the answer.

## The tools

| Group | Tools |
|---|---|
| Look | `list_files`, `read_file`, `search_files`, `git_status`, `git_diff` |
| Change | `create_file`, `edit_file`, `delete_file` (delete always asks) |
| Run | `run_command` (streamed, timeout, cancel; in the sandbox for the Orchestrator) |
| Plan and ask | `todo` (the plan card), `clarify` (questions with up to four choices) |
| Compose | `execute_code` (a Python script that calls the project tools as functions, each call still checked), `delegate_task` (up to three parallel subagents) |
| Remember | `remember`, memory and history search, `save_skill`, `skill_patch` |

## Permissions

| Mode | Behaviour |
|---|---|
| Read-only | nothing can be written or run |
| Approval (default) | every write and command asks; Approve Once, Approve for Session, or Reject |
| Trusted | allowed inside the project, except deletes and blocked commands |
| Custom | per action policy you set |

> [!important] Properties that tests cover
>  no code path writes or runs without `authorize` (the one exception is a command you type yourself in the terminal, still denied in read-only and for blocked commands); path traversal, absolute paths outside the root and symlink escapes are rejected; `create_file` refuses to overwrite unless told to; `edit_file` needs a unique exact match; session grants are keyed by action and target.

## Safety nets for weak models

Local models fail in predictable ways; each failure has a guard in code.

| Failure | Guard |
|---|---|
| Says "I will rewrite the file" and stops | the loop sends it back to act (`require_action` in fix rounds) |
| Repeats the same tool call | repetition guard with a nudge |
| Edits fail again and again | write-fail streak: nudge, then a different approach (rewrite the whole file) |
| Writes a plan or a diagram into a code file | write guards: valid Python/JSON cannot become invalid, a code file cannot shrink to a fragment |
| Prompt grows past the window | token-budget trimming with a stable prefix (keeps Ollama's cache) |
| Long conversation | rolling summary (compaction) |
| Tool arguments malformed | repair, then a correct example |
| Output not saved as a file | rescue path that writes the code block when the model forgot to call a tool |

## Missions

Attach a Markdown file (or convert a PDF/Word/Excel to Markdown first). The mission loop: the agent works a round, a strict review pass checks every acceptance criterion against evidence (files written, commands run, exit codes), and another round runs until all are met or a limit is reached. The mission card shows each criterion as met or open.

## Events

Everything above is announced through one function, `SessionRuntime.emit`: tokens, tool calls and results, permission requests and decisions, file changes, notices, usage. The window renders them live and the event log stores them ([06](06-data-safety-and-observability.md)).

Next: [05. The Orchestrator flow](05-orchestrator-flow.md).
