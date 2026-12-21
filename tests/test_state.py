"""System 1's view of the session: what every ask's state keeps of a long conversation."""

from drexcules.state import EARLIER_USERS, LATEST_USERS, SHOWN_ENTRIES, Entry, Timeline


def session(*entries: tuple[str, str, str]) -> Timeline:
    timeline = Timeline(start=0.0)
    timeline.entries = [Entry(float(i), kind, text, label) for i, (kind, text, label) in enumerate(entries)]
    return timeline


def steps(n: int) -> list[tuple[str, str, str]]:
    return [("step", f"step {i}", "run") for i in range(n)]


def test_the_state_keeps_the_agents_question_that_the_users_latest_message_answers():
    """21 Dec 2026: the agent asked "Shall I merge it?", the user asked for one more fix in the same PR, and once the
    question was out of the window the work ended on the fix."""
    timeline = session(
        ("user", "make the theme gold", ""),
        ("say", "Pushed to PR 95. Shall I merge it?", "answer"),
        ("say", "Working on it: step 3", "System 1's status"),
        ("user", "also in same PR make the lines thicker", ""),
        *steps(SHOWN_ENTRIES),
    )
    state = timeline.render("now")
    head = state.split("THE SESSION SO FAR")[0]
    assert "THE AGENT'S LAST MESSAGE TO THE USER BEFORE THEIR LATEST ONE\nPushed to PR 95. Shall I merge it?" in head
    assert "Working on it" not in state
    assert "Shall I merge it?" not in timeline.render("now", recent=8)  # a state about the moment stays brief


def test_the_agents_last_message_is_not_shown_twice_or_before_any_reply():
    in_window = session(("user", "fix it", ""), ("say", "Fixed. Merge it?", "answer"), ("user", "yes", ""))
    assert in_window.render("now").count("Merge it?") == 1
    first = session(("user", "fix it", ""), *steps(SHOWN_ENTRIES))
    assert "THE AGENT'S LAST MESSAGE" not in first.render("now")


def test_the_state_keeps_the_users_earlier_messages_short():
    """An instruction for the whole session ("after done open and merge the PR for me") was message 2 of 18."""
    n = LATEST_USERS + EARLIER_USERS + 2
    timeline = session(*[("user", f"message {i} " + "x" * 400, "") for i in range(n)])
    head = timeline.render("now").split("THE SESSION SO FAR")[0]
    assert "message 0 " not in head and "message 1 " not in head and "message 2 " in head
    assert f'message {n - LATEST_USERS} {"x" * 400}"' in head  # the latest ones in full
    assert f'message 2 {"x" * 400}"' not in head  # the earlier ones clipped
    brief = timeline.render("now", recent=8).split("THE SESSION SO FAR")[0]
    assert f"message {n - LATEST_USERS - 1} " not in brief and f"message {n - LATEST_USERS} " in brief
