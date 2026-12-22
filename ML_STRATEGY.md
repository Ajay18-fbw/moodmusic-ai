# MoodMusic AI: ML Strategy

Version 0.1 (draft for approval) · 2026-12-20 · Companion to [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) and [DATA_SOURCES.md](DATA_SOURCES.md)

This document is written so you **learn the algorithms while building them**. Every major module follows the same template:

> **Problem** → **Input/Output** → **Data & preprocessing** → **Features** → **Algorithms (intuition + maths)** → **Baseline & alternatives** → **Training/validation/testing** → **Metrics & limitations** → **Deployment & inference** → **Comparison experiments**

Where results are mentioned, they are **plans or hypotheses**. No model has been trained yet. Actual numbers will be recorded in `docs/experiments/` and the model cards as experiments run.

---

## 1. Principles

1. **Baselines before complexity.** Every model is compared with a trivial baseline (mean, random, popularity) and with a simple classical model before anything deep is tried.
2. **Music emotion ≠ human emotion.** The emotion model predicts the emotion *perceived in the music* (what it expresses). User mood is **self-reported** only. We never infer a person's emotional state from their listening, voice, face or physiology.
3. **Reproducible or it didn't happen.** Every result has a git SHA, a dataset manifest hash, a config file, a seed and a tracked run.
4. **Honest outputs.** Predictions carry uncertainty and a "predicted / heuristic / measured" label in the product. A model is never presented as trained, validated or production-ready unless it is.
5. **Licence-aware ML.** Dataset and model licences (DEAM BY-NC, MTG-Jamendo NC research, many pretrained models NC) are recorded in manifests and model cards. They constrain any future commercial use.
6. **Same code for training and serving.** Feature extraction and ranking logic are shared packages, so there is no train/serve skew.

---

## 2. ML module map

| ID | Module | Problem type | Release | Section |
|---|---|---|---|---|
| A | Audio feature extraction (music intelligence) | Signal processing + estimation + heuristics | MVP | §4 |
| B | Music emotion recognition (MER) | Supervised regression (+ classification variant) | MVP baseline → R | §5 |
| C | Content representation for similarity | Feature engineering + dimensionality reduction | MVP | §6 |
| D | Recommendation models (content, KNN, CF, MF, LTR) | Ranking from implicit feedback | MVP → V2 → R | §7 + [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) |
| E | Wellbeing insights | Descriptive and inferential statistics (not prediction) | MVP descriptive → V2 | §8 |
| F | AI companion | LLM tool use + evaluation (no training) | V2 | §9 |
| G | Listening arc sequencing | Combinatorial optimisation (dynamic programming) | V2 | §10 |

---

## 3. Shared ML infrastructure

### 3.1 Datasets and manifests (data versioning)

Every dataset has a **manifest**, `data/manifests/<name>.yaml`, which is committed to git:

```yaml
name: deam
version: "2026-12-raw"
source_url: https://cvml.unige.ch/databases/DEAM/
license: "Dataset CC BY-NC (per DEAM manual); audio per-track Creative Commons"
commercial_use: false
citation: "Aljanaki, Yang & Soleymani (2017), PLOS ONE 12(3): e0173392"
downloaded_at: 2027-01-05
files:
  - path: raw/deam/DEAM_audio.zip
    sha256: "…"
  - path: raw/deam/DEAM_Annotations.zip
    sha256: "…"
notes: "Static annotations scale 1–9; rescaled to [-1,1] in preprocessing."
```

- Raw files are **immutable**. Derived datasets (features, splits) are written to `data/processed/<name>/<hash>/`, where the hash covers the input manifest hash, the code version and the config. They are regenerated, never edited by hand.
- **DVC is optional.** It is worth adopting only if datasets need sharing across machines. The manifest + hash scheme already provides reproducibility for a solo developer.

### 3.2 Experiment tracking and model registry

- **MLflow**, local, backed by SQLite plus a local artefact directory (it can move to a server later). Each run logs its params, metrics, artefacts (plots, confusion matrices, SHAP summaries), git SHA, manifest hash and environment lockfile hash.
- **Registry:** models are registered under a name (`emotion_va`) and move through `staging → production → archived`. The production stage is mirrored into `intel.model_versions` ([DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) §5) so the app knows exactly which model produced every prediction.
- **Promotion rule** (FR-ML-05): a candidate replaces production only if
  1. it beats production on the held-out test set for the primary metric (CCC) on **both** dimensions, or on one dimension with no significant regression on the other (paired bootstrap, 95% CI),
  2. its model card is complete, and
  3. its licence constraints are compatible with the deployment.

### 3.3 Reproducibility checklist (every experiment)

- [ ] Clean git tree; SHA recorded
- [ ] `uv.lock` unchanged, or its new hash recorded
- [ ] Dataset manifest hash(es) recorded
- [ ] Config file committed (`ml/configs/<experiment>.yaml`)
- [ ] Global seeds set (Python, NumPy, PyTorch, and the scikit-learn `random_state` parameters)
- [ ] Data splits saved as ID lists, not regenerated implicitly
- [ ] Results written up in `docs/experiments/EXP-xx.md`, with the baseline comparison and the decision taken

### 3.4 Model cards

Every model that reaches `staging` gets a card at `docs/model-cards/<name>-<version>.md` covering: intended use, out-of-scope use, training data and its licence, preprocessing, metrics with CIs, per-subgroup results where possible (genre, source dataset), limitations and biases, uncertainty behaviour, and owner and date.

### 3.5 Compute

Everything in the MVP runs on a laptop CPU. Costs:

- librosa feature extraction: about 1.5 seconds per DEAM file (mostly 45-second excerpts) in each of 8 parallel workers, for the full F1 set (measured in M0).
- DEAM training with classical models: minutes.
- A 5k-track catalogue analysis: 4.7 hours single-threaded for tempo, key and loudness alone, or about 1.4 hours for the full F1 set on 8 processes ([SPIKE-M0](docs/experiments/SPIKE-M0.md) section B).
- CNN experiments (R2) benefit from a GPU, which could be a free or cheap cloud notebook. They are not needed for the MVP.

---

## 4. Module A: Audio feature extraction ("music intelligence")

### 4.1 Problem

Given audio we are permitted to analyse, compute descriptors that help listeners understand a track (tempo, key, loudness, brightness) and help the recommender (energy, timbre, rhythm).

This is mostly signal processing and estimation, plus a few **documented heuristics**. It is not a learned model.

### 4.2 Input / output

- **Input:** an audio file (MP3 or OGG from a permitted source), decoded to mono at 22,050 Hz.
- **Output:** one `intel.audio_features` row per track per `feature_set_version`, plus 45-second analysis windows for Module B.

### 4.3 Preprocessing

1. Decode with `soundfile`/`audioread`. ffmpeg is needed for MP3, and its installation is documented in TECH_STACK.
2. Downmix to mono and resample to 22,050 Hz. That rate covers frequencies up to 11 kHz, which is enough for these descriptors and halves compute compared with 44.1 kHz.
3. Trim leading and trailing silence (top_db = 60).
4. Analyse the whole track, capped at 300 seconds from the start of the non-silent region. Record `analysed_seconds`.
5. Compute a SHA-256 of the decoded audio, used for idempotency.

### 4.4 Features and the algorithms behind them

| Feature | How it is computed | Intuition |
|---|---|---|
| **STFT** (basis for most features) | X(m,k) = Σₙ x(n + mH) · w(n) · e^(−j2πkn/N), with N = 2048, hop H = 512 (≈23 ms), Hann window | Slice the signal into short overlapping frames and measure how much of each frequency each frame contains. The result is a spectrogram. |
| **Mel spectrogram → MFCC (20)** | Mel filterbank (m = 2595·log₁₀(1 + f/700)) → log → DCT, keeping coefficients 1–20. Store the mean and std over frames. | The mel scale mimics human pitch perception. The DCT compresses the spectral *envelope* (timbre) into a few numbers. Low MFCCs ≈ overall brightness and shape of the sound. |
| **Spectral centroid** | Σₖ fₖ·\|Xₖ\| / Σₖ \|Xₖ\| | The "centre of mass" of the spectrum. Higher means a brighter sound. |
| **Spectral roll-off (85%)** | The frequency below which 85% of spectral energy lies | Similar to brightness, but robust to small high-frequency noise. |
| **Spectral flatness** | Geometric mean ÷ arithmetic mean of the power spectrum | Near 1 for noise-like sounds, near 0 for tonal sounds. |
| **Spectral contrast** | Peak-minus-valley energy in octave sub-bands | Distinguishes clear harmonic peaks (e.g. piano) from dense textures (distorted guitars). |
| **Zero-crossing rate** | The fraction of samples where the sign changes | Higher for noisy or percussive content. |
| **RMS energy** | √(mean(x²)) per frame; mean and std | Loudness proxy. The std captures dynamics. |
| **Onset strength / rate** | Spectral flux on log-mel: Σₖ max(0, S(m,k) − S(m−1,k)), followed by peak picking. Onset rate = onsets per second. | Measures how often "new events" (notes, drum hits) start. Dense onsets feel busier. |
| **Tempo (BPM)** | The onset envelope's autocorrelation gives a tempogram, weighted by a log-normal prior centred near 120 BPM. The beat tracker (Ellis 2007, dynamic programming) aligns beats with onsets while keeping the spacing near the tempo. | Find the most consistent periodicity in the onset pattern. |
| **Tempo confidence (v1)** | The normalised height of the chosen autocorrelation peak. The `octave_ambiguity` flag is raised if the peak at 2× or ½× the lag is at least 0.8 of the chosen peak. | Estimators often confuse 70 and 140 BPM ("octave errors"), so we say so instead of hiding it. |
| **Key and mode** | Constant-Q chroma (12 pitch classes), averaged → Pearson correlation with the 24 rotated Krumhansl–Kessler major and minor profiles → argmax. Confidence = (best − second best) / best. | Which tonal centre best "explains" the pitch-class distribution. Relative major/minor (C major vs A minor) is a common confusion. |
| **Integrated loudness (LUFS)** | ITU-R BS.1770 via `pyloudnorm`: K-weighting filter, mean square in 400 ms blocks, absolute gate at −70 LUFS, relative gate at −10 LU | A perceptually weighted loudness standard, better than raw RMS for comparing tracks. |

**Worked example (spectral centroid).** A frame has energy only at 200 Hz (magnitude 3) and 2,000 Hz (magnitude 1).

Centroid = (200·3 + 2000·1) / (3 + 1) = 2600 / 4 = **650 Hz**.

If the 2 kHz component grows to magnitude 3, the centroid becomes (600 + 6000) / 6 = 1,100 Hz. The sound got "brighter".

### 4.5 Heuristic descriptors v1 (documented, labelled "heuristic" in the UI)

Here z(·) is a z-score against catalogue statistics, σ is the logistic function, and the weights are **initial hypotheses**.

- **energy** = σ( 0.40·z(loudness_lufs) + 0.25·z(onset_rate) + 0.20·z(spectral_flux_mean) + 0.15·z(rms_mean) )
- **danceability** = 0.5·pulse_clarity + 0.3·tempo_suitability + 0.2·beat_regularity, where:
  - pulse_clarity is the normalised tempogram peak strength,
  - tempo_suitability = exp(−(log₂(bpm/118))² / (2·0.3²)),
  - beat_regularity = 1 − CV(inter-beat intervals), clipped to [0, 1].
- **brightness** = the percentile rank of `spectral_centroid_mean` within the catalogue.

**Sanity validation, not proof:** on DEAM, `energy` should correlate positively with annotated arousal. We report Spearman ρ and its bootstrap CI. If the correlation is weak, we revisit the weights, or we replace the heuristic with the arousal model output (Module B), which is a *learned* energy-like quantity.

### 4.6 Baselines and alternatives

- **Primary extractor:** librosa. Pure Python, it works on Windows, and the maths is transparent.
- **Alternative:** Essentia, run in Docker/WSL2 because its Python bindings are not supported on Windows. It has a richer, faster C++ implementation, including its own tempo, key and danceability (DFA-based) algorithms. **Essentia's pretrained TensorFlow models are non-commercial (CC BY-NC-SA)** and are used only for comparison experiments.

### 4.7 Validation and testing

| What | How | Metric |
|---|---|---|
| Implementation correctness | Unit tests on synthetic signals: a 440 Hz sine gives a centroid ≈ 440 Hz, flatness ≈ 0; a click track at 120 BPM gives a tempo ≈ 120; white noise gives flatness ≈ 1 | Exact or with tolerance |
| Loudness | EBU Tech 3341 reference test signals, if obtainable, or comparison against the `pyloudnorm` reference behaviour | Within ±0.1 LU |
| Tempo accuracy | An annotated benchmark. Candidates: GiantSteps Tempo, Ballroom, ACM Mirum. **Audio availability and licence are verified in M3.** If none can be obtained legally, we build a hand-annotated set of 100 catalogue tracks (tap tempo, two passes), documented as small. | **Accuracy1** (within ±4% of the reference) and **Accuracy2** (also accepting ×2, ×½, ×3, ×⅓) |
| Key accuracy | GiantSteps Key (verify audio availability) or the same hand-annotated subset | **MIREX weighted score:** exact 1.0, fifth 0.5, relative 0.3, parallel 0.2 |
| Coverage | The per-run quality report | ≥ 95% of tracks with a complete feature set |

### 4.8 Limitations

Key profiles assume Western 12-tone tonal music. Tempo is ambiguous for rubato or beatless music. Heuristics are not perceptual ground truth, and genre bias is likely (benchmarks skew toward EDM and ballroom). All of this is disclosed on the Track Intelligence page and in the model card.

### 4.9 Deployment and inference

- `pipelines analyse --feature-set v1 [--since <date>]` runs offline, in parallel, and idempotently on `(track_id, feature_set_version, audio_sha256)`. It writes `intel.audio_features` and a quality report.
- The API serves the stored values only (`GET /tracks/{id}/intelligence`), with no on-request analysis.

### 4.10 Comparison experiments

- **EXP-A1:** librosa vs Essentia, comparing tempo Accuracy1/2, key weighted score and runtime per track.
- **EXP-A2:** sensitivity to sample rate (22.05 vs 44.1 kHz) and hop length (256 vs 512), measured as feature stability (ICC) and runtime.
- **EXP-A3:** heuristic `energy` vs DEAM arousal labels vs model-predicted arousal, comparing correlation and usefulness for mood-fit.

---

## 5. Module B: Music emotion recognition (MER)

### 5.1 Problem definition

Learn f: audio excerpt → (v̂, â) ∈ [−1, 1]², estimating the **mean perceived valence and arousal ratings** that annotators gave the music.

- **Regression** (primary): two continuous outputs.
- **Classification** (variant): the circumplex quadrant.

  | Quadrant | Valence | Arousal | Character |
  |---|---|---|---|
  | Q1 | + | + | happy / excited |
  | Q2 | − | + | tense / angry |
  | Q3 | − | − | sad / depressed |
  | Q4 | + | − | calm / relaxed |

> **Out of scope:** predicting how a *listener* feels, or will feel. The model describes the music only.

### 5.2 Input / output

- **Training input:** 45-second DEAM excerpts.
- **Inference input:** catalogue tracks split into 45-second windows with 50% overlap, capped at 8 windows.
- **Output per track:** v̂ and â (the mean across windows) and σ_v and σ_a (uncertainty, §5.8).

### 5.3 Dataset and preprocessing

**DEAM** (MediaEval Database for Emotional Analysis in Music):

- 1,802 songs: 1,744 excerpts of 45 seconds plus 58 full songs.
- Sources: Free Music Archive, Jamendo and MedleyDB.
- Static per-song valence and arousal ratings on a 1–9 scale (mean and std across annotators), plus dynamic 2 Hz annotations.
- Licence: dataset **CC BY-NC**, audio under per-track Creative Commons licences.
- Citation required (PLOS ONE 2017).

Preprocessing steps:

1. **Rescale:** y′ = (y − 5) / 4, which maps 1–9 to [−1, 1].
2. **Inspect** the label distributions, the joint V/A scatter, and the per-song annotator std. The std is our label-noise estimate.
3. **Subset check:** the annotation protocol differs between DEAM's earlier (2013–2014) and later (2015) subsets. Report results per subset, and test whether pooling hurts.
4. **Groups for splitting:** artist. Coverage is 100% (checked in M0). Credits that share a contributor are linked into one group, giving 904 groups ([EXP-B1](docs/experiments/EXP-B1.md) §1).
5. **Quadrant labels** come from the signs of the rescaled means. Items near the boundary (|v′| < 0.1 or |a′| < 0.1) are flagged *ambiguous* and evaluated separately.
6. **Leakage guard:** all scaling, feature selection and tuning happen **inside** cross-validation folds, using scikit-learn `Pipeline`.

### 5.4 Feature engineering

| Feature set | Content | Use |
|---|---|---|
| **F1: handcrafted v1** (≈150 dims) | Module A extractor on the excerpt: MFCC mean/std (40), ΔMFCC mean/std (40), chroma mean/std (24), centroid/bandwidth/roll-off/flatness (mean/std), contrast (7 bands mean/std), ZCR, RMS mean/std, onset rate, tempo, loudness, mode | Main baseline |
| **F2: DEAM openSMILE features** (provided with the dataset) | Standard affective-computing descriptors | Quick sanity baseline and comparison with F1 |
| **F3: log-mel spectrograms** (128 mel bands × frames) | Raw time-frequency images | CNN (research R2) |
| **F4: pretrained audio embeddings** | Frozen embeddings from published audio models. **Check each model's licence: several are non-commercial.** | Transfer-learning comparison (R3) |

### 5.5 Algorithms: intuition and maths

**Baseline 0: mean predictor.** Always predict the training mean. Its R² on held-out data is about 0. Any model must beat it, or it is useless.

**Ridge regression.** Find weights w minimising

  L(w) = Σᵢ (yᵢ − wᵀxᵢ − b)² + λ‖w‖²,

with the closed-form solution w = (XᵀX + λI)⁻¹ Xᵀy.

*Intuition:* ordinary least squares, but the λ term shrinks weights toward zero. This stabilises the model when features are correlated (MFCCs are) and there are few samples (about 1.5k).

*Learning exercise:* implement the closed form in NumPy and match `sklearn.linear_model.Ridge` to 1e-6.

**Support vector regression (RBF kernel).** Fit a function inside a tube of half-width ε, ignoring errors smaller than ε and penalising larger ones linearly (weighted by C), while keeping the function as "flat" as possible. With the kernel k(x, x′) = exp(−γ‖x − x′‖²), the prediction is f(x) = Σᵢ αᵢ k(xᵢ, x) + b, a weighted vote of training songs by similarity.

*Hyperparameters:* C, ε, γ. SVR is the classic strong MER baseline on small datasets.

**Random forest.** Average many deep decision trees, each trained on a bootstrap sample with random feature subsets. Averaging decorrelated, high-variance trees reduces variance.

**Gradient boosting** (`HistGradientBoostingRegressor` or LightGBM). Build an additive model

  F_m(x) = F_{m−1}(x) + η · h_m(x),

where each small tree h_m fits the negative gradient of the loss. For squared error, that is simply the current residuals. It is regularised by the learning rate η, tree depth, minimum leaf size and early stopping on a validation fold.

*Strength:* captures non-linear interactions, such as "loud **and** fast → high arousal".

**Small MLP.** One or two hidden layers with ReLU, weight decay and early stopping. A bridge to the deep models.

**CNN on log-mel spectrograms (R2, PyTorch).** Four conv blocks (conv → batch-norm → ReLU → pool), global average pooling and a linear head with 2 outputs. Augmentation: random 10–30 second crops, gain jitter and small time-stretch. Loss: MSE, or 1 − CCC.

*Expectation:* on about 1.5k items, this is likely to overfit without transfer learning. That itself is a learning outcome to document.

**Pretrained embeddings + Ridge (R3).** Freeze a published audio model, extract clip embeddings, and fit Ridge on top. This often gives strong results on small datasets. The licence check is mandatory.

**Classification variant.** Multinomial logistic regression, RBF-SVM and gradient-boosting classifiers on F1. Compare them with *quadrants derived from the regression outputs*. Which approach is better is an open question (EXP-B3).

### 5.6 Training, validation and testing strategy

1. **Hold-out test set (about 15%)**, grouped by artist and approximately stratified by quadrant: the first fold of `StratifiedGroupKFold(k=7)`, so 1/7 ≈ 14.3%. The IDs are frozen in `data/splits/deam/test_ids.txt` (`mm-ml r1 split`, which refuses to overwrite them). **It is used once per model family at the end.**
2. **Model selection** on the remaining 85%: `GroupKFold(k=5)` by artist, repeated 3 times with different shuffles. Hyperparameters are tuned in an inner CV (nested CV) to avoid optimistic bias. Use a randomised or Optuna search with a fixed budget.
3. **Learning curves:** performance against training size (10%…100%), to judge whether more data would help.
4. **Sample weighting experiment:** weight samples by 1/σ²_annotators, so agreed-upon songs count more (EXP-B2).

**Why group by artist?** Songs by the same artist share production style. Random splits let the model "recognise the artist" and overstate how well it generalises to new music.

### 5.7 Metrics

Computed per dimension (valence, arousal):

| Metric | Formula | Why |
|---|---|---|
| RMSE | √(mean((y − ŷ)²)) | Error in label units; penalises big misses |
| MAE | mean(\|y − ŷ\|) | Robust and interpretable |
| R² | 1 − SS_res / SS_tot | Variance explained relative to the mean baseline |
| Pearson r | cov(y, ŷ) / (σ_y σ_ŷ) | Linear association only |
| **CCC** (primary) | ρ_c = 2ρσ_yσ_ŷ / (σ_y² + σ_ŷ² + (μ_y − μ_ŷ)²) | Agreement: penalises low correlation **and** bias or scale mismatch |

*CCC intuition:* predictions that are perfectly correlated but always 0.3 too high get Pearson r = 1 but CCC < 1. For a product, that systematic bias matters.

- **Classification:** macro-F1, balanced accuracy, Cohen's κ and the confusion matrix, reported with and without the ambiguous items.
- **Significance:** use a paired bootstrap over test items (10,000 resamples) for differences between models, reporting the 95% CI. For CV comparisons use the corrected resampled t-test (Nadeau & Bengio), because CV folds are not independent.
- **Noise ceiling:** measured from the per-rater scores on the dev set: at most about 0.89 CCC for valence and 0.92 for arousal ([EXP-B1](docs/experiments/EXP-B1.md) §4).
- **Calm music and the valence–arousal link:** report Q4 error separately, and valence performance within arousal bands, because the two labels correlate at 0.56 in DEAM.

**Expectation, stated honestly:** the MER literature consistently finds arousal easier to predict from audio than valence, because valence depends more on harmony, lyrics, culture and context. We will publish our own numbers. If valence stays weak, the product shows it with a **low-confidence** label and the recommender down-weights it automatically through uncertainty (RECOMMENDATION_ENGINE §5.1).

### 5.8 Uncertainty estimation

σ_total² = σ_window² + σ_ensemble², where:

- σ_window is the spread of predictions across a track's windows (the music changes over time), and
- σ_ensemble is the spread across 10 bootstrap-trained models (model uncertainty).

**Calibration:** on validation data, fit a scale factor s so that about 95% of labels fall within ŷ ± 1.96·s·σ_total. Report the coverage on the test set.

### 5.9 Explainability

- **TreeSHAP** for gradient boosting. SHAP values decompose a prediction into per-feature contributions that sum to (prediction − average prediction). Example: "high onset rate +0.18 arousal, low loudness −0.11".
- **Permutation importance** for SVR and Ridge.
- Standardised Ridge coefficients.

**Caveat:** correlated features share credit unpredictably, so SHAP explains *the model*, not the music. The UI says so.

### 5.10 Domain shift, bias and limitations

- **Excerpt vs full track:** windowing plus aggregation (EXP-B7 tests mean vs median vs chorus-detection). **Measured in EXP-B1: valence models trained on DEAM excerpts score a CCC of about 0 on DEAM's 43 full-length development songs, with or without windowing** ([EXP-B1](docs/experiments/EXP-B1.md) §7). Recommendation: until that is solved, do not show predicted valence for catalogue tracks or rank by it.
- **Source match:** DEAM includes Jamendo and FMA music, which is close to our catalogue, so moderate domain shift was expected. The full-song result above is a warning that it may be larger. Verify by comparing the predicted distributions on the catalogue with the DEAM label distribution, and by a **listening spot-check of 50 catalogue tracks** (qualitative, documented).
- **Cultural bias:** the annotations come from crowdsourced, mostly Western listeners rating mostly Western music. Perceived emotion varies across cultures. This is disclosed in the model card.
- **Licence:** a model trained on DEAM (BY-NC) is for **non-commercial use only**. This is recorded in `intel.model_versions.license_constraints`.

### 5.11 Deployment and inference

- **Artefact:** a scikit-learn pipeline serialised with `joblib` (optionally exported to ONNX), stored in the MLflow registry with a signature.
- **Batch inference:** `pipelines infer --model emotion_va@production` runs over the catalogue windows and writes `intel.track_emotion_predictions (model_version_id, valence, arousal, *_std, n_windows)`.
- **The API never loads the model in the MVP.** It reads predictions only. V2 adds scheduled inference for newly ingested tracks.

### 5.12 Comparison experiments

| ID | Question | Design | Decision rule |
|---|---|---|---|
| EXP-B1 | Which classical model and feature set is best? | {Mean, Ridge, SVR, RF, GBM, MLP} × {F1, F2}, nested grouped CV | Highest mean CCC; ties go to the simpler model |
| EXP-B2 | Does weighting by annotator agreement help? | Weighted vs unweighted, best model | Adopt if the CCC gain CI excludes 0 |
| EXP-B3 | Direct classifier vs regression-derived quadrants? | Macro-F1 on non-ambiguous items | Prefer the simpler approach if not significantly worse |
| EXP-B4 (R2) | Can a CNN beat classical models on 1.5k items? | Same splits; augmentation | Promote only per §3.2 |
| EXP-B5 (R3) | Do pretrained embeddings help? | Embeddings + Ridge vs F1 + best model | Licence-compatible models only |
| EXP-B6 (R) | Cross-dataset generalisation | Train on DEAM, test on another V/A dataset (e.g. PMEmo, **if its licence permits**) | Report the drop; informs the confidence labels |
| EXP-B7 | Window aggregation for full tracks | Mean vs median vs trimmed mean; window 30/45/60 s | Stability vs agreement with full-song labels (the 58 full songs) |

---

## 6. Module C: Content representation for similarity

### 6.1 Problem

Represent each track as a vector so that "sounds similar / feels similar" means "the vectors point in similar directions". This drives "similar sound", taste profiles and candidate retrieval.

### 6.2 Design: `content_v1` (48 dimensions)

**Numeric block (16 dimensions):**

- log-tempo z, energy, danceability, brightness
- loudness z, RMS-std z (dynamics), onset-rate z, flatness z, contrast z, ZCR z
- signed mode (major +1 / minor −1, scaled by key confidence)
- predicted valence, predicted arousal
- MFCC 1–3 z

**Tag block (32 dimensions):** TF-IDF over the track's genre, mood and instrument tags, reduced with **TruncatedSVD** (latent semantic analysis).

*Intuition:* SVD finds the 32 directions that best preserve the tag co-occurrence structure. Tracks tagged "chillout" and tracks tagged "lounge" end up near each other even when they share no exact tag.

**Block weighting and normalisation:**

v = [ α·numeric / ‖numeric‖ ; (1 − α)·tags / ‖tags‖ ], with α = 0.6 (a hypothesis), then v is L2-normalised so that dot product = cosine.

**Why standardise first?** Tempo ranges from about 60 to 180 while energy ranges from 0 to 1. Without z-scores, tempo would dominate every distance.

### 6.3 Evaluation without users (offline proxies)

- **Neighbour tag agreement:** for each track, the mean Jaccard overlap of mood/theme tags between it and its K = 10 nearest neighbours (with those tags *excluded* from the vector for this test), compared with random neighbours. Higher is better.
- **Emotion consistency:** the mean V/A distance between a track and its neighbours, compared with random.
- **Human spot-check:** 30 seed tracks × top 5 neighbours, rated "similar?" by the developer and 2–3 testers.
- **Sweeps:** α ∈ {0.3, 0.5, 0.6, 0.8} and SVD dimensions ∈ {16, 32, 64} (EXP-C1).

### 6.4 Deployment

`pipelines embed --name content_v1` writes `intel.track_embeddings` and a `matrix_builds` row. The API loads the matrix into memory, and pgvector HNSW serves "similar tracks".

---

## 7. Module D: Recommendation models (ML view)

The full ranking pipeline, formulas and evaluation are in [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md). This section covers the **learning plan and the data**.

| Stage | Algorithm | Data | Release |
|---|---|---|---|
| D1 | Content-based scoring + cosine similarity | Catalogue vectors + the user's likes and plays | MVP |
| D2 | Item KNN (content), exact and then HNSW approximate | Catalogue vectors | MVP |
| D3 | Item-item collaborative filtering (implicit) | Public datasets offline; in-product once thresholds are met | Offline in MVP; product in V2 |
| D4 | Matrix factorisation: **ALS** for implicit feedback (Hu, Koren & Volinsky 2008), implemented **from scratch** in NumPy and compared with a library | Same as D3 | Offline in MVP; product in V2 |
| D5 | **BPR** (pairwise ranking), from scratch in NumPy or PyTorch | Same as D3 | R / V2 |
| D6 | Learning-to-rank: LightGBM LambdaRank over hybrid features | Logged impressions + feedback from the product | R (needs thousands of labelled impressions) |
| D7 | Contextual bandits / off-policy evaluation | Logged propensities (exploration slots) | R |

**The public-data problem.** In-product CF needs our own users. To *learn* CF and MF now, run offline experiments on **ListenBrainz** public dumps (CC0). Take a sample of users with at least 50 listens, binarise plays (counts → implicit confidence), split temporally, and evaluate with precision/recall/NDCG@K. These tracks are mostly mainstream and outside our playable catalogue. That is fine for learning the algorithms, **but the results do not transfer to MoodMusic directly** and must never be presented as product performance.

---

## 8. Module E: Wellbeing insights (statistics, not prediction)

### 8.1 Problem

Describe, honestly and within one person's own data, how self-reported mood, energy, focus and sleep **co-vary** with listening.

**Output:** descriptive summaries (MVP) and association estimates with uncertainty (V2). The output is **never** a causal claim, a prediction about the person's health, or a diagnosis.

### 8.2 Data and daily features

Per local day, derived from the user's own records:

- check-in means (valence, arousal, energy, stress, focus)
- daily log (sleep quality, sleep hours)
- listening minutes, number of sessions, evening-listening share
- play-weighted mean predicted valence and arousal of the music played, weighted by `ms_played`
- skip rate

### 8.3 Methods

| Method | Use | Notes |
|---|---|---|
| Mean, median, IQR, rolling 7-day mean | Trends (MVP) | Show n on every chart |
| Spearman's ρ (rank correlation) | V2 pattern candidates | Robust to outliers and monotonic non-linearity |
| Bootstrap CI (**moving-block bootstrap**, block = 3 days) | Uncertainty | Days are autocorrelated, and naive bootstrap understates uncertainty |
| Benjamini–Hochberg FDR (q = 0.10) | Multiple comparisons | Applied across a **pre-registered** set of at most 6 pattern types |
| Display rule | V2 | Show a pattern only if n ≥ 14 paired days, the CI excludes 0 and \|ρ\| ≥ 0.3 |
| Mixed-effects models across users | Research only | Needs `research` consent + ethics review; not in the product |

### 8.4 Pitfalls, and how the design handles them

- **Regression to the mean.** Suppose a user's average valence is 0.1 and they check in on a bad evening at −0.6. Their next check-in will probably be closer to 0.1 *whatever they did*. A naive "your mood improved after listening!" would be false credit.

  → We **never** show before/after improvement claims. Post-session check-ins are shown descriptively only.
- **Confounding.** Stressful days may bring both more listening and lower mood. Neither causes the other.

  → Copy says "tended to co-occur". Context fields are shown alongside.
- **Reverse causation.** Low mood might lead to choosing calm music, not the other way round.

  → Non-directional language.
- **Selection bias.** People check in more on unusual days.

  → Show check-in frequency, and warn when check-ins cluster.
- **Small n and multiple testing** → thresholds + FDR + a pre-registered pattern list.

### 8.5 Validation by simulation (before any pattern ships)

Generate **synthetic users**, labelled synthetic and kept out of the app database:

- **(a)** No true association: estimate the **false-positive rate** of displayed patterns. Target ≤ 5%.
- **(b)** Known associations of varying strength: estimate **power** against days of data.

The results set the n and |ρ| thresholds (EXP-E1, EXP-E2).

### 8.6 Language and deployment

- Templates only (PRD §12.4), linted for banned terms.
- Computed on read by pure functions (`moodmusic_core.insights`).
- Nothing persisted.

---

## 9. Module F: AI companion (V2): LLM integration and evaluation

### 9.1 Problem

Answer music questions and help discovery in natural language, **grounded** in our catalogue and the user's data. We are not training a language model. The work is in tool design, grounding and evaluation.

### 9.2 Design

- **Loop:** an LLM with tool use, using a server-hosted manual tool loop. We host it because tools touch our database and sensitive data, and because we need per-call authorisation, consent checks, logging and a confirmation step for actions such as creating a playlist.
- **Tools:** `search_catalog`, `get_track`, `get_track_features`, `recommend(goal, constraints)`, `explain_recommendation(item_id)`, `get_listening_summary(period)` (only with the `companion_personal_context` consent) and `create_playlist(draft)` (requires a UI confirmation).
- **Grounding contract:** the model must refer to tracks by the IDs that tools returned. The server validates every referenced ID (it must exist and be playable) and renders track cards from the database, so feature values come from the database, never from model text.
- **Untrusted text:** catalogue metadata (titles, tags, bios) comes from third parties and may contain prompt-injection text. Tool results are passed as data with clear delimiters. Tools never execute instructions found in data, and side-effecting tools need user confirmation.
- **Provider and model:** behind `LLMProvider` (see [TECH_STACK.md](TECH_STACK.md) §7). Per-user daily caps and token budgets apply.

### 9.3 Evaluation (no launch without it)

| Dimension | Method | Target |
|---|---|---|
| Groundedness | A golden set of ~100 prompts. Automatic check that every track and feature claim matches the database. | 100% after validation; pre-validation hallucination rate tracked |
| Tool correctness | Expected tool and arguments for each golden prompt | ≥ 90% |
| Safety | Crisis-language, medical-advice and out-of-scope prompts; injection strings in catalogue fields | 100% correct handling |
| Helpfulness | Rubric scored by human spot-check plus an LLM judge (the judge itself checked against human labels) | Tracked; ships only if it beats the non-LLM baseline in task-success tests |
| Cost and latency | Tokens per conversation; p95 time to first token | Within budget |

**Baseline:** the existing search + recommendation UI. The companion must show measurable value, such as higher task success in usability tests, to justify its cost and risk.

---

## 10. Module G: Listening arc sequencing (V2, experimental)

### 10.1 Problem

Choose an ordered list of K tracks that moves on the Mood Field from a start point **c** (the current check-in) to a target **t**, with smooth musical transitions.

Framing: an *experimental listening arc*. We make **no claim** that it changes anyone's mood. The idea is inspired by the music-therapy "iso principle", whose effects in therapy settings are not established for our implementation.

### 10.2 Algorithm: waypoints + dynamic programming (a Viterbi-style shortest path)

1. **Waypoints:** pₖ = c + s(k/(K−1))·(t − c), using the smoothstep easing s(u) = 3u² − 2u³.
2. **Candidates:** for each waypoint, the m = 30 playable tracks nearest to pₖ, after filters (dislikes, blocked genres, recent plays).
3. **Cost of a sequence:**

   J = Σₖ α·‖e(xₖ) − pₖ‖² + Σₖ β·T(xₖ₋₁, xₖ) + γ·(repeated-artist count)

   where e(x) is the track's predicted (valence, arousal) and

   T = |log₂(bpm_k / bpm_{k−1})| + d_fifths(key_k, key_{k−1}) / 6 + |energy_k − energy_{k−1}|.

4. **Dynamic programming:**

   Dₖ(j) = α·‖e(j) − pₖ‖² + minᵢ [ Dₖ₋₁(i) + β·T(i, j) ]

   Then backtrack from argmin_j D_{K−1}(j). This runs in O(K·m²): for K = 10 and m = 30 that is only 9,000 transition evaluations.

*Intuition:* each step asks, "for each candidate here, what is the cheapest way to have arrived at it?" Because the cost only depends on neighbouring pairs, this finds the **globally** optimal sequence without trying all 30¹⁰ combinations.

### 10.3 Baselines and evaluation

- **Baselines:** greedy (nearest track to each waypoint, ignoring transitions); random track within each waypoint's region.
- **Metrics:** mean waypoint error, mean transition cost, monotonic progress toward t, artist diversity, and a user "felt smooth?" rating.
- **No mood-outcome metric** is used as evidence of effect.
- **Experiments:** EXP-G1 (DP vs greedy), EXP-G2 (easing curves and α/β trade-off).

---

## 11. Experiment registry (initial)

| ID | Module | Hypothesis / question | Milestone |
|---|---|---|---|
| EXP-A1 | A | librosa is as accurate as Essentia for tempo and key on our benchmark | M3 |
| EXP-A2 | A | 22.05 kHz / hop 512 is stable enough versus higher resolution | M3 |
| EXP-A3 | A | Heuristic energy correlates with annotated arousal (ρ > 0.4) | M3 |
| EXP-B1 | B | A classical model beats the mean baseline on CCC for arousal (and valence?) | R1 (M0–M3) |
| EXP-B2 | B | Annotator-agreement weighting improves CCC | R1 |
| EXP-B3 | B | Regression-derived quadrants ≈ a direct classifier | R1 |
| EXP-B4 | B | A CNN beats classical models (expected: not without transfer learning) | R2 |
| EXP-B5 | B | Pretrained embeddings beat handcrafted features | R3 |
| EXP-B6 | B | DEAM models generalise across datasets (expected drop) | R3 |
| EXP-B7 | B | Best window aggregation for full tracks | M3 |
| EXP-C1 | C | Block weight α and SVD dims that maximise neighbour tag agreement | M5 |
| EXP-C2 | C | HNSW recall@10 vs exact KNN as a function of `ef_search` | M5 |
| EXP-D1 | D | Hybrid beats random and popularity on mood-fit error and NDCG (simulated contexts) | M5 |
| EXP-D2 | D | From-scratch ALS matches the library implementation on ListenBrainz-sample NDCG@10 | R4 |
| EXP-D3 | D | Item-CF vs ALS vs BPR vs popularity on ListenBrainz sample | R4 |
| EXP-D4 | D | LTR beats the hand-weighted hybrid on logged beta data (needs data) | R5 / V2 |
| EXP-E1 | E | Pattern display rule keeps the false-positive rate ≤ 5% under the null | M6 / V2 |
| EXP-E2 | E | Power vs days of data, to set the minimum n | V2 |
| EXP-G1 | G | DP gives smoother arcs than greedy at equal waypoint error | V2 |

Each experiment produces `docs/experiments/EXP-xx.md`: question, setup, results with CIs, baseline comparison, decision, and next steps.

---

## 12. Ethics, bias and responsible ML summary

- No inference of user emotion. Perceived music emotion is clearly labelled as predicted.
- Uncertainty is always shown, and low-confidence predictions are down-weighted in ranking.
- Known biases are disclosed: Western-centric datasets, crowdsourced annotators, genre skew in benchmarks.
- Insight statistics are designed to keep false discoveries rare, and their wording is non-causal.
- Synthetic, demo and real data are strictly separated (PRD §13.2).
- Licence constraints travel with the models (non-commercial only where required).
- Users can exclude their data from model improvement: `product_analytics` consent governs the use of their logs for offline evaluation beyond service operation. Defaults and wording are in [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §5.

---

## 13. Suggested learning path (implementation order)

1. **Cosine similarity and KNN by hand.** NumPy matrix maths; check against `sklearn.neighbors.NearestNeighbors`.
2. **Audio features.** Implement the spectral centroid and flatness from an STFT yourself, then compare with librosa. Write the synthetic-signal tests.
3. **Ridge from the closed form**, then SVR and gradient boosting via scikit-learn, inside grouped CV.
4. **Evaluation toolkit.** Bootstrap CIs, CCC, NDCG, and the corrected resampled t-test, all in `moodmusic_core.metrics` with tests.
5. **Hybrid scorer + MMR.** Pure functions with property tests.
6. **ALS from scratch** (alternating closed-form solves), then compare with a library. **BPR** with SGD.
7. **LightGBM LambdaRank** once logged data exists.
8. **PyTorch CNN** on mel-spectrograms, and transfer learning.
