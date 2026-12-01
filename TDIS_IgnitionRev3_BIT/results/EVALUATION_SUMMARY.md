# Evaluation summary -- TDIS_IgnitionRev3_BIT

All numbers: **real population** (every Texas res-5 hexagon, every day), Texas only, test years never used for any choice. Operating thresholds are chosen on validation 2023-24 and applied to test.

## 24-hour product (lead 0) -- test years [2025, 2020, 2026]

2,402,640 hex-days, 71,057 fires, base rate 0.0296

| Variant | AUC-ROC | AUC-PR | Lift | Recall/Prec @0.5 | Flagged @0.5 | East AUC-ROC | West AUC-ROC | Recall @20% budget | Brier raw -> cal |
|---|---|---|---|---|---|---|---|---|---|
| rev3 | 0.7525 | 0.1047 | 3.54x | 0.6138 / 0.0699 | 0.2597 | 0.6852 | 0.8491 | 0.5409 | 0.17443 -> 0.02763 |
| bit_tuned | 0.7516 | 0.1048 | 3.544x | 0.6174 / 0.0691 | 0.2642 | 0.6849 | 0.8489 | 0.5399 | 0.1771 -> 0.02763 |
| bit_best | 0.7516 | 0.1048 | 3.544x | 0.6174 / 0.0691 | 0.2642 | 0.6849 | 0.8489 | 0.5399 | 0.1771 -> 0.02763 |
| blend | 0.7523 | 0.105 | 3.55x | 0.6154 / 0.0696 | 0.2616 | 0.6852 | 0.8493 | 0.5413 | 0.17563 -> 0.02763 |

Reference (Rev3 as published): AUC-ROC 0.7527, AUC-PR 0.1048. A close match from `rev3` confirms the replica.

**Operating points chosen on validation, measured on test**

| Variant | Rule | Threshold | Recall | Precision | Share flagged |
|---|---|---|---|---|---|
| rev3 | best F1 | 0.7293 | 0.2518 | 0.1431 | 0.052 |
| rev3 | recall 50% | 0.5541 | 0.53 | 0.0817 | 0.1919 |
| rev3 | recall 70% | 0.4409 | 0.7051 | 0.0596 | 0.3497 |
| rev3 | recall 80% | 0.3743 | 0.7967 | 0.0506 | 0.4656 |
| rev3 | recall 90% | 0.2792 | 0.899 | 0.0415 | 0.6409 |
| bit_tuned | best F1 | 0.7291 | 0.2491 | 0.1449 | 0.0508 |
| bit_tuned | recall 50% | 0.5555 | 0.5296 | 0.0814 | 0.1924 |
| bit_tuned | recall 70% | 0.4464 | 0.7026 | 0.0597 | 0.3479 |
| bit_tuned | recall 80% | 0.3798 | 0.7955 | 0.0505 | 0.4655 |
| bit_tuned | recall 90% | 0.2866 | 0.8974 | 0.0413 | 0.642 |
| bit_best | best F1 | 0.7291 | 0.2491 | 0.1449 | 0.0508 |
| bit_best | recall 50% | 0.5555 | 0.5296 | 0.0814 | 0.1924 |
| bit_best | recall 70% | 0.4464 | 0.7026 | 0.0597 | 0.3479 |
| bit_best | recall 80% | 0.3798 | 0.7955 | 0.0505 | 0.4655 |
| bit_best | recall 90% | 0.2866 | 0.8974 | 0.0413 | 0.642 |
| blend | best F1 | 0.7323 | 0.2454 | 0.1464 | 0.0496 |
| blend | recall 50% | 0.5545 | 0.53 | 0.0816 | 0.1921 |
| blend | recall 70% | 0.4441 | 0.7033 | 0.0598 | 0.348 |
| blend | recall 80% | 0.3776 | 0.7958 | 0.0507 | 0.4646 |
| blend | recall 90% | 0.2828 | 0.8984 | 0.0414 | 0.6419 |

**Paired week-block bootstrap vs `rev3` (variant minus rev3, 95% interval; an interval that excludes 0 is a real difference)**

| Variant | dAUC-PR | dAUC-ROC |
|---|---|---|
| bit_tuned | +0.0001 [-0.0002, 0.0004] | -0.0009 [-0.0012, -0.0006] |
| bit_best | +0.0001 [-0.0002, 0.0004] | -0.0009 [-0.0012, -0.0006] |
| blend | +0.0003 [0.0002, 0.0005] | -0.0002 [-0.0003, -0.0] |

## 48-hour product (lead 1) -- test years [2025, 2026]

1,469,700 hex-days, 42,796 fires, base rate 0.0291

| Variant | AUC-ROC | AUC-PR | Lift | Recall/Prec @0.5 | Flagged @0.5 | East AUC-ROC | West AUC-ROC | Recall @20% budget | Brier raw -> cal |
|---|---|---|---|---|---|---|---|---|---|
| rev3 | 0.7616 | 0.1112 | 3.819x | 0.6011 / 0.0758 | 0.231 | 0.6821 | 0.8727 | 0.5638 | 0.15894 -> 0.02707 |
| bit_tuned | 0.7599 | 0.1112 | 3.819x | 0.6058 / 0.0744 | 0.2371 | 0.6815 | 0.8716 | 0.5598 | 0.16251 -> 0.02707 |
| bit_best | 0.7599 | 0.1112 | 3.819x | 0.6058 / 0.0744 | 0.2371 | 0.6815 | 0.8716 | 0.5598 | 0.16251 -> 0.02707 |
| blend | 0.761 | 0.1115 | 3.829x | 0.6036 / 0.0752 | 0.2337 | 0.682 | 0.8725 | 0.5634 | 0.1606 -> 0.02707 |

Reference (Rev3 as published): AUC-ROC 0.7616, AUC-PR 0.1113. A close match from `rev3` confirms the replica.

**Operating points chosen on validation, measured on test**

| Variant | Rule | Threshold | Recall | Precision | Share flagged |
|---|---|---|---|---|---|
| rev3 | best F1 | 0.6956 | 0.2864 | 0.1384 | 0.0602 |
| rev3 | recall 50% | 0.5382 | 0.55 | 0.0847 | 0.189 |
| rev3 | recall 70% | 0.4221 | 0.7081 | 0.0614 | 0.336 |
| rev3 | recall 80% | 0.3562 | 0.7948 | 0.0517 | 0.4473 |
| rev3 | recall 90% | 0.2674 | 0.893 | 0.0421 | 0.617 |
| bit_tuned | best F1 | 0.7049 | 0.2694 | 0.1427 | 0.055 |
| bit_tuned | recall 50% | 0.5397 | 0.5493 | 0.0834 | 0.1919 |
| bit_tuned | recall 70% | 0.4287 | 0.7052 | 0.0612 | 0.3357 |
| bit_tuned | recall 80% | 0.3632 | 0.793 | 0.0517 | 0.4468 |
| bit_tuned | recall 90% | 0.2752 | 0.8912 | 0.0419 | 0.6189 |
| bit_best | best F1 | 0.7049 | 0.2694 | 0.1427 | 0.055 |
| bit_best | recall 50% | 0.5397 | 0.5493 | 0.0834 | 0.1919 |
| bit_best | recall 70% | 0.4287 | 0.7052 | 0.0612 | 0.3357 |
| bit_best | recall 80% | 0.3632 | 0.793 | 0.0517 | 0.4468 |
| bit_best | recall 90% | 0.2752 | 0.8912 | 0.0419 | 0.6189 |
| blend | best F1 | 0.6945 | 0.2879 | 0.1381 | 0.0607 |
| blend | recall 50% | 0.5389 | 0.5503 | 0.0842 | 0.1902 |
| blend | recall 70% | 0.4258 | 0.7062 | 0.0614 | 0.3351 |
| blend | recall 80% | 0.3604 | 0.7929 | 0.0518 | 0.4457 |
| blend | recall 90% | 0.2723 | 0.8912 | 0.0421 | 0.6161 |

**Paired week-block bootstrap vs `rev3` (variant minus rev3, 95% interval; an interval that excludes 0 is a real difference)**

| Variant | dAUC-PR | dAUC-ROC |
|---|---|---|
| bit_tuned | +0.0001 [-0.0003, 0.0006] | -0.0017 [-0.0021, -0.0013] |
| bit_best | +0.0001 [-0.0003, 0.0006] | -0.0017 [-0.0021, -0.0013] |
| blend | +0.0003 [0.0002, 0.0006] | -0.0006 [-0.0008, -0.0004] |

## Same hex-days as the TDIS served model (24-hour product, Texas hexes, 2025-26)

TDIS served on **its own** universe (5,382 hexes incl. non-Texas, 2024-26, base 0.01916): AUC-ROC 0.7968, AUC-PR 0.0878, lift 4.583x (the published 0.797 / 0.0878).

| Scored by | Rows | AUC-ROC | AUC-PR | Lift |
|---|---|---|---|---|
| **TDIS served** | 1,469,700 | 0.7414 | 0.1065 | 3.657x |
| rev3 | 1,469,700 | 0.7588 | 0.1101 | 3.781x |
| bit_tuned | 1,469,700 | 0.7576 | 0.11 | 3.778x |
| bit_best | 1,469,700 | 0.7576 | 0.11 | 3.778x |
| blend | 1,469,700 | 0.7585 | 0.1103 | 3.788x |

Labels agree between the two panels on 100.0% of joined rows.

## Published reference numbers (not recomputed; different universes)

| Model | Universe | AUC-ROC | AUC-PR | Lift |
|---|---|---|---|---|
| TDIS served (23 feat) | res-5, 2024-2026, base 1.92% | 0.7968 | 0.0878 | 4.58 |
| BIT V3 final (27 feat) | res-5, 19 sampled dates, base 1.61% | 0.6438 | 0.0508 | 3.15 |
| Rev3 pooled lead 0 (published) | res-5 Texas, 2025+2020+2026, base 2.96% | 0.7527 | 0.1048 |  |
| Rev3 pooled lead 1 (published) | res-5 Texas, 2025+2026, base 2.91% | 0.7616 | 0.1113 |  |

Figures: `results/figures/` (`<variant>_lead<L>_dashboard.png`, `compare_*.png`).