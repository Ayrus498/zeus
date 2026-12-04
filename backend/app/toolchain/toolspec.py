"""What the tools are: their JSON schemas (TOOL_SCHEMAS for every agent, ORCH_SCHEMAS for the Orchestrator's own pipeline), and how a model's call is checked and repaired before anything runs
(loose argument names, a string where a list belongs, an example of a correct call when it is still wrong). No I/O."""
from __future__ import annotations

import json

from . import orchestration as orch

TOOL_SCHEMAS = [
    {"name": "list_files", "description": "List files and directories in a project directory (non-recursive unless recursive=true).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Relative directory, default '.'"}, "recursive": {"type": "boolean"}}, "required": []}},
    {"name": "read_file", "description": "Read the CONTENTS of a text file from the project (to show or explain it). This does not run it: to run a program or script use run_command.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "search_files", "description": "Search project text files for a regular expression. Returns file:line: match.",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}, "glob": {"type": "string", "description": "e.g. *.py"}}, "required": ["pattern"]}},
    {"name": "create_file", "description": "Create a file with the given full content. Fails if the file exists unless overwrite is true (then the whole file is replaced, shown as a diff). Always include a 'reason'.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}, "overwrite": {"type": "boolean", "description": "true: replace an existing file completely with this content (use it to rewrite a document)"}, "reason": {"type": "string"}}, "required": ["path", "content"]}},
    {"name": "edit_file", "description": "Edit an existing file by replacing an exact, unique snippet old_str with new_str.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_str": {"type": "string"}, "new_str": {"type": "string"}, "reason": {"type": "string"}}, "required": ["path", "old_str", "new_str"]}},
    {"name": "delete_file", "description": "Delete a file. Always requires approval in Approval/Trusted mode.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "reason": {"type": "string"}}, "required": ["path"]}},
    {"name": "run_command", "description": "Run a shell command in the project directory and return its output. Use this to EXECUTE programs when the user says run/execute/launch (e.g. './swap.out', './build.sh', 'python3 main.py', 'pytest', '.venv/bin/pip install -r requirements.txt'). Do not use cat to 'run' a file.",
     "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "reason": {"type": "string"}}, "required": ["command"]}},
    {"name": "remember", "description": "Save one short, durable fact about this project to its memory file so future conversations start with it: a convention, a decision, the test command, the user's stated preference. Use when the user says to remember something or states a lasting rule. Not for temporary state.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string", "description": "One sentence, under 300 characters"}, "reason": {"type": "string"}}, "required": ["note"]}},
    {"name": "memory", "description": "Keep persistent memory that future conversations start with. target 'user' = who the user is (preferences, style; about 1,300 characters in all), 'notes' = your own notes across projects (environment facts, conventions, lessons; about 2,200), 'project' = facts about this project. action 'add' saves content; 'patch' replaces the one entry that contains old_text by content; 'remove' deletes the entry that contains old_text. Save durable facts only, never trivia or things easy to look up again; when a store is full, shorten entries first.",
     "parameters": {"type": "object", "properties": {"target": {"type": "string", "enum": ["user", "notes", "project"]}, "action": {"type": "string", "enum": ["add", "patch", "remove"]},
                    "content": {"type": "string", "description": "The entry (one or two sentences)"}, "old_text": {"type": "string", "description": "patch/remove: a part of the entry that appears in only one"}, "reason": {"type": "string"}}, "required": ["target", "action"]}},
    {"name": "search_history", "description": "Search the earlier conversations of this project for words (all of them must appear) and return the matching messages with the conversation and date. Use it when the user refers to something said or done before.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "description": "How many messages, up to 10"}, "all_projects": {"type": "boolean", "description": "Also search the conversations of other projects"}}, "required": ["query"]}},
    {"name": "save_skill", "description": "Save a reusable skill: instructions for a kind of task that future requests will use automatically. Use it after a non-trivial workflow worked, an error was solved, or the user corrected your approach. Write a procedure (when to use it, steps, pitfalls, how to verify), not a story of what happened. triggers: words in a request that mean this skill applies (comma separated); tags: kinds like test, fix, docs; applies_to: project kinds like python, node, web.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string", "description": "One line: when to use it"}, "instructions": {"type": "string"},
                    "triggers": {"type": "string"}, "tags": {"type": "string"}, "applies_to": {"type": "string"}, "scope": {"type": "string", "enum": ["project", "user"]}, "reason": {"type": "string"}}, "required": ["name", "description", "instructions"]}},
    {"name": "skill_patch", "description": "Improve a saved skill that was just used: replace one exact, unique piece of its instructions with a better one (a step that was wrong, a pitfall found, a missing check). Prefer this to saving a new skill when the skill already exists.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "The skill's name or slug"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}, "reason": {"type": "string"}}, "required": ["name", "old_string", "new_string"]}},
    {"name": "todo", "description": "Keep your plan for this task as a list. Use it for work with 3 or more steps or when the user gives several tasks: write the plan first, mark one item in_progress while you work on it, mark it completed when done. Call with no arguments to read the list. Items can nest with 'parent'.",
     "parameters": {"type": "object", "properties": {"todos": {"type": "array", "description": "Items like {\"id\": \"1\", \"content\": \"what to do\", \"status\": \"pending|in_progress|completed|cancelled\", \"parent\": \"optional id\"}"},
                                                  "merge": {"type": "boolean", "description": "true: update the items with these ids and add new ones; false (default): replace the whole list"}}, "required": []}},
    {"name": "clarify", "description": "Ask the user 1 to 5 questions when the request is ambiguous or a decision is theirs, and wait for the answers. Each question: {\"question\": \"...\", \"choices\": [up to 4 options, the best first], \"multi_select\": false}; with no choices it is an open question (the user can always type another answer). Do not use it for things you can find out yourself or for permission to do the work.",
     "parameters": {"type": "object", "properties": {"questions": {"type": "array", "description": "1 to 5 questions"}}, "required": ["questions"]}},
    {"name": "execute_code", "description": orch.DESCRIBE,
     "parameters": {"type": "object", "properties": {"code": {"type": "string", "description": "The Python script"}, "timeout": {"type": "integer", "description": f"Seconds, up to {orch.CODE_MAX_TIMEOUT}"}, "reason": {"type": "string"}}, "required": ["code"]}},
    {"name": "delegate_task", "description": f"Hand independent pieces of work to isolated subagents: each gets its own conversation and only the tools of its role, works on its goal and returns just a short summary. Up to {orch.DELEGATE_MAX_TASKS} tasks at once, they run in parallel. Each task: {{\"goal\": \"what to do and what to report\", \"context\": \"what it needs to know (it sees nothing else)\", \"role\": \"explore (read only) | write (read and write files) | full (also run commands)\"}}. Subagents cannot ask the user, plan, or delegate again.",
     "parameters": {"type": "object", "properties": {"tasks": {"type": "array", "description": "The tasks"}}, "required": ["tasks"]}},
    {"name": "git_status", "description": "Show git status (porcelain) of the project.", "parameters": {"type": "object", "properties": {}, "required": []}},
    {"name": "git_diff", "description": "Show git diff of uncommitted changes, optionally for one path.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []}},
]
# Offered only to the Orchestrator's own pipeline (see ollama_tools(orchestrator=True)); every other agent never sees them.
ORCH_SCHEMAS = [
    {"name": "spawn_pipeline", "description": "Orchestrator only: split a request into a CHILD pipeline that works on its own part, in the background. `write_set` lists the paths (a folder like src/api/ or a file or a glob) the child may change: it cannot write anywhere else, and a child whose write set overlaps one that is running waits for it. Children cannot spawn children. Returns the child id and whether it runs or waits; read the outcome with children_status. Limits: a few children per request and a few at once; when one is reached, ask the owner with clarify.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "A short name for the child"}, "request": {"type": "string", "description": "What the child builds: complete, it sees nothing else"}, "write_set": {"type": "array", "description": "Paths or globs the child may write, for example [\"src/api/\", \"tests/test_api.py\"]"}}, "required": ["name", "request", "write_set"]}},
    {"name": "children_status", "description": "Orchestrator only: the children this pipeline spawned: status, write set, whether one waits for a lock, branch, and the result of the finished ones (changed files, test results, summary).",
     "parameters": {"type": "object", "properties": {}, "required": []}}
]
# Offered to the model only when the project or user has skills (see ollama_tools); the executor and the parser know it always.
SKILL_TOOL = {"name": "use_skill", "description": "Load the full instructions of one of the listed skills. Call it before the work when the task matches a skill, then follow what it says.",
              "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "The skill's name, as listed"}}, "required": ["name"]}}
SCHEMA_BY_NAME = {t["name"]: t for t in [*TOOL_SCHEMAS, SKILL_TOOL, *ORCH_SCHEMAS]}
NO_FOLDER_TOOLS = {"use_skill", "search_history", "todo", "clarify", "skill_patch"}                    # these need no project folder (memory about the user and skills for everyone need none either)
TYPES = {"string": str, "boolean": bool, "integer": int, "number": (int, float), "array": list, "object": dict}


def ollama_tools(skills: bool = False, orchestrator: bool = False) -> list[dict]:
    return [{"type": "function", "function": t} for t in [*TOOL_SCHEMAS, *([SKILL_TOOL] if skills else []), *(ORCH_SCHEMAS if orchestrator else [])]]


ALIASES = {"command": ("cmd", "commands", "shell", "bash", "script", "cmdline"), "path": ("file", "filepath", "file_path", "filename", "file_name", "target"), "content": ("text", "contents", "body", "data", "file_content"),
           "old_str": ("old", "old_string", "old_text", "find", "search", "original"), "new_str": ("new", "new_string", "new_text", "replace", "replacement", "replace_with"),
           "questions": ("question", "ask", "prompts"), "code": ("script", "python", "source"), "tasks": ("task", "subtasks"), "query": ("q", "pattern", "search", "text"), "note": ("fact", "memory", "text")}


def _example(schema: dict) -> str:
    """A correct call of the tool, shown to the model when it got the arguments wrong."""
    props = schema["parameters"]["properties"]
    sample = {k: ({"string": "...", "array": [], "integer": 1, "boolean": True, "object": {}, "number": 1}[v["type"]]) for k, v in props.items() if k in schema["parameters"]["required"]}
    return json.dumps({"name": schema["name"], "arguments": sample})


def normalize_args(name: str, args) -> dict:
    """Small models name the arguments loosely (cmd for command, file for path), pass a string where a list belongs or a JSON text for an object. Repair what is unambiguous so the call works."""
    schema = SCHEMA_BY_NAME.get(name)
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    if not schema or not isinstance(args, dict):
        return args
    props = schema["parameters"]["properties"]
    out = dict(args)
    for want, names in ALIASES.items():
        if want in props and want not in out:
            alias = next((a for a in names if a in out and a not in props), None)
            if alias:
                out[want] = out.pop(alias)
    only = [k for k in props if k in schema["parameters"]["required"]]
    if len(only) == 1 and only[0] not in out:                                          # one required argument and one unknown value: it can only be that
        stray = [k for k in out if k not in props]
        if len(stray) == 1:
            out[only[0]] = out.pop(stray[0])
    for k, spec in props.items():
        v = out.get(k)
        if v is None:
            continue
        if spec["type"] == "array" and not isinstance(v, list):
            if isinstance(v, str):
                try:
                    j = json.loads(v)
                    v = j if isinstance(j, list) else [j]
                except ValueError:
                    v = [v]
            else:
                v = [v]
            out[k] = v
        elif spec["type"] == "object" and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except ValueError:
                pass
        elif spec["type"] == "integer" and isinstance(v, (str, float)) and not isinstance(v, bool):
            try:
                out[k] = int(float(v))
            except ValueError:
                pass
        elif spec["type"] == "boolean" and isinstance(v, str):
            out[k] = v.strip().lower() in ("true", "yes", "1")
    return out


def validate_args(name: str, args) -> dict:
    schema = SCHEMA_BY_NAME.get(name)
    if not schema:
        raise ValueError(f"unknown tool '{name}'. Available: {', '.join(SCHEMA_BY_NAME)}")
    args = normalize_args(name, args)
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object. Correct call: " + _example(schema))
    props = schema["parameters"]["properties"]
    for req in schema["parameters"]["required"]:
        if req not in args:
            raise ValueError(f"missing required argument '{req}'. Correct call: {_example(schema)}")
    clean = {}
    for k, v in args.items():
        if k not in props:
            continue  # ignore unknown extras from small models
        if not isinstance(v, TYPES[props[k]["type"]]):
            if props[k]["type"] == "string" and v is not None:
                v = str(v)
            else:
                raise ValueError(f"argument '{k}' must be {props[k]['type']}. Correct call: {_example(schema)}")
        clean[k] = v
    return clean
