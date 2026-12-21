"""The optional tree walk stays readable and replayable in the decisions pane."""

from rich.cells import cell_len

from drexcules.abilities.search.locate.trace import Ranked, SearchNode, SearchTrace, Vote
from drexcules.tui.search_view import SearchPanel, SearchState, card, compare, fit, header, leaderboard, stats, tree
from test_tui import app_on


def traces():
    names = ["src/billing/金额处理.py", "src/billing/parse.py", "src/legacy/parse.py"]

    def point(phase, elapsed_ms, **fields):
        return SearchTrace(
            search="abc",
            question="How is money parsed?",
            scope="src/billing",
            phase=phase,
            elapsed_ms=elapsed_ms,
            asks=elapsed_ms // 100,
            judged=11,
            files_budget=100,
            opened_budget=24,
            files=3,
            opened=2,
            file_cut=0.22,
            cost_usd=0.0005,
            **fields,
        )

    root = SearchNode(id="root", kind="root", label="src", detail="10 files", state="opened", cut=0.2)
    branch = SearchNode(id="billing", parent="root", kind="folder", label="src/billing", state="opened", score=0.89)
    files = [
        SearchNode(
            id="f:" + path,
            parent="billing" if index < 2 else "root",
            kind="file",
            label=path,
            state="kept" if index < 2 else "pruned",
            score=score,
        )
        for index, (path, score) in enumerate(zip(names, [0.83, 0.98, 0.03], strict=True))
    ]
    sym = SearchNode(id="p1", parent=files[0].id, kind="part", label="def parse_usd", state="reading", score=0.97)
    yield point("descend", 130, nodes=[root, branch, *files])
    yield point("read", 830, nodes=[sym])
    yield point(
        "compare",
        1100,
        nodes=[sym.model_copy(update={"state": "read", "read": 0.91})],
        votes=[
            Vote(order=names[:2], probabilities={names[0]: 0.84, names[1]: 0.16}),
            Vote(order=names[:2][::-1], probabilities={names[1]: 0.22, names[0]: 0.78}),
        ],
    )
    yield point(
        "done",
        1450,
        nodes=[
            files[0].model_copy(update={"state": "chosen", "final": 0.91}),
            files[1].model_copy(update={"state": "kept", "final": 0.38}),
        ],
        ranking=[Ranked(path=names[0], score=0.91, where="parse_usd · L8–19"), Ranked(path=names[1], score=0.38)],
        finished=True,
    )


def test_updates_keep_one_node_per_id_and_move_the_winner_up():
    state = SearchState("abc", "Where?")
    first, reading, choices, final = traces()
    state.merge(first, 0.0)
    leader = state.order[0]
    assert state.nodes[leader].label.endswith("/parse.py")
    state.merge(reading, 0.1)
    state.merge(choices, 0.2)
    assert state.nodes[state.feed[0]].read == 0.91
    assert state.live
    state.merge(final, 0.3)
    assert state.finished and not state.live
    assert [state.nodes[n].label for n in state.order[:2]] == [r.path for r in final.ranking]
    assert state.moves[leader][0] == -1
    assert state.children["billing"] == ["f:src/billing/金额处理.py", "f:src/billing/parse.py"]
    for _ in range(20):
        state.ease()
    assert not state.moving
    assert state.shown[leader] == 0.98


def test_unicode_paths_do_not_push_evidence_off_a_narrow_screen():
    state = SearchState("abc", "Where?", scope="src/billing")
    for t in traces():
        state.merge(t, 0)
    for width in (32, 40, 48, 68, 116):
        rows, hidden = tree(state, width, 1, 0, True, 20)
        assert not hidden
        result = leaderboard(state, width, 1)
        votes = compare(state, width)
        assert "0.91" in rows.plain
        assert "0.91" in result.plain and "0.81" in votes.plain
        assert "ranked" in header(state, width, 0, False).plain
        for block in [rows, result, votes, stats(state, width), header(state, width, 0, False), card(state, 0, width)]:
            for line in block.plain.splitlines():
                assert cell_len(line) <= width, (width, line)
        assert ".py" in card(state, 0, width).plain
    assert fit("src/billing/金额处理.py", 8, keep_end=True).endswith("处理.py")
    assert cell_len(fit("金额处理.py", 5)) <= 5


def test_tree_can_expand_and_recover_from_a_failed_walk():
    state = SearchState("abc", "Where?")
    first = next(traces())
    state.merge(first, 0)
    short, hidden = tree(state, 40, 1, 0, True, 2)
    full, omitted = tree(state, 40, 1, 0, True)
    assert hidden == 3 and not omitted
    assert short.plain.splitlines() == full.plain.splitlines()[:2]
    state.ended("error", "Timeout after opening a folder")
    assert "Timeout" in header(state, 40, 0, False).plain
    assert "error" in card(state, 0, 40).plain


async def test_panel_can_replay_after_background_completion(tmp_path, monkeypatch):
    app = app_on(tmp_path, None)
    monkeypatch.setattr("drexcules.tui.search_view.FOLD_S", 0.25)
    async with app.run_test(size=(128, 36)) as pilot:
        app.runtime_event({"type": "user", "text": "How is money parsed?"})
        for trace in traces():
            app.runtime_event({"type": "search_trace", "trace": trace.model_dump()})
        app.search_ended({"question": trace.question})
        panel = app.query_one(SearchPanel)
        await pilot.pause(0.35)
        app.select_trace("system1")
        await pilot.pause(0.15)
        assert panel.folded and panel.state.status == "ok"
        assert panel.query_one(".decision-fold").display
        await pilot.click(".decision-fold")
        assert not panel.folded
        assert not panel.query_one(".decision-stats").display
        await pilot.click(".decision-rows")
        assert panel.query_one(".decision-stats").display
        await pilot.click(".decision-replay")
        assert panel.replay and not panel.folded
        panel.replay.started -= 5
        for _ in range(25):
            panel.tick()
        assert panel.replay is None and panel.state.finished
        assert len(panel.state.history) == 4
        await pilot.resize_terminal(80, 24)
        await pilot.pause(0.15)
        assert panel.has_class("-narrow")


async def test_manual_replay_prevents_the_delayed_auto_fold(tmp_path, monkeypatch):
    app = app_on(tmp_path, None)
    monkeypatch.setattr("drexcules.tui.search_view.FOLD_S", 0.25)
    async with app.run_test(size=(88, 30)) as pilot:
        app.select_trace("system1")
        for trace in traces():
            app.search_traced(trace)
        await pilot.pause(0.1)
        panel = app.query_one(SearchPanel)
        panel.end("ok", "")
        panel.start_replay()
        await pilot.pause(0.35)
        assert not panel.folded and panel.replay is not None


async def test_hidden_search_redraws_only_when_the_decisions_view_returns(tmp_path):
    app = app_on(tmp_path, None)
    async with app.run_test(size=(132, 36)) as pilot:
        app.runtime_event({"type": "user", "text": "What is the entry point?"})
        first, second, *_ = traces()
        app.search_traced(first)
        await pilot.pause(0.15)
        panel = app.query_one(SearchPanel)
        assert panel.frame == 0
        app.select_trace("system1")
        await pilot.pause(0.2)
        assert panel.frame > 0
        app.select_trace("system2")
        await pilot.pause(0.15)
        hidden = panel.frame
        app.search_traced(second)
        await pilot.pause(0.25)
        assert panel.frame == hidden
        app.select_trace("system1")
        await pilot.pause(0.2)
        assert panel.frame > hidden
        assert "parse_usd" in str(panel.query_one(".decision-tree").render())
