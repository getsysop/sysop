"""`/sitrep` routes on the tasks `/auto-build` could batch, not on every open one (`Q-816`).

Its P7 counted `status: open`, so a frontier of `user_action`, held or out-of-phase tasks was
sent to `/auto-build`, which stops with "No claimable tasks". Wade ruled the survey reuses
`/auto-build`'s whole `ready()` (2026-12-19), that its threshold counts ready tasks
(2026-12-21), and that with none ready the route goes by cause (2026-12-22).

The oracle is `/auto-build` Step 1's heredoc itself, run from the shipped skill over the same
index and locks. The survey mirrors that filter, so a change to either side alone fails here.
"""
from __future__ import annotations

import itertools
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from _heredoc_population import heredoc_containing

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "core" / "companion" / "scripts"
AUTO_BUILD = ROOT / "core" / "skills" / "auto-build" / "SKILL.md"
sys.path.insert(0, str(SCRIPTS))

import next_task as nt  # noqa: E402
import sitrep_survey as ss  # noqa: E402

FOCUS = 14.0  # a float phase number, as a live consumer's index has
DEPS = {"NODEP": [], "DONE": ["PRE-DONE"], "OPEN": ["PRE-DONE", "PRE-OPEN"],
        "DEFER": ["PRE-DEFER"], "GONE": ["NOT-IN-THE-INDEX"]}


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items()
            if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def _task(tid: str, **kw) -> dict:
    base = dict(id=tid, title="T", phase=FOCUS, status="open", effort="Low",
                blast_radius="single-file", user_action=False, on_hold_until=None,
                depends_on=[], body=f"open/{tid}.md")
    return {**base, **kw}


def _grid() -> tuple[list[dict], set[str]]:
    """One task per combination of every input `ready()` reads, and the locked ids."""
    tasks = [_task("PRE-DONE", status="done"), _task("PRE-OPEN", phase=7),
             _task("PRE-DEFER", status="deferred")]
    locked = set()
    efforts = itertools.cycle(["High", "Low", "Medium", "Unknown"])
    for status, phase, user, hold, lock, dep in itertools.product(
            ("open", "in_progress"), (FOCUS, 7), (False, True), (None, "2099-01-01"),
            (False, True), DEPS):
        tid = "-".join(["T", status[:2].upper(), "P" + str(int(phase)), "U" + str(int(user)),
                        "H" + str(int(bool(hold))), "L" + str(int(lock)), dep])
        tasks.append(_task(tid, status=status, phase=phase, user_action=user,
                           on_hold_until=hold, depends_on=DEPS[dep], effort=next(efforts)))
        if lock:
            locked.add(tid)
    return tasks, locked


def _phases(focus: float | None = FOCUS) -> list[dict]:
    return [{"number": n, "title": "P", "status": "in_progress", "current_focus": n == focus}
            for n in (7, FOCUS)]


def _repo(tmp_path: Path, tasks: list[dict], locked: set[str] = frozenset(),
          phases: list[dict] | None = None) -> Path:
    root = tmp_path / "consumer"
    (root / "tasks").mkdir(parents=True)
    locks = root / "sysop" / "runtime" / "locks"
    locks.mkdir(parents=True)
    (root / "tasks" / "index.yml").write_text(yaml.safe_dump(
        {"schema_version": 2, "phases": _phases() if phases is None else phases,
         "tasks": tasks}), encoding="utf-8")
    for tid in locked:
        # The field differs from the file name on purpose: /auto-build reads the name.
        (locks / f"{tid}.lock").write_text(f"task_id: NOT-{tid}\nbranch: feat/x\n",
                                           encoding="utf-8")
    for args in (["init", "-q", "-b", "main"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
                  "--allow-empty", "-m", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True, env=_env())
    return root


def _auto_build(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-", ""], cwd=root, env=_env(), text=True,
                          input=heredoc_containing(AUTO_BUILD, "inflight_verdict = {}"),
                          capture_output=True)


def _batchable(root: Path) -> list[str]:
    r = _auto_build(root)
    assert r.returncode == 0, r.stdout + r.stderr
    return [ln.split("\t")[0] for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]


def _surveyed(root: Path, monkeypatch) -> ss.Survey:
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(root)
    return ss.run_survey()


@pytest.fixture(scope="module")
def grid(tmp_path_factory) -> tuple[Path, list[str]]:
    """The whole grid as a repository, and what `/auto-build` batches from it. Read-only."""
    root = _repo(tmp_path_factory.mktemp("grid"), *_grid())
    return root, _batchable(root)


def test_the_survey_and_auto_build_read_the_same_ready_tasks(grid):
    """The set, over every combination of the filter's inputs, through the survey's own
    index and lock readers. `run_survey`'s wiring of the two is the next test: over the grid
    it would shell git for each of 80 locks."""
    root, expected = grid
    assert set(expected) == {"T-OP-P14-U0-H0-L0-NODEP", "T-OP-P14-U0-H0-L0-DONE"}, expected
    phases, unreadable = [], []
    index = ss._read_index(root, unreadable, phases)
    locks = ss._read_locks(root, unreadable)
    assert len(locks) == len(_grid()[1]) and unreadable == []
    assert ss._frontier(index, phases, {lk.path.stem for lk in locks}).ready == expected


@pytest.mark.parametrize("user", [False, True])
def test_the_order_is_the_one_the_other_readers_use(tmp_path, user):
    """Unblocker, then effort, then id: here each key alone gives a different order. Row `7c`
    names the first of `human`, so its order decides which step a person is sent to."""
    efforts = {"A": "High", "B": "Medium", "C": "Low", "D": "Low", "E": "Unknown", "Z": "High"}
    tasks = [_task(tid, effort=e, user_action=user) for tid, e in efforts.items()]
    tasks += [_task("KID", depends_on=["Z"]), _task("OTHER-KID", phase=7, depends_on=["A"])]
    f = ss._frontier({t["id"]: t for t in reversed(tasks)}, _phases(), set())
    expected = ["Z", "C", "D", "B", "A", "E"]
    if user:
        assert f.human == expected and f.ready == []
        assert expected == [t["id"] for t in nt.pick_next_task({"tasks": tasks}, set(), FOCUS)[1]]
    else:
        assert f.ready == expected == _batchable(_repo(tmp_path, tasks))


def test_run_survey_reads_a_lock_by_its_file_name_as_auto_build_does(tmp_path, monkeypatch):
    root = _repo(tmp_path, [_task("GO"), _task("TAKEN"), _task("LANE", phase=7)], {"TAKEN"})
    f = _surveyed(root, monkeypatch).frontier
    assert f.ready == _batchable(root) == ["GO"]
    assert f.focus == FOCUS and f.waits == {"locked": 1, "in another phase": 1}


@pytest.mark.parametrize("field, value", [
    ("user_action", False), ("on_hold_until", None), ("phase", FOCUS), ("status", "open"),
    ("depends_on", []),
])
def test_the_parity_can_fail(grid, field, value):
    """The control: blind the survey to one input and the two sets differ."""
    tasks, locked = _grid()
    index = {t["id"]: {**t, field: value} for t in tasks}
    assert set(ss._frontier(index, _phases(), locked).ready) != set(grid[1])


def test_the_human_pool_is_next_tasks_user_action_pool():
    """`human` is what a cleared flag makes ready: a held, locked, blocked or out-of-phase
    `user_action` task is not in it. `/next-task` lists the same tasks to the human."""
    tasks, locked = _grid()
    index = {t["id"]: t for t in tasks}
    f = ss._frontier(index, _phases(), locked)
    pool = [t["id"] for t in nt.pick_next_task({"tasks": tasks}, locked, FOCUS)[1]]
    assert f.human == pool == ["T-OP-P14-U1-H0-L0-DONE", "T-OP-P14-U1-H0-L0-NODEP"]
    for tid in f.human:
        cleared = {**index, tid: {**index[tid], "user_action": False}}
        assert tid in ss._frontier(cleared, _phases(), locked).ready


@pytest.mark.parametrize("flag", ["yes", 1, "false"])
def test_a_flag_the_clear_command_refuses_is_not_a_human_step(flag):
    """`clear_user_action.py` clears only `true`; naming it here would loop."""
    f = ss._frontier({"A": _task("A", user_action=flag)}, _phases(), set())
    assert (f.ready, f.human) == ([], [])
    assert f.waits == {"with a `user_action` that is not a boolean": 1}


def test_a_non_mapping_phase_entry_is_skipped(tmp_path):
    root = _repo(tmp_path, [_task("GO")], phases=["junk", 7, *_phases()])
    phases: list = []
    assert set(ss._read_index(root, [], phases)) == {"GO"} and phases == _phases()


def test_every_open_task_is_counted_once():
    tasks, locked = _grid()
    f = ss._frontier({t["id"]: t for t in tasks}, _phases(), locked)
    is_open = [t for t in tasks if t["status"] == "open"]
    assert len(f.ready) + len(f.human) + sum(f.waits.values()) == len(is_open)
    assert f.waits["in another phase"] == sum(t["phase"] != FOCUS for t in is_open)
    assert set(f.waits) == {"in another phase", "on hold", "locked", "blocked by a dependency"}


@pytest.mark.parametrize("deps", ["PRE-DONE", 5, True, {"PRE-DONE": 1}, [["PRE-DONE"]], [None]])
def test_a_malformed_depends_on_never_crashes_the_survey(deps):
    """`/auto-build` refuses or crashes on some of these; a read-only report must not."""
    f = ss._frontier({"PRE-DONE": _task("PRE-DONE", status="done"),
                      "A": _task("A", depends_on=deps)}, _phases(), set())
    assert f.ready == ([] if deps != {"PRE-DONE": 1} else ["A"])


# ── the route ────────────────────────────────────────────────────


def _rec(root: Path, monkeypatch) -> ss.Recommendation:
    s = _surveyed(root, monkeypatch)
    assert s.tasks == [], "a lock or claim would route before P7"
    rec = ss._recommended_next(s)
    assert rec is not None
    return rec


HELD = _task("HELD", on_hold_until="upstream release")
ASK = _task("ASK", user_action=True)
ELSEWHERE = [_task(f"OTHER-{i}", phase=7) for i in range(6)]


def test_open_tasks_that_are_not_ready_do_not_reach_the_threshold(tmp_path, monkeypatch):
    """The live shape: many open tasks, few ready. It was `/roadmap` on the open count."""
    rec = _rec(_repo(tmp_path, ELSEWHERE + [HELD, ASK, _task("GO")]), monkeypatch)
    assert rec.command == "/auto-build" and rec.clear_nudge is True
    assert rec.reason.startswith("1 task(s) ready")
    assert rec.detail_lines == ["ready: GO"]


def test_a_deep_frontier_goes_to_roadmap(tmp_path, monkeypatch):
    """Open tasks that are not ready sort first and are neither counted nor sampled."""
    root = _repo(tmp_path, [HELD, ASK] + [_task(f"GO-{i}") for i in range(5)])
    rec = _rec(root, monkeypatch)
    assert rec.command == "/roadmap" and rec.clear_nudge is False
    assert rec.reason.startswith("5 tasks are ready")
    assert rec.detail_lines == ["ready: GO-0, GO-1, GO-2, +2 more"]


def test_nothing_ready_names_the_task_waiting_only_on_a_person(tmp_path, monkeypatch):
    """`HOLDASK` sorts first but clearing its flag would leave it on hold."""
    root = _repo(tmp_path, ELSEWHERE + [
        _task("A-HOLDASK", user_action=True, on_hold_until="later"),
        _task("A-DEPASK", user_action=True, depends_on=["HELD"]), HELD, ASK])
    assert _batchable(root) == []
    rec = _rec(root, monkeypatch)
    assert rec.command == ("do ASK's human step, then "
                           "python3 sysop/scripts/clear_user_action.py ASK")
    assert rec.clear_nudge is False
    assert rec.detail_lines[0] == "waiting on a human step: ASK"
    assert "6 in another phase" in rec.detail_lines[1]


def test_the_first_human_task_is_named_and_the_others_listed(tmp_path, monkeypatch):
    """No other open task here, so the arm cannot depend on one."""
    root = _repo(tmp_path, [_task("B", user_action=True, effort="High"),
                            _task("C", user_action=True), _task("A", user_action=True)])
    rec = _rec(root, monkeypatch)
    assert rec.command.startswith("do A's human step") and rec.command.endswith(" A")
    assert rec.detail_lines == ["waiting on a human step: A, C, B"]


def test_an_integer_task_id_does_not_crash_the_report(tmp_path, monkeypatch):
    assert _rec(_repo(tmp_path, [_task(41)]), monkeypatch).detail_lines == ["ready: 41"]


NEXT_TASK = "pick up a new task with /next-task"


@pytest.mark.parametrize("tasks, offered", [
    ([_task("GO")], True), ([HELD], False), ([ASK], False), ([], False)])
def test_the_suggested_order_offers_next_task_only_when_a_task_is_ready(
        tmp_path, monkeypatch, tasks, offered):
    """The same report must not say nothing is ready and then to pick up a task."""
    text = ss.render_text(_surveyed(_repo(tmp_path, tasks), monkeypatch))
    assert "no active Sysop work" in text
    assert (NEXT_TASK in text) is offered


def test_running_the_named_command_makes_the_task_ready(tmp_path, monkeypatch):
    """The route is followed to its end: the clear, then the survey again."""
    root = _repo(tmp_path, [HELD, ASK])
    command = _rec(root, monkeypatch).command.split("then ", 1)[1].split()
    assert command[:2] == ["python3", "sysop/scripts/clear_user_action.py"]
    r = subprocess.run([sys.executable, str(SCRIPTS / "clear_user_action.py"), *command[2:]],
                       cwd=root, env=_env(), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _batchable(root) == ["ASK"]
    assert _rec(root, monkeypatch).command == "/auto-build"


def test_nothing_ready_and_no_human_step_goes_to_roadmap(tmp_path, monkeypatch):
    root = _repo(tmp_path, ELSEWHERE[:2] + [HELD, _task("BLOCKED", depends_on=["HELD"])])
    assert _batchable(root) == []
    rec = _rec(root, monkeypatch)
    assert rec.command == "/roadmap" and rec.clear_nudge is False
    assert "nothing is ready for /auto-build" in rec.reason
    (line,) = rec.detail_lines
    assert line.startswith("open tasks not ready: ")
    for part in ("2 in another phase", "1 on hold", "1 blocked by a dependency"):
        assert part in line


@pytest.mark.parametrize("phases", [_phases(None), []])
def test_no_current_focus_phase_is_named_and_never_auto_build(tmp_path, monkeypatch, phases):
    root = _repo(tmp_path, [_task("GO"), ASK], phases=phases)
    assert _auto_build(root).returncode == 2, "/auto-build stops without a focus phase"
    rec = _rec(root, monkeypatch)
    assert rec.command == "/roadmap"
    assert "no phase in tasks/index.yml has `current_focus: true`" in rec.reason
    assert rec.detail_lines == ["open: ASK, GO"]


def test_no_open_task_is_still_idle(tmp_path, monkeypatch):
    s = _surveyed(_repo(tmp_path, [_task("DONE", status="done")]), monkeypatch)
    assert ss._recommended_next(s) is None


def test_the_json_open_list_keeps_its_meaning(tmp_path, monkeypatch):
    """`open_roadmap_ids` is a frozen key: every open task, ready or not."""
    s = _surveyed(_repo(tmp_path, [HELD, ASK, _task("GO")]), monkeypatch)
    assert s.open_roadmap_ids == ["ASK", "GO", "HELD"]


def test_a_survey_built_without_a_frontier_does_not_offer_auto_build():
    s = ss.Survey(timestamp=datetime(2026, 12, 22, tzinfo=timezone.utc), main_root=Path("/x"),
                  head_short="a", tasks=[], review_batches=[], discrepancies=[], stale_days=7,
                  open_roadmap_ids=["GO"])
    assert ss._recommended_next(s).command == "/roadmap"


# ── the skill's table ────────────────────────────────────────────


def test_the_routing_table_has_the_four_rows():
    text = (ROOT / "core/skills/sitrep/SKILL.md").read_text(encoding="utf-8")
    rows = {ln.split("|")[1].strip(): [c.strip() for c in ln.strip().strip("|").split("|")]
            for ln in text.splitlines() if ln.startswith("| 7")}
    assert list(rows) == ["7a", "7b", "7c", "7d"]
    assert "**> 4** ready" in rows["7a"][1] and rows["7a"][2].startswith("`/roadmap`")
    assert "**1–4** ready" in rows["7b"][1] and rows["7b"][2].startswith("`/auto-build`")
    assert "clear_user_action.py <ID>" in rows["7c"][2]
    assert "none ready" in rows["7c"][1] and "none ready" in rows["7d"][1] and rows["7d"][2].startswith("`/roadmap`")
    assert [r[3] for r in rows.values()] == ["no", "yes", "no", "no"]
