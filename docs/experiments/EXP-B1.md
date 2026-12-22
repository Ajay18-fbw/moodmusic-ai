# EXP-B1: Classical emotion models on DEAM

- **Status:** Started 2026-12-22. The split is frozen, and the exploration and mean baseline are done. **No audio model has been trained yet**; that needs `DEAM_audio.zip`.
- **Question:** which classical model and feature set predicts valence and arousal best? ([ML_STRATEGY.md](../../ML_STRATEGY.md) §5.12)
- **Data:** DEAM (Aljanaki, Yang & Soleymani 2017, *PLOS ONE*), CC BY-NC. All numbers here are **real**. Except for the split table, they use the **development set only**.

```powershell
py -m uv run mm-ml r1 split --deam-dir data/interim/deam          # refuses to overwrite the frozen split
py -m uv run mm-ml r1 baseline-mean --deam-dir data/interim/deam
py -m uv run mm-ml r1 explore --deam-dir data/interim/deam
```

## 1. Frozen split

| | Songs | Artist groups | Q1 | Q2 | Q3 | Q4 |
|---|---|---|---|---|---|---|
| Development | 1,544 | 775 | 554 (35.9%) | 196 (12.7%) | 588 (38.1%) | 206 (13.3%) |
| Test | 258 (14.3%) | 129 | 93 (36.0%) | 33 (12.8%) | 98 (38.0%) | 34 (13.2%) |

- The IDs are in [`data/splits/deam/`](../../data/splits/deam/), seed 20261221. The seed was fixed before the split was looked at. `ml/tests/test_frozen_split.py` fails if the IDs change.
- **The test set is used once per model family, at the end.** Nothing below was computed on it.
- By year, the test set holds 119 songs from 2013, 124 from 2014 and 15 from 2015. Fifteen songs are too few for a separate 2015 test result.

### How artists are grouped

DEAM's artist field is a free-text credit, so one act appears under several names. Credits that share a contributor are linked, and linked credits form one group (`moodmusic_ml.mer.artists`):

- collaborations: "Assif Tsahar" and "Assif Tsahar & Tatsuya Nakatani"
- spelling: "&", "and" and `&amp;`; accents; punctuation; a leading "The"
- titles glued onto the artist: "Kevin MacLeod" and "Kevin MacLeod-Night On The Docks"

This turns 948 credits into **904 groups**, at most 23 songs each. All 31 merges were read by hand. Four look coincidental ("The Men" with "Animals & Men", "Moore & Sons" with "Moore and Gardner", "Andrea" with "Andrea Baroni", "Friends or Whatever" with "Height With Friends"). They are kept: a needless merge makes a group slightly larger, but a missed one leaks an artist into the test set.

With exact-name grouping, 147 of the 1,544 development songs (9.5%) would have shared an artist with their own training fold.

## 2. Why grouping matters: the artist-only predictor

This predictor never hears the music. It returns the artist's average label from the training fold, or the overall mean for an unknown artist.

| CCC, 5 folds × 3 repeats | Valence | Arousal |
|---|---|---|
| Random folds | **0.41** | **0.46** |
| Artist-grouped folds | 0.00 | 0.00 |

A random split would give a model that much credit for recognising artists. When comparing with published DEAM results, check how they split the data first.

## 3. The numbers to beat: mean baseline

Grouped 5-fold cross-validation, 3 repeats, mean ± standard deviation across the 15 folds.

| | Valence | Arousal |
|---|---|---|
| CCC | 0 (by construction) | 0 (by construction) |
| RMSE | 0.291 ± 0.015 | 0.321 ± 0.010 |
| MAE | 0.240 ± 0.013 | 0.270 ± 0.010 |
| R² | −0.015 ± 0.020 | −0.009 ± 0.017 |

## 4. The most any model could reach: noise ceiling

Each label averages a median of 10 raters (15,243 ratings in total). Reliability is the share of the variance in those averages that comes from the songs, not from who happened to rate them. A model that knew every song's true average would correlate with the labels at √reliability, and CCC cannot exceed that.

| | Valence | Arousal |
|---|---|---|
| Reliability, ICC(1,k) | 0.80 | 0.84 |
| Split-half check (Spearman–Brown) | 0.80 | 0.84 |
| **Ceiling for Pearson r and CCC** | **0.89** | **0.92** |

**This corrects the first reading in SPIKE-M0.** Single raters disagree a lot (standard deviation about 0.37, against 0.29–0.32 between songs), and that was read as "noisy labels, so expect modest scores". Averaging about 10 raters removes most of that noise. Label noise leaves plenty of room, so if a model scores far below 0.89 / 0.92, the cause is features, model or data size.

The ceiling treats every rater as interchangeable, so a rater who always scores high counts as noise. It is an estimate for these raters, not a universal limit.

## 5. What the labels look like

![Scatter of valence against arousal for the 1,544 development songs. The points run diagonally from sad and low-energy to happy and energetic, with few songs in the tense and calm corners.](figures/deam-labels.png)

| Development set | 2013 | 2014 | 2015 | All |
|---|---|---|---|---|
| Songs | 625 | 876 | 43 | 1,544 |
| Valence mean (std) | −0.05 (0.34) | 0.00 (0.25) | −0.04 (0.28) | −0.02 (0.29) |
| Arousal mean (std) | −0.01 (0.31) | −0.07 (0.33) | −0.08 (0.26) | −0.05 (0.32) |
| Valence–arousal correlation | 0.59 | 0.62 | −0.22 | 0.56 |
| Reliability: valence / arousal | 0.84 / 0.83 | 0.73 / 0.86 | 0.80 / 0.55 | 0.80 / 0.84 |
| Ambiguous songs | 204 (33%) | 310 (35%) | 15 (35%) | 529 (34%) |

1. **Valence and arousal move together (r = 0.56).** Happy songs here are mostly energetic, and sad ones mostly quiet. A model can score on valence by detecting energy, so also report how well it predicts valence *within* similar arousal levels.
2. **Calm and tense music is rare.** Without ambiguous songs, only 97 development songs are clearly calm (Q4) and 92 clearly tense (Q2). The "relax" and "wind down" goals depend on Q4, so every model reports Q4 error separately.
3. **2014 valence is the weakest large block of labels** (reliability 0.73, narrower spread). Report results by year, as §5.3 step 3 requires.
4. **2015 differs, but it is small.** 43 songs, about 5 raters each instead of 10, and full songs instead of excerpts. Don't read much into its correlation.
5. One song (ID 1968) has an averaged arousal that disagrees with its own rater scores, by 0.155 on the [−1, 1] scale. The published average is kept.

## 6. Next steps

1. Download `DEAM_audio.zip` (1.34 GB; needs the product owner's approval).
2. Extract feature set F1, then run Ridge, SVR, random forest, gradient boosting and MLP with nested grouped cross-validation.
3. Compare everything with sections 3 and 4.
