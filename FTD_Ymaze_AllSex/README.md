# FTD Y-Maze (All Sex)

Behavioral analysis of a Y-maze experiment from Noldus EthoVision raw exports.
22 trials (one mouse each), 8 min per trial sampled at 25 Hz (0.04 s/sample).

**Genotypes** (`trial info.txt`):

| Genotype | Trials |
|----------|--------|
| Control  | 1–5, 11–16 |
| PS19     | 6–10, 17–22 |

## Layout

```
FTD_Ymaze_AllSex/
├── ymaze_analysis.py              # analysis pipeline (entry point)
├── requirements.txt               # Python dependencies
├── Raw Data/
│   ├── Zone Alternation/          # per-sample zone occupancy (input to the pipeline)
│   └── Distance, Time & Movement/ # movement exports
├── zone_alternation_*_step*.csv   # generated outputs (see below)
├── Statistics-*.xlsx              # downstream stats workbooks
├── Zone Alternation Analysis Plan.md  # design notes / decisions
└── Y-Maze Trial Info.PNG          # maze + zone reference image
```

## Setup

Requires Python 3.13. The virtual environment is per-project and gitignored.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running

```bash
source .venv/bin/activate
python ymaze_analysis.py
```

This runs the zone-alternation pipeline over `Raw Data/Zone Alternation/`,
writing five CSVs in sequence (each step feeds the next):

1. `..._sequences_step1.csv` — collapse per-sample occupancy into a visit
   sequence; record zone, start/end time, duration, distance, and sample count
   per visit. Arms are labeled **A/B/C**, Center **X**, detection gaps **0**.
2. `..._arms_only_step2.csv` — drop Center (X) and gap (0) visits, keeping arm
   entries only.
3. `..._merged_step3.csv` — merge same-arm revisits separated by a sub-3 s gap
   (brief tracking dropouts, not real re-entries).
4. `..._reordered_step4.csv` — renumber visits per trial and score **spontaneous
   alternation** over each overlapping triad of arm entries (1 if all three arms
   differ, else 0; last two entries per trial → `NN`).
5. `..._summary_step5.csv` — per-trial roll-up: alternations, total triads, and
   percent alternation.

See `Zone Alternation Analysis Plan.md` for the data layout (41 header rows,
relevant columns) and the locked-in analysis decisions.
