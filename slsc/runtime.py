"""Minimal SLSC runtime: event normalization, voting, transactional replay, and querying.

Design spec: slsc/specs/2026-12-01-state-level-self-consistency-design.md (Sections 6.1-6.6).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

EventKind = Literal["present_init", "join", "leave", "inform"]
EpistemicLabel = Literal["verified", "inferred", "assumption", "hypothesis"]

LABEL_RANK: dict[EpistemicLabel, int] = {
    "verified": 3,
    "inferred": 2,
    "assumption": 1,
    "hypothesis": 0,
}
RANK_TO_LABEL: dict[int, EpistemicLabel] = {v: k for k, v in LABEL_RANK.items()}
KIND_ORDER: dict[EventKind, int] = {
    "present_init": 0,
    "join": 1,
    "inform": 2,
    "leave": 3,
}


def min_label(*labels: EpistemicLabel) -> EpistemicLabel:
    """Weakest-link epistemic label propagation."""
    if not labels:
        return "hypothesis"
    return RANK_TO_LABEL[min(LABEL_RANK[lb] for lb in labels)]


@dataclass(frozen=True)
class Event:
    """Canonical anchored ToM event."""

    turn: int  # -1 for present_init; 0..T-1 for dialogue turns
    kind: EventKind
    agent: str

    def sort_key(self) -> tuple[int, int, str]:
        return (self.turn, KIND_ORDER[self.kind], self.agent)


@dataclass
class ReplayResult:
    """Deterministic state produced by replaying a committed event list."""

    committed: list[Event]
    assumptions: list[Event] = field(default_factory=list)
    rejected_conflicts: list[tuple[Event, str]] = field(default_factory=list)
    knowers: frozenset[str] = field(default_factory=frozenset)
    agent_labels: dict[str, EpistemicLabel] = field(default_factory=dict)
    overall_label: EpistemicLabel = "hypothesis"


def _canonical_agent(name: str, valid_agents: set[str]) -> str | None:
    cleaned = name.strip()
    if cleaned in valid_agents:
        return cleaned
    lower_map = {a.lower(): a for a in valid_agents}
    return lower_map.get(cleaned.lower())


def parse_events_json(
    raw_text: str,
    valid_agents: set[str],
    max_turn: int,
) -> list[Event]:
    """Extract and normalize a deduplicated list of canonical Events from LLM output."""
    # Strip <think>...</think> if present
    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    # Find JSON object or array
    obj = None
    for pattern in (r"```json\s*(.*?)\s*```", r"```\s*(.*?)\s*```"):
        m = re.search(pattern, text, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(1))
                break
            except json.JSONDecodeError:
                pass
    if obj is None:
        # Try first {...} or [...] block
        for start_ch, end_ch in (("{", "}"), ("[", "]")):
            s = text.find(start_ch)
            e = text.rfind(end_ch)
            if s != -1 and e > s:
                try:
                    obj = json.loads(text[s : e + 1])
                    break
                except json.JSONDecodeError:
                    pass
    if obj is None:
        return []

    raw_events = obj.get("events", []) if isinstance(obj, dict) else obj
    if not isinstance(raw_events, list):
        return []

    events: set[Event] = set()
    # Also support top-level "present_init": ["Alice", "Bob"] shorthand
    if isinstance(obj, dict) and isinstance(obj.get("present_init"), list):
        for a in obj["present_init"]:
            if isinstance(a, str):
                ca = _canonical_agent(a, valid_agents)
                if ca:
                    events.add(Event(turn=-1, kind="present_init", agent=ca))

    for item in raw_events:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type", item.get("kind", ""))).strip().lower()
        if kind not in ("present_init", "join", "leave", "inform"):
            continue
        raw_agent = str(item.get("agent", item.get("speaker", ""))).strip()
        ca = _canonical_agent(raw_agent, valid_agents)
        if ca is None:
            continue
        if kind == "present_init":
            turn = -1
        else:
            try:
                turn = int(item.get("turn", -1))
            except (TypeError, ValueError):
                continue
            if turn < 0 or turn >= max_turn:
                continue
        events.add(Event(turn=turn, kind=kind, agent=ca))  # type: ignore[arg-type]

    return sorted(events, key=lambda ev: ev.sort_key())


def _support_to_label(support: float, tau_high: float, tau_low: float) -> EpistemicLabel:
    if support >= tau_high:
        return "verified"
    if support >= tau_low:
        return "hypothesis"
    return "hypothesis"


def replay_events(
    events: list[Event],
    all_agents: list[str],
    event_labels: dict[Event, EpistemicLabel] | None = None,
) -> ReplayResult:
    """Deterministically replay a chronological list of events.

    Separates two precondition violations (Design Spec Section 6.5):
      1. Implicit missing precondition (e.g., `leave` or `inform` by an agent never
         explicitly marked `present_init` and never previously departed): abductively
         insert `present_init(agent)` with label `assumption`.
      2. Hard conflict (e.g., `leave` when agent already left without re-joining, or
         `join` when agent is already present): reject event and record conflict.
    """
    ordered = sorted(events, key=lambda ev: ev.sort_key())
    labels = event_labels or {}

    present: set[str] = set()
    ever_left: set[str] = set()
    presence_label: dict[str, EpistemicLabel] = {a: "verified" for a in all_agents}
    knows: set[str] = set()
    know_label: dict[str, EpistemicLabel] = {}

    committed: list[Event] = []
    assumptions: list[Event] = []
    conflicts: list[tuple[Event, str]] = []
    inform_labels: list[EpistemicLabel] = []

    for ev in ordered:
        ev_lb: EpistemicLabel = labels.get(ev, "verified")

        if ev.kind == "present_init":
            if ev.agent in present:
                conflicts.append((ev, "duplicate_present_init"))
                continue
            present.add(ev.agent)
            presence_label[ev.agent] = ev_lb
            committed.append(ev)

        elif ev.kind == "join":
            if ev.agent in present:
                conflicts.append((ev, "hard_conflict_already_present"))
                continue
            present.add(ev.agent)
            presence_label[ev.agent] = ev_lb
            committed.append(ev)

        elif ev.kind == "leave":
            if ev.agent not in present:
                if ev.agent in ever_left:
                    conflicts.append((ev, "hard_conflict_already_left"))
                    continue
                # Abductive repair: implicit presence from start
                imp = Event(turn=-1, kind="present_init", agent=ev.agent)
                assumptions.append(imp)
                present.add(ev.agent)
                presence_label[ev.agent] = "assumption"
            present.remove(ev.agent)
            ever_left.add(ev.agent)
            presence_label[ev.agent] = min_label(presence_label[ev.agent], ev_lb)
            committed.append(ev)

        elif ev.kind == "inform":
            if ev.agent not in present:
                if ev.agent in ever_left:
                    conflicts.append((ev, "hard_conflict_inform_after_leave"))
                    continue
                # Abductive repair: speaker must have been present
                imp = Event(turn=-1, kind="present_init", agent=ev.agent)
                assumptions.append(imp)
                present.add(ev.agent)
                presence_label[ev.agent] = "assumption"
            committed.append(ev)
            inform_labels.append(ev_lb)
            for a in present:
                knows.add(a)
                new_lb = min_label(presence_label[a], ev_lb)
                if a not in know_label or LABEL_RANK[new_lb] > LABEL_RANK[know_label[a]]:
                    know_label[a] = new_lb

    # For agents who do NOT know, their non-knowledge label depends on their presence label
    # and the inform events that occurred while they were absent.
    inform_min = min_label(*inform_labels) if inform_labels else "hypothesis"
    agent_labels: dict[str, EpistemicLabel] = {}
    for a in all_agents:
        if a in knows:
            agent_labels[a] = know_label[a]
        else:
            agent_labels[a] = min_label(presence_label.get(a, "verified"), inform_min)

    overall = min_label(*agent_labels.values()) if agent_labels else "hypothesis"
    return ReplayResult(
        committed=committed,
        assumptions=assumptions,
        rejected_conflicts=conflicts,
        knowers=frozenset(knows),
        agent_labels=agent_labels,
        overall_label=overall,
    )


def slsc_merge_and_replay(
    parses: list[list[Event]],
    all_agents: list[str],
    tau_high: float = 0.8,
    tau_low: float = 0.4,
) -> ReplayResult:
    """Event-level voting + transactional assembly in descending support order.

    Order-invariant with respect to the permutation of `parses`.
    """
    k = len(parses)
    if k == 0:
        return ReplayResult(committed=[], knowers=frozenset(), overall_label="hypothesis")

    counts: Counter[Event] = Counter()
    for p in parses:
        for ev in set(p):
            counts[ev] += 1

    # Filter by tau_low and sort by (-support, canonical sort_key) for deterministic tie-breaking
    candidates = [
        (ev, cnt / k)
        for ev, cnt in counts.items()
        if (cnt / k) >= tau_low - 1e-9
    ]
    candidates.sort(key=lambda pair: (-pair[1], pair[0].sort_key()))

    # Transactional greedy assembly: try adding each candidate in descending support order;
    # if adding it causes a hard conflict on deterministic replay, roll it back (reject it).
    accepted: list[Event] = []
    accepted_labels: dict[Event, EpistemicLabel] = {}
    rejected_tx: list[tuple[Event, str]] = []

    for ev, sup in candidates:
        ev_lb = _support_to_label(sup, tau_high=tau_high, tau_low=tau_low)
        trial_events = [*accepted, ev]
        trial_labels = {**accepted_labels, ev: ev_lb}
        res = replay_events(trial_events, all_agents, trial_labels)
        if res.rejected_conflicts:
            rejected_tx.append((ev, res.rejected_conflicts[0][1]))
        else:
            accepted.append(ev)
            accepted_labels[ev] = ev_lb

    final_res = replay_events(accepted, all_agents, accepted_labels)
    final_res.rejected_conflicts.extend(rejected_tx)
    return final_res


def slsc_merge_v01(
    parses: list[list[Event]],
    all_agents: list[str],
    n_turns: int,
    tau_pt: float = 0.6,
    tau_inf: float = 0.6,
    tau_high: float = 0.8,
) -> ReplayResult:
    """Formal Spec v0.1 two-stage transactional merge.

    Stage 1: Vote & transactionally assemble point (presence) events (`present_init`, `join`, `leave`)
             at threshold `tau_pt` -> deterministic presence-interval partition of turns 0..n_turns-1.
    Stage 2: Map each parse's `inform` events to presence intervals and vote per interval at `tau_inf`,
             preventing adjacent-turn vote-splitting while blocking stray 2/5 post-join noise.
    """
    k = len(parses)
    if k == 0 or n_turns <= 0:
        return ReplayResult(committed=[], knowers=frozenset(), overall_label="hypothesis")

    # Stage 1: point-event voting & transactional assembly
    pt_counts: Counter[Event] = Counter()
    for p in parses:
        for ev in set(p):
            if ev.kind != "inform":
                pt_counts[ev] += 1

    pt_candidates = [
        (ev, cnt / k)
        for ev, cnt in pt_counts.items()
        if (cnt / k) >= tau_pt - 1e-9
    ]
    pt_candidates.sort(key=lambda pair: (-pair[1], pair[0].sort_key()))

    accepted_pt: list[Event] = []
    accepted_pt_labels: dict[Event, EpistemicLabel] = {}
    rejected_tx: list[tuple[Event, str]] = []

    for ev, sup in pt_candidates:
        ev_lb = _support_to_label(sup, tau_high=tau_high, tau_low=tau_pt)
        trial_events = [*accepted_pt, ev]
        trial_labels = {**accepted_pt_labels, ev: ev_lb}
        res = replay_events(trial_events, all_agents, trial_labels)
        if res.rejected_conflicts:
            rejected_tx.append((ev, res.rejected_conflicts[0][1]))
        else:
            accepted_pt.append(ev)
            accepted_pt_labels[ev] = ev_lb

    # Replay presence timeline turn-by-turn to compute presence-interval partition
    pt_res = replay_events(accepted_pt, all_agents, accepted_pt_labels)
    ordered_pt = sorted(
        [*pt_res.committed, *pt_res.assumptions],
        key=lambda ev: ev.sort_key(),
    )
    assump_set = set(pt_res.assumptions)

    present: set[str] = set()
    p_label: dict[str, EpistemicLabel] = {a: "verified" for a in all_agents}
    for ev in ordered_pt:
        if ev.kind == "present_init":
            present.add(ev.agent)
            p_label[ev.agent] = "assumption" if ev in assump_set else accepted_pt_labels.get(ev, "verified")

    # Track per-turn presence snapshot (join before inform, leave after inform at same turn)
    events_by_turn: dict[int, list[Event]] = {}
    for ev in ordered_pt:
        if ev.turn >= 0:
            events_by_turn.setdefault(ev.turn, []).append(ev)

    turn_interval: list[int] = []
    interval_present: list[frozenset[str]] = []
    interval_plabels: list[dict[str, EpistemicLabel]] = []
    cur_idx = -1
    prev_state: frozenset[str] | None = None

    for t in range(n_turns):
        for ev in events_by_turn.get(t, []):
            if ev.kind == "join":
                present.add(ev.agent)
                p_label[ev.agent] = accepted_pt_labels.get(ev, "verified")
        snap = frozenset(present)
        if snap != prev_state:
            cur_idx += 1
            interval_present.append(snap)
            interval_plabels.append(dict(p_label))
            prev_state = snap
        turn_interval.append(cur_idx)
        for ev in events_by_turn.get(t, []):
            if ev.kind == "leave" and ev.agent in present:
                present.remove(ev.agent)
                p_label[ev.agent] = min_label(p_label[ev.agent], accepted_pt_labels.get(ev, "verified"))

    # Stage 2: interval-anchored inform voting
    n_intervals = len(interval_present)
    interval_votes = [0] * n_intervals
    interval_rep_turn: dict[int, tuple[int, str]] = {}

    for p in parses:
        hit_intervals: set[int] = set()
        for ev in p:
            if ev.kind == "inform" and 0 <= ev.turn < n_turns:
                iv = turn_interval[ev.turn]
                hit_intervals.add(iv)
                if iv not in interval_rep_turn or (ev.turn, ev.agent) < interval_rep_turn[iv]:
                    interval_rep_turn[iv] = (ev.turn, ev.agent)
        for iv in hit_intervals:
            interval_votes[iv] += 1

    knows: set[str] = set()
    know_label: dict[str, EpistemicLabel] = {}
    committed_informs: list[Event] = []
    inform_labels: list[EpistemicLabel] = []

    for iv, cnt in enumerate(interval_votes):
        sup = cnt / k
        if sup >= tau_inf - 1e-9:
            iv_lb = _support_to_label(sup, tau_high=tau_high, tau_low=tau_inf)
            inform_labels.append(iv_lb)
            rep_t, rep_a = interval_rep_turn[iv]
            committed_informs.append(Event(turn=rep_t, kind="inform", agent=rep_a))
            for a in interval_present[iv]:
                knows.add(a)
                new_lb = min_label(interval_plabels[iv].get(a, "verified"), iv_lb)
                if a not in know_label or LABEL_RANK[new_lb] > LABEL_RANK[know_label[a]]:
                    know_label[a] = new_lb

    inform_min = min_label(*inform_labels) if inform_labels else "hypothesis"
    agent_labels: dict[str, EpistemicLabel] = {}
    for a in all_agents:
        if a in knows:
            agent_labels[a] = know_label[a]
        else:
            p_min = min_label(*(pl.get(a, "verified") for pl in interval_plabels)) if interval_plabels else "verified"
            agent_labels[a] = min_label(p_min, inform_min)

    overall = min_label(*agent_labels.values()) if agent_labels else "hypothesis"
    return ReplayResult(
        committed=sorted([*pt_res.committed, *committed_informs], key=lambda ev: ev.sort_key()),
        assumptions=pt_res.assumptions,
        rejected_conflicts=[*pt_res.rejected_conflicts, *rejected_tx],
        knowers=frozenset(knows),
        agent_labels=agent_labels,
        overall_label=overall,
    )


def whole_structure_vote(
    parses: list[list[Event]],
    all_agents: list[str],
) -> tuple[frozenset[str], float]:
    """Structured Self-Consistency baseline: replay each parse independently and vote on the whole set."""
    if not parses:
        return frozenset(), 0.0
    votes: Counter[frozenset[str]] = Counter()
    for p in parses:
        res = replay_events(p, all_agents)
        votes[res.knowers] += 1
    # Deterministic tie-break: highest count, then sorted agent tuple
    best_set, best_cnt = sorted(
        votes.items(),
        key=lambda kv: (-kv[1], sorted(kv[0])),
    )[0]
    return best_set, best_cnt / len(parses)


def score_fantom_item(item: dict, predicted_knowers: frozenset[str]) -> dict:
    """Deterministically score FANToM infoAccessibility + answerability (list + binary) and strict All."""
    info_list_gold = frozenset(item["infoAccessibilityQA_list"]["correct_answer"])
    ans_list_gold = frozenset(item["answerabilityQA_list"]["correct_answer"])

    info_list_ok = predicted_knowers == info_list_gold
    ans_list_ok = predicted_knowers == ans_list_gold

    binary_results: list[tuple[str, bool]] = []
    for key in ("infoAccessibilityQAs_binary", "answerabilityQAs_binary"):
        for qa in item.get(key, []):
            q = qa["question"]
            gold = qa["correct_answer"].strip().lower().split(":")[0]
            # Extract character name from "Does <Name> know ..."
            m = re.match(r"Does\s+([A-Za-z]+)\s+know", q)
            agent = m.group(1) if m else ""
            pred = "yes" if agent in predicted_knowers else "no"
            binary_results.append((agent, pred == gold))

    bin_correct = sum(1 for _, ok in binary_results if ok)
    bin_total = len(binary_results)
    all_ok = info_list_ok and ans_list_ok and (bin_correct == bin_total)

    return {
        "all_ok": all_ok,
        "info_list_ok": info_list_ok,
        "ans_list_ok": ans_list_ok,
        "binary_correct": bin_correct,
        "binary_total": bin_total,
        "binary_per_agent": binary_results,
        "gold_knowers": sorted(info_list_gold),
        "pred_knowers": sorted(predicted_knowers),
    }
