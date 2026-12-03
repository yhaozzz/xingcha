from __future__ import annotations

from xingcha.core.inbox import Inbox


def test_steer_claims_at_step():
    inbox = Inbox()
    inbox.steer("a")
    inbox.steer("b")
    assert [item.text for item in inbox.claim_step()] == ["a", "b"]
    assert inbox.claim_step() == []


def test_followup_waits_for_turn():
    inbox = Inbox()
    inbox.followup("next")
    assert inbox.claim_step() == []
    assert [item.text for item in inbox.claim_turn_start()] == ["next"]


def test_turn_start_claims_steps_and_one_followup():
    inbox = Inbox()
    inbox.steer("s")
    inbox.followup("f1")
    inbox.followup("f2")
    assert [item.text for item in inbox.claim_turn_start()] == ["s", "f1"]
    assert [item.text for item in inbox.claim_turn_start()] == ["f2"]


def test_pending_count():
    inbox = Inbox()
    inbox.steer("s")
    inbox.followup("f")
    assert inbox.pending() == 2
