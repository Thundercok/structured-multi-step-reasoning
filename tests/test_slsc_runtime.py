"""Unit tests for the minimal SLSC transactional runtime."""
from __future__ import annotations

import itertools

from slsc.runtime import (
    Event,
    parse_events_json,
    replay_events,
    score_fantom_item,
    slsc_merge_and_replay,
    slsc_merge_v01,
    whole_structure_vote,
)


def test_parse_events_json_normalizes_and_strips_think() -> None:
    raw = """<think>thinking...</think>
```json
{
  "present_init": ["gianna", "Sara", "Javier"],
  "events": [
    {"turn": 0, "type": "leave", "agent": "Gianna"},
    {"turn": 4, "type": "inform", "agent": "sara"},
    {"turn": 99, "type": "join", "agent": "Unknown"}
  ]
}
```"""
    evs = parse_events_json(raw, {"Gianna", "Sara", "Javier", "Alondra"}, max_turn=10)
    assert evs == [
        Event(-1, "present_init", "Gianna"),
        Event(-1, "present_init", "Javier"),
        Event(-1, "present_init", "Sara"),
        Event(0, "leave", "Gianna"),
        Event(4, "inform", "Sara"),
    ]


def test_abductive_assumption_repair_vs_hard_conflict() -> None:
    # Gianna leaves at turn 0 without explicit present_init -> abductive assumption repair
    evs = [
        Event(-1, "present_init", "Sara"),
        Event(0, "leave", "Gianna"),
        Event(2, "inform", "Sara"),
        Event(3, "leave", "Gianna"),  # hard conflict: already left at turn 0
    ]
    res = replay_events(evs, ["Gianna", "Sara"])
    assert res.knowers == frozenset({"Sara"})
    assert Event(-1, "present_init", "Gianna") in res.assumptions
    assert len(res.rejected_conflicts) == 1
    assert res.rejected_conflicts[0][1] == "hard_conflict_already_left"
    assert res.agent_labels["Gianna"] == "assumption"
    assert res.agent_labels["Sara"] == "verified"


def test_slsc_event_merge_beats_whole_structure_vote_and_is_order_invariant() -> None:
    agents = ["Alice", "Bob", "Carol", "Dave"]
    # True story: Alice, Bob, Carol start present; Bob leaves at turn 1; Alice informs at turn 3.
    # True knowers: {"Alice", "Carol"}.
    # Each of the 3 parses makes ONE different mistake, so whole-structure vote has no true consensus,
    # while event-level majority (2/3 >= 0.6) recovers the exact true state!
    p1 = [
        Event(-1, "present_init", "Alice"),
        Event(-1, "present_init", "Bob"),
        Event(-1, "present_init", "Carol"),
        Event(1, "leave", "Bob"),
        Event(3, "inform", "Alice"),
        Event(2, "join", "Dave"),  # spurious join -> p1 predicts {Alice, Carol, Dave}
    ]
    p2 = [
        Event(-1, "present_init", "Alice"),
        Event(-1, "present_init", "Bob"),
        Event(-1, "present_init", "Carol"),
        # missed Bob leaving -> p2 predicts {Alice, Bob, Carol}
        Event(3, "inform", "Alice"),
    ]
    p3 = [
        Event(-1, "present_init", "Alice"),
        Event(-1, "present_init", "Bob"),
        # missed Carol present_init -> p3 predicts {Alice}
        Event(1, "leave", "Bob"),
        Event(3, "inform", "Alice"),
    ]
    parses = [p1, p2, p3]
    ws_knowers, _ = whole_structure_vote(parses, agents)
    assert ws_knowers != frozenset({"Alice", "Carol"})

    # SLSC event-level merge recovers the exact truth AND is invariant to parse order
    expected = frozenset({"Alice", "Carol"})
    for perm in itertools.permutations(parses):
        merged = slsc_merge_and_replay(list(perm), agents, tau_high=0.8, tau_low=0.6)
        assert merged.knowers == expected


def test_score_fantom_item_strict_all() -> None:
    item = {
        "infoAccessibilityQA_list": {"correct_answer": ["Javier", "Sara"], "wrong_answer": ["Gianna"]},
        "answerabilityQA_list": {"correct_answer": ["Javier", "Sara"], "wrong_answer": ["Gianna"]},
        "infoAccessibilityQAs_binary": [
            {"question": "Does Gianna know this information?", "correct_answer": "no"},
            {"question": "Does Alondra know this information?", "correct_answer": "no:long"},
            {"question": "Does Sara know this information?", "correct_answer": "yes"},
        ],
        "answerabilityQAs_binary": [
            {"question": "Does Gianna know the precise correct answer to this question?", "correct_answer": "no"},
            {"question": "Does Javier know the precise correct answer to this question?", "correct_answer": "yes"},
        ],
    }
    perfect = score_fantom_item(item, frozenset({"Javier", "Sara"}))
    assert perfect["all_ok"] is True
    assert perfect["binary_correct"] == 5

    wrong = score_fantom_item(item, frozenset({"Javier", "Sara", "Gianna"}))
    assert wrong["all_ok"] is False
    assert wrong["binary_correct"] == 3


def test_slsc_v01_recovers_split_inform_votes_and_blocks_post_join_noise() -> None:
    agents = ["Alice", "Bob", "Carol"]
    # Turns 0..5: Alice & Bob present; Carol joins at turn 4.
    # True inform happens in interval [0..3], but 3 parses pick turns 1, 2, 3 (each 1/5!).
    # Meanwhile 2 noisy parses also emit a stray inform at turn 5 (after Carol joined).
    base_pt = [
        Event(-1, "present_init", "Alice"),
        Event(-1, "present_init", "Bob"),
        Event(4, "join", "Carol"),
    ]
    parses = [
        [*base_pt, Event(1, "inform", "Alice")],
        [*base_pt, Event(2, "inform", "Bob")],
        [*base_pt, Event(3, "inform", "Alice")],
        [*base_pt, Event(2, "inform", "Alice"), Event(5, "inform", "Alice")],
        [*base_pt, Event(5, "inform", "Bob")],
    ]
    # v0.1 pools turns 1,2,3 in interval 0 -> 4/5 (verified!) and rejects stray 2/5 in interval 1!
    for perm in itertools.islice(itertools.permutations(parses), 12):
        res = slsc_merge_v01(list(perm), agents, n_turns=6, tau_pt=0.6, tau_inf=0.6, tau_high=0.8)
        assert res.knowers == frozenset({"Alice", "Bob"})
        assert res.overall_label == "verified"
