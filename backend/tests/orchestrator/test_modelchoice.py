"""Each phase uses the best installed model for its job, chosen by Zeus-Agent; the owner can switch a phase to another model and back."""
import pytest

from app.agents.router import build_profile
from app.modelconnectors.ollama.provider import OllamaProvider
from app.orchestrator import modelchoice

from ..api.scripted_ollama import MODEL, api, project  # noqa: F401
from .test_orchestrator import orch  # noqa: F401

GB = 10**9
MODELS = {"qwen3-coder:30b": (19 * GB, ["tools"]), "deepseek-r1:14b": (9 * GB, ["thinking"]), "qwen3:14b": (9 * GB, ["tools", "thinking"]), "llama3.2:1b": (1 * GB, ["tools"]),
          "nomic-embed-text:latest": (GB // 4, ["embedding"])}


def profiles(names=None):
    return [build_profile(n, MODELS[n][0], False, MODELS[n][1]) for n in (names or MODELS)]


def test_planning_gets_a_reasoning_model_that_can_still_create_files_and_coding_a_coder():
    rec = modelchoice.recommend(profiles(), 24 * GB, 32 * GB)
    assert rec["coding"]["model"] == "qwen3-coder:30b" and rec["review"]["model"] == "qwen3-coder:30b"
    assert rec["planning"]["model"] == "qwen3:14b"                                       # deepseek-r1 reasons but cannot call tools, and a phase writes its document with tools
    assert "reasoning model" in rec["planning"]["why"] and "coding model" in rec["coding"]["why"]
    assert "embed" not in " ".join(r["model"] for r in rec.values())


def test_the_choice_follows_what_fits_the_computer():
    small = modelchoice.recommend(profiles(), 8 * GB, 16 * GB)                           # the 30B coder does not fit this GPU: another one is better here
    assert small["coding"]["model"] != "qwen3-coder:30b" or "partly on CPU" in small["coding"]["why"]
    only = modelchoice.recommend(profiles(["llama3.2:1b"]), 8 * GB, 16 * GB)
    assert {r["model"] for r in only.values()} == {"llama3.2:1b"}                        # one model: it does everything
    assert modelchoice.recommend([], 0, 0) == {} and modelchoice.recommend(profiles(["nomic-embed-text:latest"]), 0, 0) == {}


def test_a_model_without_tools_is_used_only_when_nothing_else_is_installed():
    rec = modelchoice.recommend(profiles(["deepseek-r1:14b"]), 24 * GB, 32 * GB)
    assert rec["planning"]["model"] == "deepseek-r1:14b" and rec["planning"]["tools"] is False


@pytest.fixture
def two(orch, monkeypatch):
    async def tags(self):
        return [{"name": "qwen3-coder:30b", "size": 19 * GB, "details": {}}, {"name": "qwen3:14b", "size": 9 * GB, "details": {}}, {"name": "llama3.2:3b", "size": 2 * GB, "details": {}}]
    monkeypatch.setattr(OllamaProvider, "list_models", tags)
    orch.put(f"/api/orchestrator/{orch.pid}/setup", json={"models": {}})                  # (the scripted fixture chose its own model: nothing chosen here)
    return orch


def view(o):
    return o.get(f"/api/orchestrator/{o.pid}").json()


def test_the_view_says_which_model_each_phase_uses_and_why_and_that_it_is_zeus_agents_choice(two):
    v = view(two)
    assert set(v["recommended"]) == {"planning", "coding", "review"} and v["recommended"]["coding"]["model"] == "qwen3-coder:30b" and v["recommended"]["coding"]["why"]
    by = {s["key"]: s for s in v["stages"]}
    assert by["requirements"]["model"] == v["recommended"]["planning"]["model"] and by["implementation"]["model"] == "qwen3-coder:30b"
    assert not any(s["model_chosen"] for s in v["stages"]) and "qwen3:14b" in v["installed"]


def test_the_owner_can_switch_a_phase_and_switch_back(two):
    assert two.put(f"/api/orchestrator/{two.pid}/setup", json={"models": {"planning": "llama3.2:3b"}}).status_code == 200
    v = view(two)
    by = {s["key"]: s for s in v["stages"]}
    assert by["requirements"]["model"] == "llama3.2:3b" and by["requirements"]["model_chosen"] and by["implementation"]["model"] == "qwen3-coder:30b" and not by["implementation"]["model_chosen"]
    two.put(f"/api/orchestrator/{two.pid}/setup", json={"models": {}})                    # back to Zeus-Agent's choice
    v = view(two)
    assert {s["key"]: s["model"] for s in v["stages"]}["requirements"] == v["recommended"]["planning"]["model"] and not any(s["model_chosen"] for s in v["stages"])


def test_a_model_you_chose_that_is_no_longer_installed_hands_the_phase_back(two, monkeypatch):
    two.put(f"/api/orchestrator/{two.pid}/setup", json={"models": {"coding": "llama3.2:3b"}})
    assert {s["key"]: s["model"] for s in view(two)["stages"]}["implementation"] == "llama3.2:3b"
    async def tags(self):
        return [{"name": "qwen3-coder:30b", "size": 19 * GB, "details": {}}]
    monkeypatch.setattr(OllamaProvider, "list_models", tags)
    v = view(two)
    assert {s["key"]: s["model"] for s in v["stages"]}["implementation"] == "qwen3-coder:30b"          # it follows the models that are installed, not a stale choice


def test_review_follows_the_coding_choice_and_a_new_model_changes_the_recommendation(two, monkeypatch):
    two.put(f"/api/orchestrator/{two.pid}/setup", json={"models": {"coding": "qwen3:14b"}})
    by = {s["key"]: s for s in view(two)["stages"]}
    assert by["verification"]["model"] == "qwen3:14b" and by["implementation"]["model"] == "qwen3:14b"
    two.put(f"/api/orchestrator/{two.pid}/setup", json={"models": {}})
    async def tags(self):
        return [{"name": "llama3.2:3b", "size": 2 * GB, "details": {}}]
    monkeypatch.setattr(OllamaProvider, "list_models", tags)
    assert {s["key"]: s["model"] for s in view(two)["stages"]}["implementation"] == "llama3.2:3b"      # the only model left is the recommendation
