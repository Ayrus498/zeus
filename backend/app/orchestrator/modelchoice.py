"""Which model each phase of the Orchestrator uses, chosen by Zeus-Agent from the models that are installed: the best one for the job that fits this computer. There is no "default" for the owner to
pick; the owner can switch a phase to another model, and switch back to the recommendation. Pure: it scores profiles (agents/router.py) and says why."""
from __future__ import annotations

from ..agents.router import Profile, _placement, pick, score

ROLE_KIND = {"planning": "think", "coding": "code", "review": "code"}          # planning (requirements, designs) reasons; coding and review (verification, repair) write code
WHY = {"planning": "writes the requirements and designs: a reasoning model that can still create files", "coding": "writes the code and the tests: a coding model with tool calling",
       "review": "checks the result and repairs failures: a coding model with tool calling"}


def recommend(profiles: list[Profile], gpu_total: int, ram: int) -> dict[str, dict]:
    """{role: {"model", "why", "tools"}} for the roles it can fill. A phase writes its document with tools, so a model that cannot call tools is only chosen when nothing else is installed."""
    chat = [p for p in profiles if p.chat]
    able = [p for p in chat if p.tools] or chat
    out: dict[str, dict] = {}
    for role, kind in ROLE_KIND.items():
        p, why = pick(kind, able, gpu_total, ram)
        if p:
            out[role] = {"model": p.name, "tools": p.tools, "why": f"{WHY[role]} ({', '.join(why)})" if why else WHY[role]}
    return out


def _size_b(p: Profile) -> float:
    return p.params_b or (p.size / 1e9 / 0.6 if p.size else 0.0)           # about 0.6 GB per billion parameters at Q4


def stronger(profiles: list[Profile], current: str, role: str, gpu_total: int, ram: int, margin: float = 1.25) -> Profile | None:
    """The installed model to try when the current one keeps failing the same way: bigger than the current one by at least `margin`, able to call tools, one that fits this computer,
    and the best for the job among those. None when nothing is clearly stronger (then the failure goes to the human)."""
    cur = next((p for p in profiles if p.name == current), None)
    if cur is None:                                                          # unknown current model: nothing to compare with, so nothing is "stronger"
        return None
    cur_size = _size_b(cur)
    kind = ROLE_KIND.get(role, "code")
    best, best_s = None, -1e9
    for p in profiles:
        if p.name == current or not p.chat or not p.tools or _placement(p.size, gpu_total, ram) == "toolarge":
            continue
        if cur_size and _size_b(p) < cur_size * margin:
            continue
        s, _ = score(p, kind, gpu_total, ram)
        if s > best_s:
            best, best_s = p, s
    return best
