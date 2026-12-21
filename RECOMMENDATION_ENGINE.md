# MoodMusic AI: Recommendation Engine

Version 0.1 (draft for approval) · 2026-12-20 · Algorithm `hybrid-1.0.0` (proposed)

> **Status of every number in this document:** all weights, thresholds and constants are **initial hypotheses chosen for interpretability**, not scientifically established values. Each is a configuration field, logged with every request, and tuned with the evaluation protocol in §11. Every change creates a new `algorithm_version`.

---

## 1. Goals and constraints

| Goal | Design response |
|---|---|
| Fit the user's **stated goal and desired mood** | Mood-fit component on the Mood Field, plus goal-specific context rules |
| Reflect **personal taste**, and learn from feedback | Taste profile from likes, saves and plays, with time decay and negative signals |
| Work on **day one** with no interaction data | Content-based design, onboarding prior and a cold-start blend |
| **Diversity and discovery**, not filter bubbles | MMR re-ranking, artist cap, novelty component, exploration slots |
| **Exact explanations** | A linear scorer, so each component's contribution is exact, plus logged traces |
| **Evaluable now**, before users exist | Simulated-context offline evaluation of mood-fit, diversity and coverage |
| **Extensible** to CF, LTR and bandits | A pluggable candidate-source / component / re-ranker pipeline |

**Constraint:** the playable catalogue is small (2–50k tracks) and Creative Commons-licensed. There are no public interaction data for it, so collaborative filtering is **not** available in the MVP (PRD C4).

---

## 2. Pipeline overview

```mermaid
flowchart LR
    ctx[1. Context assembly<br/>goal, target mood, seeds,<br/>discovery level, time] --> cand[2. Candidate generation<br/>MVP: all playable tracks<br/>scale: multi-source ANN]
    cand --> filt[3. Hard filters<br/>dislikes, blocked genres,<br/>recent plays, unavailable,<br/>explicit]
    filt --> score[4. Hybrid scoring<br/>mood_fit, taste, similarity,<br/>context, novelty, penalty]
    score --> rerank[5. Re-ranking<br/>MMR diversity, artist cap,<br/>exploration slots]
    rerank --> expl[6. Explanations<br/>from contribution trace]
    expl --> log[7. Logging<br/>request + items + traces]
    log --> out[Response]
    fb[Feedback & plays] -. updates .-> prof[(Taste profile +<br/>session state)]
    prof -.-> score
```

All of stages 2–6 are **pure functions** in `moodmusic_core` (scoring, re-ranking, explanation), so the offline evaluator calls exactly the same code as the API ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) ADR-004).

---

## 3. Context assembly

```python
@dataclass(frozen=True)
class RecoContext:
    user_id: UUID
    goal: Goal  # focus | relax | energise | uplift | wind_down | match_mood | explore
    current: MoodPoint | None  # (valence, arousal) from check-in (stored or ephemeral)
    target: MoodPoint | None  # resolved below
    seeds: tuple[UUID, ...]  # explicit seed tracks (≤5) + this session's liked/completed tracks
    discovery: float  # 0..1 (preference or override / 100)
    session_adjust: MoodDelta  # target shifts from "not for me" reasons this session
    now: datetime
```

**Resolving the target point t = (v\*, a\*):**

1. If the user set an explicit desired point, use it.
2. Otherwise use the goal's default target (hypotheses, editable in config):

   | Goal | Default target (valence, arousal) | Rationale |
   |---|---|---|
   | `focus` | (0.1, −0.2) | Mildly positive, calm-to-moderate activation |
   | `relax` | (0.4, −0.6) | Pleasant, low activation |
   | `energise` | (0.5, 0.7) | Pleasant, high activation |
   | `uplift` | (0.7, 0.3) | Clearly positive, moderately active |
   | `wind_down` | (0.2, −0.8) | Very low activation |
   | `match_mood` | = current check-in | "Music that sounds like how I feel" |
   | `explore` | none | Mood-fit disabled; novelty emphasised |

3. Apply session adjustments from reason-coded feedback (§9.2), e.g. "too energetic" lowers a\* by 0.15. Clamp the result to [−1, 1].

---

## 4. Track representation

Each playable track j has:

- **xⱼ:** the `content_v1` vector (48-d, L2-normalised). There are 16 standardised audio and emotion features plus 32 tag-SVD dimensions, with block weight α = 0.6. Construction is in [ML_STRATEGY.md](ML_STRATEGY.md) §6.
- **eⱼ = (vⱼ, aⱼ):** the predicted perceived valence and arousal, with σᵥ,ⱼ and σₐ,ⱼ (ML_STRATEGY §5.8). If the prediction is missing, a fallback applies: aⱼ comes from heuristic energy rescaled to [−1, 1], vⱼ = 0, and σ = 0.6. The explanation then says "estimated".
- **Metadata:** primary artist ID(s), genres and tags, tempo, energy, loudness, key and mode, provider popularity percentile πⱼ, and the playable flag.

At API start-up (and whenever `intel.matrix_builds.is_current` changes), these are loaded into in-memory NumPy arrays: an N×48 vector matrix, an N×2 emotion matrix, an N×2 sigma matrix and metadata arrays. At N = 50k this takes about 15 MB.

---

## 5. Hybrid scoring

For user u, context c and track j:

  **S(u, j, c) = Σₖ ŵₖ · sₖ(u, j, c) − w_pen · R(u, j, c)**

where sₖ ∈ [0, 1] are the component scores below and ŵₖ are the **effective weights**:

1. Start from the base weights in config.
2. Scale novelty by the discovery level: w_nov ← w_nov · 2d, with d ∈ [0, 1].
3. Drop components that are **unavailable** in this context (no seeds → no similarity; `explore` → no mood_fit; `match_mood`/`explore` → no context rules).
4. Renormalise the remaining positive weights so they sum to 1.

The penalty is subtracted separately.

**Base weights for `hybrid-1.0.0` (hypotheses):**

| Component | Symbol | Base weight |
|---|---|---|
| Mood fit | s_mood | 0.35 |
| Taste | s_taste | 0.25 |
| Seed similarity | s_sim | 0.15 |
| Goal context | s_ctx | 0.15 |
| Novelty | s_nov | 0.10 |
| Penalty (subtracted) | R | 0.30 |

**Why linear?** It is interpretable (contribution = ŵₖ·sₖ, exactly), it is robust with no training data, and every behaviour can be unit-tested. A learned ranker (LTR, §10.3) can replace it once logged data justifies it, and the linear score becomes one of its features.

### 5.1 Mood fit: an uncertainty-aware Gaussian kernel

We want a score that is 1 when the track sits exactly on the target, falls off smoothly with distance, and **does not reward tracks whose emotion we are unsure of**.

If the track's true position is X ~ N(eⱼ, diag(σᵥ², σₐ²)), the *expected* Gaussian-kernel similarity to t with bandwidth τ has a closed form (a product of Gaussians):

  **s_mood = Π_{d∈{v,a}} √( τ² / (τ² + σ_d²) ) · exp( − (e_{j,d} − t_d)² / (2(τ² + σ_d²)) )**,  with τ = 0.35

- **Uncertain tracks are discounted:** the √(τ²/(τ²+σ²)) factor shrinks the peak.
- **Errors are tolerated fairly:** the denominator widens with σ.
- **Weak valence predictions down-weight themselves automatically**, because a weak valence model has a large calibrated σᵥ. This is why calibrated uncertainty matters (ML_STRATEGY §5.8).

**Worked example.** Take t = (0.2, −0.1), eⱼ = (0.12, −0.15), σ = (0.10, 0.08), τ² = 0.1225.

- Valence: √(0.1225/0.1325) = 0.962, and exp(−0.0064/0.265) = 0.976
- Arousal: √(0.1225/0.1289) = 0.975, and exp(−0.0025/0.258) = 0.990
- **s_mood** = 0.962 × 0.976 × 0.975 × 0.990 ≈ **0.91**

### 5.2 Taste: positive and negative profiles with a cold-start blend

**Signals and weights** (hypotheses):

| Signal | Weight sᵢ |
|---|---|
| like, save | +1.0 |
| onboarding pick | +0.8 |
| completed play (≥ 80%), up to 3 per track | +0.4 each |
| replay within 7 days | +0.3 |
| dislike | −1.0 |
| not_for_me | −0.8 |
| early skip (< 30 s, not an exploration item) | −0.3 |

**Time decay:** wᵢ = |sᵢ| · exp(−λ·Δtᵢ), with a 60-day half-life (λ = ln 2 / 60 per day).

**Profiles** (the weighted centroids of liked and disliked sound):

  u⁺ = normalise( Σ_{positive} wᵢ xᵢ ),   u⁻ = normalise( Σ_{negative} wᵢ xᵢ )

**Profile score:**

  taste_raw(j) = cos(xⱼ, u⁺) − β · max(0, cos(xⱼ, u⁻)),  β = 0.5

  profile(j) = clip( (taste_raw + 1) / 2, 0, 1 )

**Cold-start blend:**

  **s_taste = α(n) · profile(j) + (1 − α(n)) · prior(j)**,  with α(n) = n / (n + 10)

where n is the number of positive signals, and

  prior(j) = 0.6 · genre_match(j) + 0.4 · πⱼ

- genre_match is the fraction of the track's genres in the user's favourites.
- πⱼ is the provider popularity percentile, a weak quality prior. **It is documented as a popularity bias.**

*Intuition:* with zero signals you get the onboarding genres plus a mild quality prior. After 10 positive signals it is 50/50, and after 40 it is 80% personal.

**Why cosine?** It compares the *direction* of the vectors (the mix of characteristics), not their magnitude. With L2-normalised vectors, cos(a, b) = a·b.

*Example:* a = (0.6, 0.8), b = (0.8, 0.6) gives cos = 0.48 + 0.48 = 0.96 (very similar mixes). For c = (1, 0), cos(a, c) = 0.6.

The profile is updated incrementally on each feedback event (a running weighted sum, with decay re-applied in a nightly job) and stored in `reco.user_taste_profiles`.

### 5.3 Seed similarity

  s_sim(j) = max_{s ∈ seeds} (cos(xⱼ, x_s) + 1) / 2

Seeds are explicit `seed_track_ids`, or tracks liked or completed earlier in the current session. With no seeds the component is unavailable and its weight is redistributed.

This is **item-based KNN** in content space. Finding a track's neighbours is the same computation (§6).

### 5.4 Goal context rules

Each goal has soft rules that give scores in [0, 1]. s_ctx is the mean of the applicable rules. All the rules are **hypotheses**, logged as reason codes, and refined by "did this fit?" feedback.

| Goal | Rules (soft scores) |
|---|---|
| `focus` | tempo near 85 BPM (log-Gaussian, σ = 0.35 octave); `instrumental` tag present or no vocal tags (1 / 0.3); low dynamics (1 − pct(rms_std)); energy in [0.2, 0.6] (1 inside, linear decay outside) |
| `relax` | energy ≤ 0.4; tempo ≤ 100; brightness ≤ 0.6 |
| `energise` | energy ≥ 0.6; tempo in [110, 150]; onset-rate percentile ≥ 0.5 |
| `uplift` | major mode (scaled by key confidence); energy in [0.4, 0.8] |
| `wind_down` | energy ≤ 0.3; tempo ≤ 90; loudness percentile ≤ 0.5 |
| `match_mood`, `explore` | n/a (component unavailable) |

*Note:* vocal presence is approximated from tags until a voice classifier exists (V2, FR-MI-06). The explanation says "tagged instrumental", never "no vocals detected".

### 5.5 Novelty

  s_nov(j) = 0.6 · 𝟙[no artist of j in the user's play history] + 0.4 · (1 − πⱼ)

Its effective weight scales with the discovery level (see §5). At discovery 0 it is off. At 50 it is the base weight. At 100 it is double.

### 5.6 Penalty

  R(j) = max( 0.6·𝟙[an artist of j was early-skipped this session],
              0.4·𝟙[j played in the last 7 days],
              0.5·𝟙[j got "wrong_for_goal" under the same goal in the last 30 days] )

Hard exclusions (§7) are handled by filters, not by the penalty.

### 5.7 End-to-end worked example (focus, discovery level 40, no seeds)

**Effective weights.** Similarity is unavailable, and novelty becomes 0.10 × 0.8 = 0.08. The available positive weights (0.35 + 0.25 + 0.15 + 0.08 = 0.83) are renormalised:

| Component | Score sₖ | Effective weight ŵₖ | Contribution |
|---|---|---|---|
| mood_fit | 0.91 (§5.1) | 0.35/0.83 = 0.422 | 0.384 |
| taste | 0.71 (n = 30 → α = 0.75; profile 0.71, prior 0.70) | 0.25/0.83 = 0.301 | 0.214 |
| context | 0.80 (tempo 0.9, instrumental 1.0, dynamics 0.6, energy band 0.7) | 0.15/0.83 = 0.181 | 0.145 |
| novelty | 0.80 (new artist; π = 0.5) | 0.08/0.83 = 0.096 | 0.077 |
| similarity | n/a | 0 | 0 |
| penalty | 0 | −0.30 | 0 |
| **Total** | | | **S = 0.819** |

These are the numbers in the API example (API_SPECIFICATION §5.6–5.7). The explanation picks mood_fit, taste and context as the top three reasons.

---

## 6. Candidate generation and KNN

### 6.1 MVP: exact scoring of the whole playable catalogue

At N ≤ 50k, vectorised NumPy scoring of every playable track takes **single-digit milliseconds**. Cosine against u⁺ is one N×48 matrix-vector product, and mood-fit is element-wise. An approximate candidate stage would only add error. We therefore score everything, exactly, after filtering, and keep the candidate-source interface for later.

### 6.2 KNN: the algorithm and the two implementations

**Problem:** given a query vector q, find the K tracks with the highest cos(q, xⱼ).

- **Exact (brute force):** compute all N similarities, then `argpartition` for the top K. That costs O(N·d) per query: about 2.4M multiply-adds at N = 50k, d = 48, which is trivial. This is the **ground truth**.
- **Approximate (HNSW in pgvector):** a multi-layer "small-world" graph. Search starts at the sparse top layer, greedily moves to closer neighbours, and descends through denser layers. It costs roughly O(log N) per query, but it can miss true neighbours. The parameters are `m` and `ef_construction` (build) and `ef_search` (query).
  - *Used for:* `GET /tracks/{id}/similar` and as the scale path.
  - *Measured by:* **recall@K** against exact search (EXP-C2).

### 6.3 Scale path: multi-source candidates (when N > ~200k or memory grows)

| Source | Query | Typical share |
|---|---|---|
| Mood region | pgvector KNN over (v, a) near t | 40% |
| Taste ANN | HNSW over xⱼ near u⁺ | 30% |
| Seed ANN | HNSW near each seed | 15% |
| Exploration pool | random sample of under-exposed playable tracks | 10% |
| Popular in goal | top tracks by play-through for this goal | 5% |

The sources are unioned and de-duplicated to about 500 candidates, then go through stages 3–7 unchanged.

---

## 7. Hard filters (applied before scoring)

1. Not playable (no active source) or `status ≠ 'active'`.
2. Track disliked by the user (`track_ratings = −1`).
3. Artist disliked: two or more disliked tracks, or a "dislike_artist" reason in the last 30 days.
4. Any genre in the user's blocked genres.
5. Played in the last 24 hours. Repeats are handled by the penalty from 24 hours to 7 days.
6. The explicit filter, where metadata exists.
7. Not yet analysed (no features), because it cannot be scored honestly.

Filters are unit-tested individually, and as a property: *no filtered item ever appears in output*.

---

## 8. Re-ranking and explanations

### 8.1 MMR diversity

Greedy selection from the top 200 by S:

  next = argmax_{j ∉ Sel} [ λ · S(j) − (1 − λ) · max_{k ∈ Sel} sim(j, k) ],  λ = 0.75, sim = (cos + 1)/2

*Intuition:* each pick balances "good" against "different from what's already chosen". With λ = 1 you get pure relevance. Lower λ gives more variety.

Then the **artist cap** applies: at most 2 tracks per artist in 20, and no shared artist in the first 3 positions.

### 8.2 Exploration slots (P1)

With probability ε = 0.10 per position (positions 4–20 only), the item is replaced by one drawn uniformly from the **exploration pool**: playable tracks with s_mood ≥ 0.5, not shown to this user in 14 days, and with low exposure overall.

- The item is logged with `is_exploration = true` and `propensity = ε / |pool|`.
- Exploration items are excluded from negative taste updates on early skip, so exploring is not punished.
- *Purpose:* collect less biased feedback, counter filter bubbles, and enable later off-policy evaluation (§10.4).

### 8.3 Explanations (exact, trace-based)

- **Reason selection:** take the components with contribution ≥ 0.08, ordered by contribution, up to 3. Map each to a template with parameters from the trace:

  | Code | Template |
  |---|---|
  | `mood_fit_high` | "Close to the {region} state you asked for" |
  | `similar_to_liked` | "Sounds like "{title}", which you liked" (the positive-signal track with the highest cosine to xⱼ) |
  | `goal_{goal}_{rule}` | e.g. "Steady tempo ({bpm} BPM) and tagged instrumental suit focus" |
  | `new_artist` | "New artist for you" |
  | `similar_to_seed` | "Similar to "{seed}"" |
  | `exploration` | "Something a little different we think fits" |

- **Rule:** every reason must correspond to a component with a non-zero contribution in the stored trace. A property test checks this. The UI's "Why this?" detail shows the full component table (API_SPECIFICATION §5.7).
- **Honesty copy:** "Scores are combined with tunable weights. These weights are hypotheses we test, not established facts."

---

## 9. Feedback learning

### 9.1 Signal flow

```mermaid
flowchart LR
    ev[Play end / feedback event] --> s1[Update track_ratings<br/>and/or plays]
    s1 --> s2[Incremental taste profile update<br/>u⁺/u⁻ running sums]
    s1 --> s3[Session state<br/>skipped artists, reason deltas]
    s2 --> next[Next recommendation request]
    s3 --> next
    s1 --> logs[(Logs for offline evaluation<br/>& future CF/LTR training)]
```

### 9.2 Reason-aware adjustments ("not for me because…")

| Reason | Effect |
|---|---|
| `too_energetic` / `too_calm` | Session target a\* −0.15 / +0.15 |
| `too_sad` / `too_happy` | Session target v\* +0.15 / −0.15 |
| `dislike_artist` | Artist filtered for 30 days |
| `dislike_genre` | Prompt "Block {genre}?" (the user decides) |
| `wrong_for_goal` | Penalty for this track under this goal for 30 days |
| `heard_too_often` | Track filtered for 30 days |

### 9.3 Implicit signals: caveats

- A skip may mean "not now" rather than "dislike". That is why early skips carry only −0.3 and affect the session more than the long-term profile.
- Position bias: items at the top get more plays regardless of quality. Exploration and logged ranks enable correction later.

---

## 10. V2 and research algorithms

### 10.1 Item-item collaborative filtering (implicit)

- **Matrix:** R ∈ ℝ^{|U|×|I|}, with r_ui = confidence-weighted interactions (likes, saves and completions).
- **Similarity with shrinkage**, which damps similarities based on few co-raters:

  sim(i, j) = cos(R_{:,i}, R_{:,j}) · n_ij / (n_ij + λ_s)

  where n_ij is the number of users who interacted with both, and λ_s = 10.

- **Score:**

  CF(u, j) = Σ_{i ∈ N_k(j) ∩ I_u} sim(i, j) · r_ui / Σ |sim(i, j)|

- **Activation thresholds** (hypotheses): at least 200 active users with at least 20 positive interactions each. CF scores are used only for items with at least 5 interacting users. In the hybrid it becomes a new component s_cf whose weight ramps up with confidence.

### 10.2 Matrix factorisation: ALS for implicit feedback (Hu, Koren & Volinsky, 2008)

- **Preference** p_ui = 𝟙[r_ui > 0]. **Confidence** c_ui = 1 + α·r_ui. α is tuned; the original paper used values around 40.
- **Objective:**

  min_{X,Y} Σ_{u,i} c_ui (p_ui − x_uᵀ y_i)² + λ ( Σ_u ‖x_u‖² + Σ_i ‖y_i‖² )

- **Alternating closed-form solves.** With Y fixed, each user's vector is a weighted ridge regression:

  x_u = (Yᵀ C_u Y + λI)⁻¹ Yᵀ C_u p_u

  Efficiency trick: Yᵀ C_u Y = YᵀY + Yᵀ(C_u − I)Y, where C_u − I is non-zero only for the items the user interacted with. Then swap roles for the items.

- *Intuition:* compress the sparse user×item matrix into f latent "taste dimensions" (e.g. f = 32), so that x_u·y_i predicts preference. Unobserved items count as weak negatives (low confidence) rather than missing.
- **Learning task (R4):** implement it in NumPy, verify it against a library implementation on the same data, and compare NDCG@10.

### 10.3 BPR and learning-to-rank

- **BPR** (pairwise): maximise Σ_{(u,i,j)} ln σ(x̂_ui − x̂_uj) − λ‖Θ‖² over sampled triples (user, positive i, unobserved j) with SGD. It directly optimises "rank positives above negatives".
- **LTR with LightGBM LambdaRank** (research):
  - *Features:* the hybrid's component scores, item features, user features (number of signals, discovery level), context (goal one-hot, time bucket).
  - *Graded labels:* 3 = like/save, 2 = completed, 1 = played ≥ 30 s, 0 = early skip or ignored.
  - *Training:* gradients λ_ij = −σ / (1 + e^{σ(s_i − s_j)}) · |ΔNDCG_ij|. Pairs whose swap would change NDCG most get the largest push.
  - *Data needed:* thousands of labelled impressions from varied users.
  - *Position bias:* handled through exploration data and inverse-propensity weighting.
  - *Explanations:* SHAP on the trees.
  - *Ships* only if it beats the linear hybrid on held-out-period NDCG and then online.

### 10.4 Off-policy evaluation (research)

With logged propensities p(a|x), the **inverse propensity scoring (IPS)** estimate of a new policy π's value is

  V̂(π) = (1/n) Σᵢ [ π(aᵢ|xᵢ) / p(aᵢ|xᵢ) ] · rᵢ

This needs a stochastic logging policy. The ε-slots provide partial support, and a full treatment (Plackett–Luce sampling of rankings) is research.

---

## 11. Evaluation

### 11.1 Offline protocol A: simulated contexts (available from M5, no users needed)

Generate 1,000 contexts: goal × current mood (sampled across the Mood Field) × discovery level ∈ {0, 40, 80}. Each context gets a demo taste profile (synthetic, labelled). Compare these systems:

| System | Description |
|---|---|
| Random | Uniform from playable tracks (after filters) |
| Popularity | Top by πⱼ |
| Mood-only | s_mood only |
| Content-only | s_taste only |
| **Hybrid v1** | Full pipeline |

**Metrics (all with 95% bootstrap CIs over contexts):**

| Metric | Definition |
|---|---|
| **Mood-fit error@K** | (1/K) Σⱼ ‖eⱼ − t‖ (lower is better). Also an uncertainty-weighted variant. |
| Context-rule satisfaction@K | Mean s_ctx of listed items |
| **Intra-list diversity (ILD)** | 1 − (2/(K(K−1))) Σ_{i<j} sim(i, j) |
| **Catalogue coverage** | \|∪ recommended items\| / \|playable catalogue\| across all contexts |
| **Novelty** | Mean −log₂ p(j), with p(j) the normalised popularity |
| Artist concentration | Max share of one artist in a list; Gini over artists |

**Decision rule (FR-REC acceptance):** the hybrid beats random and popularity on mood-fit error with CIs excluding 0, and has ILD ≥ 0.8 × random.

### 11.2 Offline protocol B: held-out interactions (beta data; R4 on public data)

- **Temporal split per user:** train on interactions before the user's last-20% cutoff, test on what comes after.
- **Relevant items** = test-period likes, saves and completions.

| Metric | Definition |
|---|---|
| **Precision@K** | \|Rel ∩ Top_K\| / K |
| **Recall@K** | \|Rel ∩ Top_K\| / \|Rel\| |
| **NDCG@K** | DCG@K / IDCG@K, with DCG@K = Σ_{i=1}^{K} (2^{relᵢ} − 1) / log₂(i + 1) |
| MAP@K, HitRate@K | Standard |

**Worked NDCG example.** The relevances of the top 3 are [1, 0, 1].

- DCG = 1/log₂2 + 0 + 1/log₂4 = 1 + 0.5 = 1.5
- The ideal order is [1, 1, 0], so IDCG = 1 + 1/log₂3 = 1.631
- **NDCG@3 = 0.92**

*Caveat:* logged data only contains items we showed (selection bias). Treat protocol B as directional until exploration data accumulates.

### 11.3 Online metrics (beta, per `algorithm_version`)

- Play-through rate (recommended item started), skip-under-30s rate, completion rate, like rate, save rate.
- Average "did this fit?" score, session length, 7-day return.
- Each is shown with sample size and a 95% CI. **At beta scale (10–30 users), treat these as directional.**
- **V2 comparison method:** **team-draft interleaving**, which needs far fewer users than A/B tests. Two rankers' results are merged into one list, and clicks and plays are credited to the ranker that contributed each item. User-level A/B tests come later at larger scale.

### 11.4 Weight tuning protocol

1. Define an offline objective: J = −mood_fit_error + 0.5·NDCG@10 (protocol B, when available), subject to the constraints ILD ≥ 0.8 × random and coverage ≥ 30%.
2. Random search over the weight simplex (200 samples) plus the τ, λ and β constants. Keep the top 5.
3. Check the top 5 for stability (bootstrap). Prefer simpler or rounder weights when the difference is not significant.
4. Release as a new `algorithm_version`, validated online (interleaving in V2).
5. **Never tune on the test period.** Keep a final held-out time window.

---

## 12. Configuration (example)

```yaml
# reco.algorithm_versions.config for hybrid-1.0.0
version: hybrid-1.0.0
weights: { mood_fit: 0.35, taste: 0.25, similarity: 0.15, context: 0.15, novelty: 0.10, penalty: 0.30 }
mood_fit: { tau: 0.35, missing_prediction_sigma: 0.6 }
taste:
  signal_weights: { like: 1.0, save: 1.0, onboarding: 0.8, complete: 0.4, replay: 0.3,
                    dislike: -1.0, not_for_me: -0.8, early_skip: -0.3 }
  half_life_days: 60
  negative_beta: 0.5
  cold_start_k: 10
  prior: { genre_match: 0.6, popularity: 0.4 }
goal_targets:
  focus: [0.1, -0.2]
  relax: [0.4, -0.6]
  energise: [0.5, 0.7]
  uplift: [0.7, 0.3]
  wind_down: [0.2, -0.8]
filters: { recent_hours: 24, artist_dislike_threshold: 2, artist_block_days: 30 }
penalty: { skipped_artist: 0.6, played_7d: 0.4, wrong_for_goal: 0.5 }
rerank: { mmr_lambda: 0.75, pool: 200, artist_cap_per_20: 2, no_shared_artist_top: 3 }
exploration: { enabled: false, epsilon: 0.10, min_position: 4, min_mood_fit: 0.5 }
explanations: { min_contribution: 0.08, max_reasons: 3 }
```

---

## 13. Reference implementation sketch

```python
def recommend(
    ctx: RecoContext,
    cat: CatalogMatrix,
    prof: TasteProfile,
    state: UserState,
    cfg: AlgoConfig,
    rng: Generator,
) -> RecoResult:
    mask = hard_filters(cat, state, cfg)  # bool[N]
    comps = {
        "mood_fit": mood_fit(cat.emotion, cat.sigma, ctx.target, cfg) if ctx.target else None,
        "taste": taste(cat.vectors, prof, cat.prior(state.fav_genres), cfg),
        "similarity": seed_similarity(cat.vectors, ctx.seeds) if ctx.seeds else None,
        "context": goal_context(cat, ctx.goal, cfg),  # None for match_mood/explore
        "novelty": novelty(cat, state.played_artists),
    }
    w = effective_weights(
        cfg.weights, comps, ctx.discovery
    )  # drop None, scale novelty, renormalise
    score = sum(w[k] * comps[k] for k in w) - cfg.weights["penalty"] * penalty(cat, state, ctx, cfg)
    score[~mask] = -np.inf
    ranked = mmr_rerank(score, cat.vectors, cat.artists, cfg.rerank, k=ctx.limit)
    ranked = apply_exploration(ranked, cat, state, ctx, cfg.exploration, rng)
    return build_result(ranked, comps, w, explain(ranked, comps, w, prof, cfg.explanations))
```

**Tests:**

- unit tests per component (known inputs → hand-computed outputs, including the §5.7 example)
- **property tests** (Hypothesis): scores are finite; filtered items are never returned; contributions sum to the score; reasons are a subset of the non-zero components; MMR with λ = 1 equals a sort by score
- a latency benchmark at N = 50k (p95 under 50 ms for the in-memory stages)

---

## 14. Known limitations

- Taste is content-based only until CF is enabled. It cannot capture "people who like X also like Y" patterns that cut across sound.
- Emotion predictions are noisy, especially valence. Uncertainty-aware mood-fit reduces, but does not remove, their influence.
- Goal rules and targets are hypotheses. "Focus music" is personal, and feedback and future learning are needed.
- The popularity prior is a known bias toward already-popular CC tracks. Its weight is deliberately small.
- Small-sample online metrics during the beta are directional, not conclusive.
