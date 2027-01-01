from stockresearch.ranking import apply_movements, movement_for


def test_new_entry_badge():
    move = movement_for("AAA", 1, {"BBB": 1})
    assert move["movement"] == "NEW"
    assert move["label"] == "NEW"


def test_up_down_unchanged():
    prev = {"AAA": 5, "BBB": 2, "CCC": 3}
    up = movement_for("AAA", 2, prev)
    assert up["movement"] == "up"
    assert up["delta"] == 3
    assert up["label"] == "▲ +3"
    down = movement_for("BBB", 6, prev)
    assert down["movement"] == "down"
    assert down["delta"] == -4
    assert down["label"] == "▼ -4"
    same = movement_for("CCC", 3, prev)
    assert same["movement"] == "unchanged"
    assert same["label"] == "● 0"


def test_apply_movements_assigns_ranks():
    ranked = apply_movements(
        [{"ticker": "AAA", "score": 90}, {"ticker": "BBB", "score": 80}],
        {"BBB": 1, "AAA": 2},
    )
    assert ranked[0]["rank"] == 1
    assert ranked[0]["ticker"] == "AAA"
    assert ranked[0]["label"] == "▲ +1"
    assert ranked[1]["label"] == "▼ -1"
