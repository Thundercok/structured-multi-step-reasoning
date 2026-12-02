# Formal Specification v0.1: State-Level Self-Consistency (SLSC)

> **Status:** Formal Spec v0.1 (Deliverable 2 of [`brief.md`](brief.md)), informed by Gate 7.1 dev error anatomy (`audit/slsc_gate71_20261202/`, `N = 30` dev conversations).
> **Held-out validation rule:** All design choices below (including interval-anchored `inform` voting and majority threshold $\tau = 0.6$) are fixed **before** evaluating on the held-out set of `100` fresh FANToM conversations (`conv_id` ranks `30..129`, 0 overlap with dev `0..29`).

---

## 1. Domain & State Space

Let $\mathcal{A}$ be the finite set of candidate agents in a conversation of turns $0, 1, \dots, T-1$.

- **Epistemic lattice $(\mathcal{L}, \preceq)$:**
  $$\text{hypothesis} \prec \text{assumption} \prec \text{inferred} \prec \text{verified}$$
  with meet operator $\sqcap = \min$ (weakest-link propagation).
- **Canonical events $\mathcal{E}$:**
  - *Point (presence) events:* $\text{present\_init}(a)$ at $t = -1$; $\text{join}(t, a)$ and $\text{leave}(t, a)$ at $t \in \{0, \dots, T-1\}$.
  - *Information events:* $\text{inform}(t, a)$ at $t \in \{0, \dots, T-1\}$, indicating that the target fact is explicitly disclosed at turn $t$ by speaker $a$.
- **State at turn $t$:** $S_t = (P_t, K_t, \lambda_P, \lambda_K)$, where $P_t \subseteq \mathcal{A}$ is the set of present agents, $K_t \subseteq \mathcal{A}$ is the set of agents who know the target fact, and $\lambda_P, \lambda_K : \mathcal{A} \to \mathcal{L}$ assign epistemic labels.

---

## 2. Two-Stage Transactional Merging (v0.1)

Given $k$ candidate parses $\mathcal{P} = \{p_1, \dots, p_k\}$ (each deduplicated to a set of canonical events):

### Stage 1 — Point-Event Voting & Transactional Presence Timeline
1. For each point event $e \in \{\text{present\_init}, \text{join}, \text{leave}\}$, compute empirical support:
   $$s(e) = \frac{1}{k} \sum_{r=1}^k \mathbb{I}[e \in p_r]$$
2. Keep candidates with $s(e) \ge \tau_{\text{pt}}$ (default $\tau_{\text{pt}} = 0.6$, i.e., majority $\ge 3/5$), ordered by $(-s(e), \text{canonical\_key}(e))$.
3. **Transactional assembly:** Attempt to insert each candidate $e$ into the presence timeline and run deterministic presence replay:
   - **Implicit missing precondition** ($\text{leave}(t, a)$ when $a \notin P_{t-1}$ and $a$ has never left earlier): abductively insert $\text{present\_init}(a)$ with label $\text{assumption}$, propagating $\text{assumption}$ to $a$'s presence.
   - **Hard conflict** ($\text{join}(t, a)$ when $a \in P_{t-1}$, or $\text{leave}(t, a)$ when $a$ already left without re-joining): roll back (reject $e$) and record in `rejected_conflicts`.
4. **Presence-interval partition:** The committed presence timeline deterministically partitions $\{0, \dots, T-1\}$ into contiguous intervals $I_0, I_1, \dots, I_m$ between consecutive `join`/`leave` boundaries such that $P_t$ is **constant** ($P_t = P(I_j)$) for every turn $t \in I_j$.

### Stage 2 — Interval-Anchored `inform` Voting
Why not vote on raw `(turn, speaker)` for `inform`? Gate 7.1 dev diagnostics (`16-0-0`, `25-0-0`) confirmed Risk #1 of the design doc: `inform` is a **span/segment** phenomenon, so parses picking adjacent turns inside the same presence interval split votes (`1/5 + 1/5 + 1/5`) and drop to zero, while a loose `2/5` threshold admits stray post-join false positives (`26-0-0`, `17-0-0`, `21-0-0`).

1. For each presence interval $I_j$, compute interval-level empirical support:
   $$s(I_j) = \frac{1}{k} \sum_{r=1}^k \mathbb{I}\big[\exists\, \text{inform}(t, a) \in p_r : t \in I_j\big]$$
2. Commit $\text{inform}(I_j)$ iff $s(I_j) \ge \tau_{\text{inf}}$ (default $\tau_{\text{inf}} = 0.6$, majority $\ge 3/5$).
3. Assign epistemic label:
   $$\lambda(\text{inform}(I_j)) = \begin{cases} \text{verified} & \text{if } s(I_j) \ge \tau_{\text{high}} \ (= 0.8), \\ \text{hypothesis} & \text{if } \tau_{\text{inf}} \le s(I_j) < \tau_{\text{high}}. \end{cases}$$
4. **Deterministic knowledge update:** For each committed interval $I_j$, every agent $a \in P(I_j)$ enters $K_T$ with label $\lambda_P(a, I_j) \sqcap \lambda(\text{inform}(I_j))$ (taking the maximum rank if informed in multiple intervals). Any agent $a \notin K_T$ receives label $\big(\bigsqcap_j \lambda_P(a, I_j)\big) \sqcap \big(\bigsqcap_{j \text{ committed}} \lambda(\text{inform}(I_j))\big)$.

---

## 3. Formal Properties (Proof Sketches)

1. **Permutation Invariance (Theorem 1):** *For any permutation $\pi$ of $\{1, \dots, k\}$, $\text{SLSC}_{v0.1}(p_{\pi(1)}, \dots, p_{\pi(k)}) = \text{SLSC}_{v0.1}(p_1, \dots, p_k)$.*
   - *Sketch:* Both $s(e)$ in Stage 1 and $s(I_j)$ in Stage 2 are symmetric sums over parses; tie-breaking uses the total order `canonical_key(e)` (and interval index $j$), so the transactional insertion sequence is identical under every permutation.
2. **Invariant Preservation & Atomicity (Theorem 2):** *Every committed state satisfies the presence invariants (no agent leaves twice without joining; no agent joins while present; every knower was present during at least one committed `inform` interval).*
   - *Sketch:* By induction on transactional steps; every trial state with `rejected_conflicts != []` is rolled back before commit.
3. **Cross-Question Consistency (Theorem 3):** *All in-schema queries (`infoAccessibility` and `answerability`, both `list` and `binary`) are deterministic projections of the single committed set $K_T$, guaranteeing 100% internal logical consistency between list and binary answers by construction.*

---

## 4. Preregistered Held-Out Validation (`N = 100` Fresh FANToM Conversations)

- **Split:** `conv_id` ranks `30..129` of `data/fantom/fantom_v1.json` (SHA-256 `6a898e95df9fa48608232e45a8eb8f531e4d633aaf1a023a2b910991a6bc7c6e`), **0 overlap** with Gate 7.1 dev (`0..29`).
- **Systems compared on identical `k = 5` parses (`Qwen3-8B-4bit`, `T = 0.7`, plus `k = 1` greedy):**
  1. `single_greedy` (`k = 1`, `T = 0.0`)
  2. `whole_structure_vote` (`k = 5`, SSC baseline)
  3. `slsc_v0` (raw `(turn, agent)` merge, `tau_low = 0.4` — ablation baseline)
  4. `slsc_v01` (two-stage interval-anchored merge, `tau_pt = 0.6`, `tau_inf = 0.6`, `tau_high = 0.8`)
- **Primary tests (exact two-sided McNemar on `N = 100` paired conversations, $\alpha = 0.05$):**
  - `slsc_v01` vs `single_greedy` on strict `All`.
  - `slsc_v01` vs `whole_structure_vote` on strict `All`.
  - Epistemic calibration: error rate of `low` (`assumption`/`hypothesis`) vs `verified` on `binary` questions (Fisher's exact test / risk difference).
