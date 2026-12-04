"""The plan check: code, not a model, tells the planning phases what is missing before the next phase builds on it.

The planning documents carry stable IDs: requirements `FR-n` / `NFR-n` (01-srs.md), test cases `TC-n` (planned in 04-lld.md, written up in 06-test-plan.md). The check finds orphans:
a requirement without an acceptance criterion, a vague non-functional requirement, a requirement the system specification never traces, a functional requirement without a planned test
case, a test case that covers nothing, a planned test case the test plan dropped. `check` returns an empty string when the plan is complete, otherwise one short message the agent is sent
back with (the same self-fixing loop every phase has). A document without any IDs (a project made before the check existed) is not failed for what it never promised."""
from __future__ import annotations

import re

ID = re.compile(r"\b(NFR|FR|TC)-(\d+)\b")
DEFINES = re.compile(r"^\s*(?:[-*+]\s+|\|\s*|#{1,6}\s+|\d+[.)]\s+)?[*_`]*\s*((?:NFR|FR|TC)-\d+)\b")      # a line that begins with an ID (list item, table row, heading) defines it
HEADING = re.compile(r"^\s*#{1,2}\s")
CRITERION = re.compile(r"(?i)\bacceptance\b|\bgiven\b|\bwhen\b[^.\n]{0,200}\bshall\b|\bshall\b[^.\n]{0,200}\bwithin\b|\bexpected\b")
VAGUE = re.compile(r"(?i)\b(fast|quick(?:ly)?|user[- ]friendly|easy|easily|intuitive|scalable|robust|efficient(?:ly)?|performant|high[- ]performance|lightweight)\b")
SHOW = 8                                                                                     # how many items one message names


def blocks(text: str, kind: str) -> dict[str, str]:
    """The IDs of one kind defined in a document (`FR`, `NFR`, `TC`) with the text that belongs to each, up to the next definition or top-level heading. A repeated ID keeps its first text."""
    out: dict[str, str] = {}
    cur: str | None = None
    for line in text.splitlines():
        m = DEFINES.match(line)
        if m:
            cur = m.group(1)
            if cur.split("-")[0] != kind:
                cur = None
            elif cur not in out:
                out[cur] = line
            continue
        if HEADING.match(line):
            cur = None
        elif cur:
            out[cur] += "\n" + line
    return out


def duplicates(text: str, kinds: tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    dup: list[str] = []
    for line in text.splitlines():
        m = DEFINES.match(line)
        if m and m.group(1).split("-")[0] in kinds:
            if m.group(1) in seen:
                dup.append(m.group(1))
            seen.add(m.group(1))
    return list(dict.fromkeys(dup))


def requirement_ids(srs: str) -> tuple[list[str], list[str]]:
    """(functional, non-functional) IDs defined in the specification, in order."""
    return list(blocks(srs, "FR")), list(blocks(srs, "NFR"))


def _num(i: str) -> int:
    return int(i.rsplit("-", 1)[1])


def _names(items: list[str]) -> str:
    items = sorted(dict.fromkeys(items), key=lambda i: (i.split("-")[0], _num(i)))
    return ", ".join(items[:SHOW]) + (f" and {len(items) - SHOW} more" if len(items) > SHOW else "")


def _srs(text: str) -> list[str]:
    fr, nfr = blocks(text, "FR"), blocks(text, "NFR")
    if not fr and not nfr:
        return ["the requirements have no IDs: number them FR-1, FR-2 ... (functional) and NFR-1 ... (non-functional), one per line or list item, each starting with its ID"]
    problems = []
    if dup := duplicates(text, ("FR", "NFR")):
        problems.append(f"an ID is defined twice ({_names(dup)}): every requirement has its own ID")
    if not fr:
        problems.append("there is no functional requirement (FR-1 ...)")
    if no := [i for i, b in fr.items() if not CRITERION.search(b)]:
        problems.append(f"no acceptance criterion for {_names(no)}: write what a test can check, as 'Acceptance: Given ..., when ..., then ...' under each")
    if vague := [i for i, b in nfr.items() if VAGUE.search(b) and not re.search(r"\d", b.replace(i, "", 1))]:
        problems.append(f"{_names(vague)} uses a vague word without a number: say how fast, how many, how long (a measurable limit)")
    return problems


def _trace(srs: str, spec: str) -> list[str]:
    fr, nfr = requirement_ids(srs)
    wanted = fr + nfr
    if not wanted:
        return []
    mentioned = {f"{a}-{b}" for a, b in ID.findall(spec)}
    missing = [i for i in wanted if i not in mentioned]
    return [f"the system specification does not trace {_names(missing)} to a component (section 5: one line per requirement ID, naming the component that satisfies it)"] if missing else []


def _cases(srs: str, lld: str) -> list[str]:
    fr, nfr = requirement_ids(srs)
    known = set(fr) | set(nfr)
    if not fr:
        return []
    cases = blocks(lld, "TC")
    if not cases:
        return ["the detailed design has no test case plan: add the section '7. Test case plan' with one TC-n per case (TC-1 | requirement it covers | steps | expected result)"]
    problems = []
    if dup := duplicates(lld, ("TC",)):
        problems.append(f"a test case ID is defined twice ({_names(dup)})")
    covered: set[str] = set()
    orphan, unknown = [], []
    for tc, b in cases.items():
        refs = {f"{a}-{n}" for a, n in ID.findall(b) if a != "TC"}
        covered |= refs & known
        if not refs:
            orphan.append(tc)
        elif refs - known:
            unknown.append(f"{tc} cites {_names(sorted(refs - known))}")
    if orphan:
        problems.append(f"{_names(orphan)} covers no requirement: name the FR/NFR ID each test case checks")
    if unknown:
        problems.append("a test case cites a requirement that does not exist (" + "; ".join(unknown[:SHOW]) + ")")
    if none := [i for i in fr if i not in covered]:
        problems.append(f"no planned test case for {_names(none)}: add at least one TC-n for each functional requirement")
    return problems


def _results(srs: str, lld: str, plan: str) -> list[str]:
    planned = list(blocks(lld, "TC"))
    mentioned = {f"{a}-{b}" for a, b in ID.findall(plan)}
    problems = []
    if lost := [t for t in planned if t not in mentioned]:
        problems.append(f"the planned test cases {_names(lost)} are missing from the test plan: write each up under its own ID (or say 'dropped: <reason>' beside it)")
    fr, _ = requirement_ids(srs)
    if lost := [i for i in fr if i not in mentioned]:
        problems.append(f"the coverage matrix does not list {_names(lost)}: every functional requirement needs a row with its test IDs")
    return problems


def check(n: int, docs: dict[str, str], lenient: bool = False) -> str:
    """The problems of the plan document of phase `n` (1 requirements, 2 system design, 4 detailed design, 6 test plan), or "". `docs` maps a file name to its text. `lenient`: the earlier
    version of the document had no IDs (a change request on an older project is not failed for the numbering it never had)."""
    srs, spec, lld, plan = (docs.get(k) or "" for k in ("01-srs.md", "02-system-spec.md", "04-lld.md", "06-test-plan.md"))
    if n == 1:
        problems = [] if lenient else _srs(srs)
    elif n == 2:
        problems = _trace(srs, spec)
    elif n == 4:
        problems = _cases(srs, lld)
    elif n == 6:
        problems = _results(srs, lld, plan) if blocks(lld, "TC") or requirement_ids(srs)[0] else []
    else:
        problems = []
    return ("The plan is incomplete: " + "; ".join(problems) + ".") if problems else ""


def _line(text: str) -> str:
    first = re.sub(r"^\s*(?:[-*+]\s+|\|\s*|#{1,6}\s+|\d+[.)]\s+)?[*_`]*\s*(?:NFR|FR|TC)-\d+\s*[*_`]*\s*[:|.-]?\s*", "", text.splitlines()[0] if text else "")
    return first.strip(" |*_`")[:140]


def summary(docs: dict[str, str]) -> dict:
    """The plan as the UI shows it: every requirement with whether it has an acceptance criterion, where the system specification traces it, which planned test cases cover it and whether the
    test plan writes it up; every test case with the requirements it covers; and the open gaps of each planning phase (what `check` would say). Read-only, for display."""
    srs, spec, lld, plan = (docs.get(k) or "" for k in ("01-srs.md", "02-system-spec.md", "04-lld.md", "06-test-plan.md"))
    fr, nfr, tcs = blocks(srs, "FR"), blocks(srs, "NFR"), blocks(lld, "TC")
    ids = set(fr) | set(nfr)
    refs = {t: sorted({f"{a}-{n}" for a, n in ID.findall(b) if a != "TC"} & ids, key=_num) for t, b in tcs.items()}
    in_spec = {f"{a}-{b}" for a, b in ID.findall(spec)}
    in_plan = {f"{a}-{b}" for a, b in ID.findall(plan)}
    reqs = [{"id": i, "kind": "functional" if i in fr else "non-functional", "text": _line(b), "criterion": bool(CRITERION.search(b)) if i in fr else (not VAGUE.search(b) or bool(re.search(r"\d", b.replace(i, "", 1)))),
             "traced": i in in_spec, "cases": [t for t, r in refs.items() if i in r], "written_up": i in in_plan} for i, b in {**fr, **nfr}.items()]
    cases = [{"id": t, "text": _line(b), "covers": refs[t], "written_up": t in in_plan} for t, b in tcs.items()]
    gaps = {str(n): g for n in (1, 2, 4, 6) if (g := check(n, docs))}
    return {"requirements": reqs, "cases": cases, "gaps": gaps, "has_ids": bool(ids)}
