"""The person asked to check our tools when a run's tools fail.

The model lists each failure of our tools in the plan's `tool_failures`, and the agent's
`tooling_owner` (in `shared/people.toml`) gets a needinfo with the run's comment.
"""

from __future__ import annotations

from agent_tools.registry import ToolError
from hackbot_runtime.actions import ActionsRecorder

from .actions_view import (
    UPDATE_BUG,
    action_params,
    comment_texts,
    needinfo_requestees,
    updates,
)
from .config import MAX_NEEDINFOS
from .state import TriageState


def ask_tooling_owner(
    recorder: ActionsRecorder,
    bug: int,
    state: TriageState,
    failures: list[str] | None,
    owner: str | None,
) -> bool:
    """Needinfo ``owner`` for the ``failures`` of our tools; say whether it did.

    The needinfo goes with the run's comment, in the run's first update of the bug or in
    a new one. Nobody is asked twice.
    """
    if not failures or not owner:
        return False
    if not comment_texts(recorder.actions) or owner in state.bot_logins:
        return False
    found = updates(recorder.actions, bug)
    asked = {r for u in found for r in needinfo_requestees(u.changes)}
    if owner in asked or owner in {n.requestee for n in state.open_needinfos}:
        return False
    flag = {"name": "needinfo", "status": "?", "requestee": owner}
    note = f"Our tools failed: {'; '.join(failures)}. Asks the tooling owner to check them."
    if found:
        # Hackbot merges a bug's updates with later fields winning, so the request goes
        # in the run's first update. A change made here skips the record hook, which
        # adds `new` to each request.
        changes = found[0].changes
        if len(needinfo_requestees(changes)) >= MAX_NEEDINFOS:
            return False
        changes["flags"] = [*(changes.get("flags") or ()), {**flag, "new": True}]
        action = next(
            a for a in recorder.actions if action_params(a).get("changes") is changes
        )
        action["reasoning"] = f"{action.get('reasoning') or ''} {note}".strip()
        return True
    # The record hook accepts the owner only from here, not from the model's turn.
    state.tooling_owner = owner
    try:
        recorder.record(
            UPDATE_BUG,
            {"bug_id": bug, "changes": {"flags": [flag]}},
            reasoning=note,
        )
    except ToolError:
        # The needinfo rules refuse the owner.
        return False
    return True
