# EXP-B1: Classical emotion models on DEAM

- **Status:** In progress (2026-12-22). Five models are trained and compared on feature set F1, on the development set. **SVR is the current choice for both dimensions.** Feature set F2 and the final test-set run are still open. Valence does **not** work on full-length songs yet (section 7).
- **Question:** which classical model and feature set predicts valence and arousal best? ([ML_STRATEGY.md](../../ML_STRATEGY.md) §5.12)
- **Data:** DEAM (Aljanaki, Yang & Soleymani 2017, *PLOS ONE*), CC BY-NC. All numbers here are **real**. Except for the split table, they use the **development set only**.

```powershell
py -m uv run mm-ml r1 split --deam-dir data/interim/deam          # refuses to overwrite the frozen split
py -m uv run mm-ml r1 baseline-mean --deam-dir data/interim/deam
py -m uv run mm-ml r1 explore --deam-dir data/interim/deam
py -m uv run mm-ml r1 features <data-root>\interim\deam\MEMD_audio --workers 8
py -m uv run mm-ml r1 train --deam-dir data/interim/deam --model svr   # ridge, svr, random_forest, gradient_boosting, mlp
py -m uv run mm-ml r1 compare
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

![Scatter of valence against arousal for the 1,544 development songs. The points run diagonally from sad and low-energy to happy and energetic, with few songs in the tense and calm corners.](figures/deam-labels.svg)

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

## 6. Five models on feature set F1

**Setup.** 136 features per song (timbre, harmony, rhythm, loudness), 1,544 development songs. The outer loop is 5 artist-grouped folds × 3 repeats. Settings are chosen by random search in 4 grouped inner folds that never see the outer validation songs. Search budgets are in [`ml/configs/EXP-B1.yaml`](../../ml/configs/EXP-B1.yaml). Mean ± standard deviation over the 15 folds:

| | Valence CCC | Valence RMSE | Arousal CCC | Arousal RMSE | Training time |
|---|---|---|---|---|---|
| Mean baseline (§3) | 0 | 0.291 | 0 | 0.321 | – |
| Line from the *true* other label | 0.47 | – | 0.47 | – | – |
| Ridge | 0.650 ± 0.039 | 0.213 | 0.677 ± 0.034 | 0.231 | 1.5 min |
| **SVR (RBF)** | **0.675 ± 0.032** | **0.207** | 0.701 ± 0.032 | 0.222 | 2.5 min |
| Random forest | 0.634 ± 0.033 | 0.207 | 0.671 ± 0.041 | 0.220 | 11 min |
| Gradient boosting | 0.664 ± 0.035 | 0.207 | **0.712 ± 0.034** | **0.214** | 13 min |
| MLP | 0.653 ± 0.030 | 0.216 | 0.686 ± 0.036 | 0.229 | 8 min |
| Noise ceiling (§4) | 0.89 | – | 0.92 | – | – |

The "line from the true other label" row is not a usable model. It shows what the correlation between valence and arousal is worth by itself: a perfect energy detector would score 0.47 on valence.

Training times are with 6 workers while two models trained side by side.

**Is the best model really better?** Difference in CCC between the best model and each other one, with the corrected resampled t-test (Nadeau & Bengio), because folds share training songs:

| Valence: SVR minus | Difference (95% CI) | p | Arousal: gradient boosting minus | Difference (95% CI) | p |
|---|---|---|---|---|---|
| Gradient boosting | 0.011 (−0.010, 0.032) | 0.29 | SVR | 0.011 (−0.007, 0.030) | 0.22 |
| MLP | 0.022 (0.001, 0.042) | 0.037 | MLP | 0.026 (−0.003, 0.056) | 0.078 |
| Ridge | 0.026 (0.010, 0.041) | 0.004 | Ridge | 0.035 (0.006, 0.064) | 0.020 |
| Random forest | 0.041 (0.019, 0.064) | 0.001 | Random forest | 0.042 (0.021, 0.062) | 0.001 |

The p-values are not adjusted for making four comparisons. After a Holm correction, SVR still beats Ridge and random forest on valence, and gradient boosting still beats only random forest on arousal.

**Choice on F1: SVR for both.** It is best on valence, and on arousal it is not distinguishable from gradient boosting, so the simpler model wins the tie (ML_STRATEGY §5.12). Ridge is close behind and easier to explain.

**Note on the search range.** The first Ridge run kept choosing the lowest allowed penalty for arousal, so the range was widened from 1–10⁴ to 0.01–10⁴ before the other models ran. Ridge's scores did not change (0.650 / 0.677).

## 7. Where the models fail

SVR, out-of-fold predictions of the first repeat. CCC inside a narrow group is always lower than overall, because there is less variation to explain. Compare RMSE and bias as well.

| Group | Songs | Valence CCC | Valence RMSE | Valence bias | Arousal CCC | Arousal RMSE | Arousal bias |
|---|---|---|---|---|---|---|---|
| Q1 happy | 554 | 0.35 | 0.19 | −0.10 | 0.33 | 0.19 | −0.09 |
| Q2 tense | 196 | 0.19 | 0.26 | **+0.19** | 0.33 | 0.24 | −0.15 |
| Q3 sad | 588 | 0.43 | 0.20 | +0.08 | 0.44 | 0.21 | +0.09 |
| Q4 calm | 206 | 0.29 | 0.23 | **−0.15** | 0.18 | 0.29 | **+0.19** |
| 2013 excerpts | 625 | 0.76 | 0.21 | +0.03 | 0.56 | 0.26 | −0.03 |
| 2014 excerpts | 876 | 0.61 | 0.20 | −0.02 | 0.80 | 0.19 | +0.03 |
| **2015 full songs** | **43** | **0.00** | **0.32** | 0.00 | 0.45 | 0.24 | 0.00 |

1. **Valence does not work on full-length songs.** All five models score between −0.14 and 0.00 there, and their error (0.32 to 0.35) is larger than always predicting those songs' average (0.28). The catalogue consists of full songs, so this matters more than the averages above.
   - Cutting each song into 45-second windows and averaging the predictions, as planned for production, did not help: CCC 0.01 (95% interval −0.24 to 0.25). This was a one-off check, not yet a repository command.
   - On these songs the valence predictions correlate with *true arousal* (r = 0.49) and not with true valence (r = 0.01). In the training excerpts, energetic music is mostly happy. In these 43 songs it is not (r = −0.22), and the model seems to carry the old pattern over.
   - Caution: 43 songs is few, they have about 5 raters each, and they also differ from the excerpts in source and year. This shows that the model does not transfer to them. It does not show that length is the reason.
2. **Calm (Q4) and tense (Q2) songs are pulled towards the common corners.** Calm songs are predicted as more energetic and less pleasant than they are, tense songs as more pleasant. The "relax" and "wind down" goals depend on Q4.
3. **On excerpts, valence is more than energy detection.** Within the low, middle and high thirds of arousal, SVR still reaches a valence CCC of 0.59, 0.58 and 0.42.

## 8. Limits of these results

- They are development-set estimates. The model was picked because it scored best here, so its score is slightly optimistic. The test set has not been used.
- The result files name commit 9d46063, but the training code was not committed when they were made. From now on every result also records a digest of the code. Ridge and SVR should be rerun from the commit that contains this code, and must give the same numbers.
- Search budgets were small for the slow models (8 candidates for random forest, 12 for gradient boosting).

## 9. Next steps

1. Rerun Ridge and SVR from the committed code.
2. Look for valence features that hold on full songs, before M3 shows a predicted valence for any catalogue track. EXP-B7 (windowing) and EXP-B5 (pretrained embeddings) are the planned routes.
3. Feature set F2 (DEAM's own openSMILE features, `features.zip`, 574 MB; needs the product owner's approval), to finish the comparison.
4. EXP-B2 (weighting by rater agreement) and EXP-B3 (quadrants), then the single test-set run.
