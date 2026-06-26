# Zone Alternation Analysis — Plan

Working draft to review before writing code. Goal: turn the raw per-sample
zone occupancy data into a **visit sequence** for each mouse, with distance and
time recorded for every visit.

---

## 1. Input data

- **Source:** `Raw Data/Zone Alternation/Raw data-...-Trial N.xlsx` (22 files, one per mouse).
- **Structure:** 41 header lines of metadata, then a units row, then 12,000 data rows.
- **Sampling:** 25 Hz → one row every **0.04 s**; 8 min total.
- **Relevant columns:**

  | Col | Name | Use |
  |----|------|-----|
  | 1 | Trial time (s) | timestamps |
  | 3 | X center (mm) | distance calc |
  | 4 | Y center (mm) | distance calc |
  | 12 | In zone (A) | zone occupancy (0/1) |
  | 13 | In zone (B) | zone occupancy (0/1) |
  | 14 | In zone (Center) | zone occupancy (0/1) → label **X** |
  | 15 | In zone (C) | zone occupancy (0/1) |

- **Metadata pulled per file:** Animal ID, Genotype (Control / PS19), Sex, Trial number.

### Verified facts about the data
- Exactly **one zone = 1 per sample** in 11,996 / 12,001 rows. No sample is ever in two zones at once.
- **5 rows have all zones = 0** (brief unassigned gaps). → see Open Question 1.
- There is **no "Distance moved" column** in these files, so distance is computed
  from the X/Y coordinates (Open Question 3).

---

## 2. Core idea: raw occupancy → visit sequence

The raw file marks presence **per sample** (a long run of 1's while the mouse
sits in a zone). We collapse each **maximal run of consecutive samples in the
same zone** into a single **visit** (one entry in the sequence).

```
Raw (per sample):   X X X X | B B B B B B | X X | A A A A | C C C ...
Sequence (visits):  X         B             X     A         C ...
```

Zone labels: **A, B, C** for the three arms, **X** for Center.

So a trial becomes an ordered list like: `X, B, X, A, X, C, A, ...`

### For every visit, record:
1. **Order** — position in the sequence (1, 2, 3, …)
2. **Zone** — A / B / C / X
3. **Start time** and **End time** (Trial time, s)
4. **Duration** (s) — time spent in the zone during that visit
   = (number of samples in the run) × 0.04 s
5. **Distance traveled** (mm) — path length during that visit
   = sum of step distances between consecutive samples within the run,
   where each step = `sqrt((Xₜ − Xₜ₋₁)² + (Yₜ − Yₜ₋₁)²)`

---

## 3. Proposed output

### Per-trial visit table (the "sequence")
One row per visit:

| order | zone | start_s | end_s | duration_s | distance_mm |
|------:|:----:|--------:|------:|-----------:|------------:|
| 1 | X | 39.44 | 41.10 | 1.66 | 12.3 |
| 2 | B | 41.14 | 47.02 | 5.88 | 140.7 |
| 3 | X | 47.06 | 48.30 | 1.24 | 30.1 |
| … | … | … | … | … | … |

Plus a compact string of the sequence, e.g. `X-B-X-A-X-C-...`, for quick reading.

### How it gets saved (proposed)
- One combined output workbook/CSV with a sheet/section per trial, **or**
- One tidy long-format CSV: `trial, animal_id, genotype, order, zone, start_s, end_s, duration_s, distance_mm`
  (easier for later stats/plotting). ← *recommended*

---

## 4. Code structure (in `ymaze_analysis.py`)

A new **Zone Alternation** section with small, testable functions:

1. `load_zone_file(path)` → metadata dict + arrays of (time, x, y, zone_label per sample)
2. `build_visit_sequence(samples)` → list of visits with order/zone/start/end/duration/distance
3. `summarize_trial(visits)` → per-trial roll-ups (counts, total time per zone, etc.) — *later*
4. Loop over all 22 files → combined tidy table.

We build #1 and #2 first, verify against one trial by hand, then scale up.

---

## 5. Decisions (locked in)

1. **All-zero gap samples (5 rows total).** Keep them as their own zone state,
   labeled **`0`**, for now (its own entry in the sequence). We'll revisit how to
   handle them later.

2. **Minimum visit duration / noise filter.** None for now — **keep all visits**,
   including 1–2 sample border crossings. Can add a dwell threshold later.

3. **Distance source.** **Compute from X/Y** center coordinates in this file
   (self-contained); no merge with the Movement files.

4. **Center (X) in the sequence.** **Keep X** as its own entry.

5. **Output format.** **One tidy long CSV** —
   `trial, animal_id, genotype, sex, order, zone, start_s, end_s, duration_s, distance_mm, n_samples`.
