"""Y-Maze analysis.

Reads Noldus EthoVision raw exports and computes behavioral metrics.

Sections:
    - Zone Alternation: convert per-sample zone occupancy into a visit sequence,
      recording the zone, time, duration, and distance traveled for each visit.
"""

import csv
import glob
import math
import os
import re

import openpyxl


# ---------------------------------------------------------------------------
# Zone Alternation analysis
# ---------------------------------------------------------------------------

# Raw files have 41 header lines (rows 1-41); sample data starts at row 42.
FIRST_DATA_ROW = 42

# Sampling interval in seconds (25 Hz). Used to compute time spent per visit.
SAMPLE_INTERVAL_S = 0.04

# Column index (1-based) -> sequence label for the four "In zone" columns.
# The Center zone is relabeled "X" in the sequence; gaps (no zone active) -> "0".
ZONE_COLUMNS = {12: "A", 13: "B", 14: "X", 15: "C"}
GAP_LABEL = "0"


def _num(value):
    """Return value as float, or None if it isn't numeric (e.g. '-' or blank)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_zone_file(path):
    """Load one Zone Alternation .xlsx file.

    Returns (meta, samples) where:
      - meta is a dict of the header metadata (Animal ID, Genotype, Sex, ...)
      - samples is a list of (trial_time_s, x, y, zone_label) per data row.
    """
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active

    # Metadata lives in the first 41 rows as key (col 1) / value (col 2) pairs.
    meta = {}
    for r in range(1, FIRST_DATA_ROW):
        key = ws.cell(r, 1).value
        if key:
            meta[str(key).strip()] = ws.cell(r, 2).value

    samples = []
    for r in range(FIRST_DATA_ROW, ws.max_row + 1):
        t = _num(ws.cell(r, 1).value)   # Trial time (s)
        x = _num(ws.cell(r, 3).value)   # X center (mm)
        y = _num(ws.cell(r, 4).value)   # Y center (mm)

        # Exactly one zone column is 1 per sample (verified); gaps stay "0".
        zone = GAP_LABEL
        for col, label in ZONE_COLUMNS.items():
            if (_num(ws.cell(r, col).value) or 0) == 1:
                zone = label
                break

        samples.append((t, x, y, zone))

    return meta, samples


def build_visit_sequence(samples):
    """Collapse per-sample occupancy into a sequence of visits.

    A visit is a maximal run of consecutive samples in the same zone. For each
    visit we record order, zone, start/end time, duration, distance traveled,
    and the number of samples.

    Distance is the path length within the visit: the sum of step distances
    sqrt(dx^2 + dy^2) between consecutive samples that belong to the visit.
    Duration is (number of samples) * SAMPLE_INTERVAL_S.
    """
    visits = []
    run = []          # samples (t, x, y) in the current visit
    current_zone = None

    def flush():
        if not run:
            return
        distance = 0.0
        for i in range(1, len(run)):
            x0, y0 = run[i - 1][1], run[i - 1][2]
            x1, y1 = run[i][1], run[i][2]
            if None not in (x0, y0, x1, y1):
                distance += math.hypot(x1 - x0, y1 - y0)
        visits.append({
            "order": len(visits) + 1,
            "zone": current_zone,
            "start_s": run[0][0],
            "end_s": run[-1][0],
            "duration_s": round(len(run) * SAMPLE_INTERVAL_S, 2),
            "distance_mm": round(distance, 2),
            "n_samples": len(run),
        })

    for t, x, y, zone in samples:
        if zone != current_zone:
            flush()
            current_zone = zone
            run = []
        run.append((t, x, y))
    flush()

    return visits


def analyze_zone_alternation(input_dir, output_csv):
    """Process all Zone Alternation trial files into one tidy long CSV."""
    files = sorted(
        glob.glob(os.path.join(input_dir, "*.xlsx")),
        key=lambda p: int(re.search(r"Trial\s+(\d+)", p).group(1)),
    )

    fieldnames = [
        "trial", "animal_id", "genotype", "sex",
        "order", "zone", "start_s", "end_s",
        "duration_s", "distance_mm", "n_samples",
    ]

    with open(output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for path in files:
            trial = int(re.search(r"Trial\s+(\d+)", path).group(1))
            meta, samples = load_zone_file(path)
            visits = build_visit_sequence(samples)
            for v in visits:
                writer.writerow({
                    "trial": trial,
                    "animal_id": meta.get("Animal ID"),
                    "genotype": meta.get("Genotype"),
                    "sex": meta.get("Sex"),
                    **v,
                })
            print(f"Trial {trial:>2}: {len(visits)} visits "
                  f"({meta.get('Genotype')}, animal {meta.get('Animal ID')})")

    print(f"\nWrote {output_csv}")
    return output_csv


# Zone labels that are not arms: Center ("X") and detection gaps ("0").
NON_ARM_ZONES = {"X", "0"}


def filter_arm_visits(input_csv, output_csv):
    """Keep only arm visits (A/B/C), dropping Center ("X") and gap ("0") rows.

    The original `order` value is preserved as-is, so the order column will have
    gaps (e.g. 2, 4, 12, ...) wherever an X/0 visit was removed.
    """
    with open(input_csv, newline="") as fh:
        rows = list(csv.DictReader(fh))
        fieldnames = rows[0].keys() if rows else []

    kept = [r for r in rows if r["zone"] not in NON_ARM_ZONES]

    with open(output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(kept)

    print(f"Filtered {len(rows)} visits -> {len(kept)} arm visits "
          f"({len(rows) - len(kept)} X/0 removed)")
    print(f"Wrote {output_csv}")
    return output_csv


# Maximum gap (s) between same-zone visits to treat them as one real visit.
MERGE_GAP_S = 3.0


def merge_glitch_revisits(input_csv, output_csv, gap_s=MERGE_GAP_S):
    """Merge same-zone visits separated by a sub-threshold time gap.

    Within each trial, consecutive visits to the SAME zone are merged when the
    gap between the previous visit's end and the next visit's start is < gap_s
    (a brief dip out and back, not a real re-entry). A real re-entry (gap >= gap_s)
    or a change of zone starts a new visit.

    For a merged visit: keep the first member's `order` and `zone`, set start_s
    to the first start and end_s to the last end, and sum duration_s, distance_mm,
    and n_samples across the members.
    """
    with open(input_csv, newline="") as fh:
        rows = list(csv.DictReader(fh))
        fieldnames = list(rows[0].keys()) if rows else []

    # Group rows by trial, preserving file order within each trial.
    trials = {}
    for r in rows:
        trials.setdefault(r["trial"], []).append(r)

    merged_rows = []
    for visits in trials.values():
        i = 0
        while i < len(visits):
            group = [visits[i]]
            j = i + 1
            while (j < len(visits)
                   and visits[j]["zone"] == group[-1]["zone"]
                   and float(visits[j]["start_s"]) - float(group[-1]["end_s"]) < gap_s):
                group.append(visits[j])
                j += 1

            first = group[0]
            merged = dict(first)  # carries trial/animal_id/genotype/sex/order/zone
            merged["start_s"] = first["start_s"]
            merged["end_s"] = group[-1]["end_s"]
            merged["duration_s"] = round(sum(float(g["duration_s"]) for g in group), 2)
            merged["distance_mm"] = round(sum(float(g["distance_mm"]) for g in group), 2)
            merged["n_samples"] = sum(int(g["n_samples"]) for g in group)
            merged_rows.append(merged)
            i = j

    with open(output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(merged_rows)

    print(f"Merged {len(rows)} arm visits -> {len(merged_rows)} "
          f"(gap threshold {gap_s}s)")
    print(f"Wrote {output_csv}")
    return output_csv


def reorder_visits(input_csv, output_csv):
    """Renumber `order` per trial and add a "zone alternation" column.

    - `order` is renumbered continuously (1, 2, 3, ...) within each trial.
    - "zone alternation" scores each entry against an overlapping window of three
      consecutive arm entries (this entry + the next two): 1 if all three zones
      differ (a spontaneous alternation), else 0. The last two entries of each
      trial cannot form a triad and are marked "NN".
    """
    with open(input_csv, newline="") as fh:
        rows = list(csv.DictReader(fh))
        fieldnames = list(rows[0].keys()) if rows else []

    if "zone alternation" not in fieldnames:
        fieldnames.append("zone alternation")

    # Group rows by trial, preserving order.
    trials = {}
    for r in rows:
        trials.setdefault(r["trial"], []).append(r)

    for visits in trials.values():
        for i, r in enumerate(visits):
            r["order"] = i + 1
            if i + 2 < len(visits):
                triad = {visits[i]["zone"], visits[i + 1]["zone"], visits[i + 2]["zone"]}
                r["zone alternation"] = 1 if len(triad) == 3 else 0
            else:
                r["zone alternation"] = "NN"

    with open(output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Reordered {len(rows)} visits and scored zone alternation")
    print(f"Wrote {output_csv}")
    return output_csv


def summarize_alternation(input_csv, output_csv):
    """Summarize per trial: alternations, total triads, and percent alternation.

    A triad is any scored entry (1 or 0); "NN" rows (last two per trial) are
    excluded. percent_alternation = alternations / total_triads * 100.
    """
    with open(input_csv, newline="") as fh:
        rows = list(csv.DictReader(fh))

    # Preserve trial order as encountered in the file.
    trials = {}
    for r in rows:
        trials.setdefault(r["trial"], []).append(r)

    fieldnames = ["trial", "animal_id", "genotype", "sex",
                  "alternations", "total_triads", "percent_alternation"]

    summary = []
    for visits in trials.values():
        scored = [v for v in visits if v["zone alternation"] != "NN"]
        alternations = sum(1 for v in scored if v["zone alternation"] == "1")
        total = len(scored)
        pct = round(alternations / total * 100, 1) if total else ""
        first = visits[0]
        summary.append({
            "trial": int(first["trial"]),
            "animal_id": first["animal_id"],
            "genotype": first["genotype"],
            "sex": first["sex"],
            "alternations": alternations,
            "total_triads": total,
            "percent_alternation": pct,
        })

    summary.sort(key=lambda s: s["trial"])

    with open(output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary)

    print(f"Summarized {len(summary)} trials")
    print(f"Wrote {output_csv}")
    return output_csv


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    sequences_csv = os.path.join(base, "zone_alternation_sequences_step1.csv")
    arms_only_csv = os.path.join(base, "zone_alternation_arms_only_step2.csv")
    merged_csv = os.path.join(base, "zone_alternation_merged_step3.csv")
    reordered_csv = os.path.join(base, "zone_alternation_reordered_step4.csv")
    summary_csv = os.path.join(base, "zone_alternation_summary_step5.csv")

    analyze_zone_alternation(
        input_dir=os.path.join(base, "Raw Data", "Zone Alternation"),
        output_csv=sequences_csv,
    )
    filter_arm_visits(
        input_csv=sequences_csv,
        output_csv=arms_only_csv,
    )
    merge_glitch_revisits(
        input_csv=arms_only_csv,
        output_csv=merged_csv,
    )
    reorder_visits(
        input_csv=merged_csv,
        output_csv=reordered_csv,
    )
    summarize_alternation(
        input_csv=reordered_csv,
        output_csv=summary_csv,
    )
