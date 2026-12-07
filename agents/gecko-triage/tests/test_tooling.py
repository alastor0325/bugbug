import pytest
from agent_tools.registry import ToolError
from conftest import (
    BOT_ACCOUNT,
    BUG,
    NOW,
    _comment,
    _recorder,
    _update,
    with_needinfo,
)
from hackbot_agents.gecko_triage import agent, tooling
from hackbot_agents.gecko_triage.state import TriageState

OWNER = "owner@example.com"
FAILURES = ["profiler-cli refused profile.json.gz"]


def _owner_flag():
    return {"name": "needinfo", "status": "?", "requestee": OWNER, "new": True}


@pytest.fixture
def commented(bug_new, comments_new):
    """A state with no open needinfo on the owner, and a recorder with the run's comment."""
    state = TriageState(bug=bug_new, comments=comments_new, now=NOW)
    rec = _recorder(state)
    _comment(rec)
    return state, rec


def test_a_failure_adds_the_owner_to_the_runs_update(commented):
    state, rec = commented
    _update(rec, {"priority": "P3"})
    assert tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    updates = [a for a in rec.actions if a["type"] == "bugzilla.update_bug"]
    assert len(updates) == 1
    assert updates[0]["params"]["changes"]["flags"] == [_owner_flag()]


def test_a_failure_gets_its_own_update_when_the_run_has_none(commented):
    state, rec = commented
    assert tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    updates = [a for a in rec.actions if a["type"] == "bugzilla.update_bug"]
    assert [u["params"]["changes"] for u in updates] == [{"flags": [_owner_flag()]}]


def test_no_failure_no_owner_or_no_comment_asks_nobody(commented):
    state, rec = commented
    assert not tooling.ask_tooling_owner(rec, BUG, state, [], OWNER)
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, None)
    silent = _recorder(state)
    assert not tooling.ask_tooling_owner(silent, BUG, state, FAILURES, OWNER)
    assert [a["type"] for a in rec.actions] == ["bugzilla.add_comment"]
    assert silent.actions == []


def test_an_owner_with_an_open_needinfo_is_not_asked_again(bug_new, comments_new):
    bug = with_needinfo(dict(bug_new), OWNER, setter="person@example.com")
    state = TriageState(bug=bug, comments=comments_new, now=NOW)
    rec = _recorder(state)
    _comment(rec)
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    assert [a["type"] for a in rec.actions] == ["bugzilla.add_comment"]


def test_an_owner_the_run_already_asked_is_not_added_twice(bug_new, comments_new):
    bug = dict(bug_new, cc=[*bug_new.get("cc", ()), OWNER])
    state = TriageState(bug=bug, comments=comments_new, now=NOW)
    rec = _recorder(state)
    _comment(rec)
    _update(rec, {"flags": [{"name": "needinfo", "status": "?", "requestee": OWNER}]})
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    assert rec.actions[-1]["params"]["changes"]["flags"] == [_owner_flag()]


def test_an_owner_the_needinfo_rules_refuse_is_skipped(commented):
    state, rec = commented
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, BOT_ACCOUNT)
    assert [a["type"] for a in rec.actions] == ["bugzilla.add_comment"]


def test_an_owner_off_the_bug_and_the_team_lists_is_asked(commented):
    state, rec = commented
    assert OWNER not in state.askable
    assert tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    assert rec.actions[-1]["params"]["changes"] == {"flags": [_owner_flag()]}


def test_the_model_may_not_ask_the_owner_before_the_run_ends(commented):
    _, rec = commented
    with pytest.raises(ToolError):
        _update(
            rec, {"flags": [{"name": "needinfo", "status": "?", "requestee": OWNER}]}
        )


def test_the_bot_is_never_the_owner_also_with_an_update(commented):
    state, rec = commented
    _update(rec, {"priority": "P3"})
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, BOT_ACCOUNT)
    assert "flags" not in rec.actions[-1]["params"]["changes"]


def test_a_full_update_gets_no_owner(bug_new, comments_new):
    asks = [f"p{i}@example.com" for i in range(3)]
    bug = dict(bug_new, cc=[*bug_new.get("cc", ()), *asks])
    state = TriageState(bug=bug, comments=comments_new, now=NOW)
    rec = _recorder(state)
    _comment(rec)
    _update(
        rec,
        {"flags": [{"name": "needinfo", "status": "?", "requestee": a} for a in asks]},
    )
    assert not tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    flags = rec.actions[-1]["params"]["changes"]["flags"]
    assert [f["requestee"] for f in flags] == asks


def test_no_failure_list_asks_nobody(commented):
    state, rec = commented
    assert not tooling.ask_tooling_owner(rec, BUG, state, None, OWNER)
    assert [a["type"] for a in rec.actions] == ["bugzilla.add_comment"]


def test_the_owners_own_update_says_which_tools_failed(commented):
    state, rec = commented
    failures = ["profiler-cli refused profile.json.gz", "ffmpeg missing"]
    assert tooling.ask_tooling_owner(rec, BUG, state, failures, OWNER)
    reasoning = rec.list_actions()[-1]["reasoning"]
    assert "profiler-cli refused profile.json.gz; ffmpeg missing" in reasoning


@pytest.mark.parametrize(
    "make",
    [
        agent.make_investigator,
        agent.make_bug_investigator,
        agent.make_spec_checker,
        lambda: agent.make_duplicate_hunter(()),
        agent.make_close_verifier,
    ],
)
def test_each_subagent_reports_a_failure_of_our_tools(make):
    prompt = " ".join(make().prompt.split())
    assert "If one of our tools fails" in prompt
    assert "name the tool and what failed in your answer" in prompt


def test_a_shared_update_says_which_tools_failed(commented):
    state, rec = commented
    _update(rec, {"priority": "P3"})
    assert tooling.ask_tooling_owner(rec, BUG, state, FAILURES, OWNER)
    reasoning = rec.list_actions()[-1]["reasoning"]
    assert reasoning.startswith("rule Y ")
    assert "Our tools failed: profiler-cli refused profile.json.gz." in reasoning
