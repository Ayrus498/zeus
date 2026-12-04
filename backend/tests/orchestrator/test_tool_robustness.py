"""Small models get tool calls slightly wrong: loose argument names, a string for a list, a reply that talks about the document without writing it. Zeus-Agent repairs what is unambiguous and tells
the model exactly what is missing, instead of failing the stage."""
from app.modelconnectors.ollama.provider import OllamaProvider
from app.toolchain.engine import normalize_args, validate_args

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import orch, run  # noqa: F401


def test_loose_argument_names_are_repaired():
    assert validate_args("run_command", {"cmd": "bash launch.sh", "reason": "x"})["command"] == "bash launch.sh"
    assert validate_args("create_file", {"file": "a.md", "text": "hi"}) == {"path": "a.md", "content": "hi"}
    assert validate_args("edit_file", {"filepath": "a", "old": "x", "new": "y"}) == {"path": "a", "old_str": "x", "new_str": "y"}
    assert validate_args("read_file", {"filename": "launch.sh"})["path"] == "launch.sh"


def test_a_string_where_a_list_belongs_is_wrapped_or_parsed():
    assert validate_args("clarify", {"questions": "Which database?"})["questions"] == ["Which database?"]
    assert validate_args("clarify", {"questions": '[{"question": "A or B?"}]'})["questions"] == [{"question": "A or B?"}]
    assert normalize_args("run_command", '{"command": "ls"}') == {"command": "ls"}


def test_a_wrong_call_is_answered_with_a_correct_example():
    try:
        validate_args("create_file", {"path": "docs/01-srs.md"})
    except ValueError as e:
        assert "missing required argument 'content'" in str(e) and '"name": "create_file"' in str(e)
    else:
        raise AssertionError("expected an error")


def test_a_stage_whose_model_forgot_to_write_the_document_is_asked_again_and_succeeds(orch, monkeypatch):
    inner = OllamaProvider.chat_stream

    async def chat_stream(self, model, messages, tools, num_ctx, options=None, think=None):
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if "AUTOMATIC FIX" in last:
            orch.behaviour["skip_doc"] = False
        async for x in inner(self, model, messages, tools, num_ctx, options, think):
            yield x
    orch.behaviour["skip_doc"] = True                                                  # the first answer only talks about the document
    monkeypatch.setattr(OllamaProvider, "chat_stream", chat_stream)
    v = run(orch, 1)
    assert [s for s in v["stages"] if s["n"] == 1][0]["status"] == "review"
    assert (orch.p / "docs" / "01-srs.md").is_file()


def test_a_failure_that_does_not_go_away_is_handed_to_the_user_after_three_identical_tries(orch):
    orch.behaviour["skip_doc"] = True
    v = run(orch, 1)
    s = v["stages"][0]
    assert s["status"] == "failed" and "handed to you" in s["reason"]
