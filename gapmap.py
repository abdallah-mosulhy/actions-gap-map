#!/usr/bin/env python3
"""Explain the distance between GitHub Actions run timestamps and recorded job time."""

from __future__ import annotations

import argparse
import html
import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def stamp(obj, *keys):
    for key in keys:
        s = obj.get(key)
        if not s or str(s).startswith("0001-01-01"):
            continue
        if not isinstance(s, str):
            raise TypeError(f"Expected timestamp in {key}")
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if t.tzinfo is None:
            raise ValueError(f"Missing timezone in {key}")
        diff = t.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
        return diff // datetime.resolution // 1000
    return None


def sweep(intervals):
    """Count concurrent jobs on half-open spans. Adjacent endpoints share no time."""
    events = Counter()
    for a, b in intervals:
        events[a] += 1
        events[b] -= 1
    active = 0
    last = None
    spans = []
    for x, change in sorted(events.items()):
        if last is not None and x > last:
            if spans and spans[-1][2] == active:
                spans[-1][1] = x
            else:
                spans.append([last, x, active])
        active += change
        last = x
    return spans


def measure(run):
    if not isinstance(run, dict) or not isinstance(run.get("jobs"), list):
        raise TypeError("Expected a JSON object with a jobs array")
    if run.get("status", "completed") != "completed":
        raise ValueError("Export the run after completion")
    if run.get("total_count", len(run["jobs"])) != len(run["jobs"]):
        raise ValueError("Incomplete jobs page. Export all jobs for one attempt.")
    attempt = run.get("attempt", run.get("run_attempt", 1))
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Expected a positive attempt number")
    intervals = []
    skipped = 0
    run_ids, attempts, job_ids = set(), set(), set()
    run_id = run.get("databaseId", run.get("id"))
    if run_id is not None:
        run_ids.add(run_id)
    for job in run["jobs"]:
        if not isinstance(job, dict):
            raise TypeError("Invalid job entry")
        if job.get("run_id") is not None:
            run_ids.add(job["run_id"])
        if job.get("run_attempt") is not None:
            attempts.add(job["run_attempt"])
        job_id = job.get("databaseId", job.get("id"))
        if job_id is not None:
            if job_id in job_ids:
                raise ValueError("Duplicate job ID. Supply each job exactly once.")
            job_ids.add(job_id)
        if job.get("conclusion") == "skipped":
            skipped += 1
            continue
        a = stamp(job, "startedAt", "started_at")
        b = stamp(job, "completedAt", "completed_at")
        if (
            job.get("status", "completed") != "completed"
            or a is None
            or b is None
            or a > b
        ):
            raise ValueError(
                "Missing, unfinished or reversed job timing. Use a completed attempt."
            )
        intervals.append((a, b))
    if len(run_ids) > 1 or len(attempts) > 1:
        raise ValueError("Mixed runs or attempts. Export one complete attempt.")
    if attempts:
        actual = next(iter(attempts))
        if ("attempt" in run or "run_attempt" in run) and actual != attempt:
            raise ValueError("Attempt number disagrees with jobs")
        if type(actual) is not int or actual < 1:
            raise ValueError("Invalid job attempt")
        attempt = actual
    if not intervals:
        raise ValueError("No timed jobs found")
    first = min(a for a, _ in intervals)
    end = max(b for _, b in intervals)
    updated = stamp(run, "updatedAt", "updated_at")
    started = stamp(run, "startedAt", "run_started_at")
    created = stamp(run, "createdAt", "created_at")
    anchor = created if attempt == 1 and created is not None else started
    source = "created" if attempt == 1 and created is not None else "started"
    warnings = []
    if attempt > 1:
        warnings.append(
            "Rerun: original creation time excluded. Check that the export contains only this attempt."
        )
    if anchor is None:
        source = "first job"
        anchor = first
        warnings.append("No usable run start. Leading time is unknown.")
    if anchor > first:
        raise ValueError(
            "Job begins before the chosen run start. Check attempts and timestamps."
        )
    if updated is not None and updated < end:
        warnings.append(
            "Run update predates last completion. Update offset unavailable."
        )
        updated = None
    spans = sweep(intervals)
    busy = sum(b - a for a, b, n in spans if n)
    work = sum(b - a for a, b in intervals)
    gaps = [
        {"offset_ms": a - anchor, "duration_ms": b - a} for a, b, n in spans if n == 0
    ]
    return {
        "anchor": source,
        "jobs": len(intervals),
        "skipped": skipped,
        "observed_ms": end - anchor,
        "leading_ms": first - anchor if source != "first job" else None,
        "covered_ms": busy,
        "between_ms": end - first - busy,
        "after_update_ms": None if updated is None else updated - end,
        "job_sum_ms": work,
        "overlap_ms": work - busy,
        "peak_jobs": max((n for _, _, n in spans), default=0),
        "gaps": gaps,
        "warnings": warnings,
        "spans": [[a - anchor, b - anchor, n] for a, b, n in spans],
    }


def duration(ms):
    if ms is None:
        return "unknown"
    minutes, seconds = divmod(abs(ms) / 1000, 60)
    text = f"{seconds:.3f}".rstrip("0").rstrip(".")
    return (
        ("-" if ms < 0 else "") + (f"{int(minutes)}m " if minutes else "") + text + "s"
    )


metrics = [
    ("Through last job", "observed_ms"),
    ("Before first job", "leading_ms"),
    ("Any job running", "covered_ms"),
    ("Between jobs", "between_ms"),
    ("Last job to update", "after_update_ms"),
    ("Job time summed", "job_sum_ms"),
    ("Parallel excess", "overlap_ms"),
]


def compare(current, prior):
    if not prior:
        return current
    if any(row["anchor"] != current["anchor"] for row in prior):
        raise ValueError("Baseline and current runs use different start anchors")
    medians = {}
    for _, key in metrics:
        vals = [row[key] for row in prior]
        if current[key] is not None and None not in vals:
            medians[key] = statistics.median(vals)
    return {**current, "baseline_count": len(prior), "median_ms": medians}


def describe(r, markdown=False):
    lines = [
        f"Actions gap map | {r['jobs']} timed jobs | peak {r['peak_jobs']} | {r['skipped']} skipped",
        f"Start anchor: {r['anchor']}",
    ]
    if "median_ms" in r:
        lines.append(
            f"Compared with the median of {r['baseline_count']} earlier exports."
        )
    lines.append("")
    if markdown:
        lines += ["| Measure | Now | Median | Change |", "| --- | ---: | ---: | ---: |"]
    else:
        lines.append(f"{'Measure':<21}{'Now':>13}{'Median':>13}{'Change':>14}")
    for title, key in metrics:
        old = r.get("median_ms", {}).get(key)
        diff = r[key] - old if old is not None else None
        sign = "+" if diff is not None and diff > 0 else ""
        cells = [
            title,
            duration(r[key]),
            duration(old) if old is not None else "-",
            sign + duration(diff) if diff is not None else "-",
        ]
        lines.append(
            "| " + " | ".join(cells) + " |"
            if markdown
            else f"{cells[0]:<21}{cells[1]:>13}{cells[2]:>13}{cells[3]:>14}"
        )
    if r["gaps"]:
        gap = max(r["gaps"], key=lambda g: g["duration_ms"])
        lines += [
            "",
            f"Longest internal gap: {duration(gap['duration_ms'])} at +{duration(gap['offset_ms'])}.",
        ]
    lines += [
        "",
        "Last job to update is a metadata offset. No queue cause or billable time is inferred.",
    ]
    lines.extend(f"Note: {w}" for w in r["warnings"])
    return "\n".join(lines)


def chart(r):
    """Names, IDs and original timestamps are deliberately absent from this graphic."""
    scale = 884 / max(r["observed_ms"], 1)
    shapes = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 370" role="img" aria-labelledby="title desc">',
        '<title id="title">Actions gap map</title>',
        '<desc id="desc">' + html.escape(describe(r)) + "</desc>",
        '<rect width="960" height="370" rx="18" fill="#11192c"/>',
        '<g font-family="ui-monospace,Consolas,monospace" fill="#f2f5fc">',
        '<text x="38" y="43" font-size="16" font-weight="bold" fill="#85a7ff">ACTIONS GAP MAP</text>',
        f'<text x="922" y="43" text-anchor="end" font-size="15">{r["jobs"]} jobs  /  peak {r["peak_jobs"]} active</text>',
        f'<text x="38" y="91" font-size="30" font-weight="bold">{duration(r["observed_ms"])} through last job</text>',
    ]
    segments = [(0, r["leading_ms"] or 0, -1)] + r["spans"]
    for a, b, n in segments:
        if b <= a:
            continue
        height = 10 if n <= 0 else 18 + 55 * n / max(r["peak_jobs"], 1)
        fill = "#93acfe" if n < 0 else "#ffac75" if n == 0 else "#4cddbf"
        shapes.append(
            f'<rect x="{38 + a * scale:.3f}" y="{204 - height:.2f}" width="{(b - a) * scale:.3f}" height="{height:.2f}" fill="{fill}">'
            f"<title>+{duration(a)} to +{duration(b)} | {max(n, 0)} active</title></rect>"
        )
    for i, (title, key, color) in enumerate(
        [
            ("Before first", "leading_ms", "#93acfe"),
            ("Jobs active", "covered_ms", "#4cddbf"),
            ("Between jobs", "between_ms", "#ffac75"),
            ("To last update*", "after_update_ms", "#c7cadc"),
        ]
    ):
        x = 38 + 224 * i
        shapes.extend(
            [
                f'<text x="{x}" y="248" font-size="16" fill="{color}">{title}</text>',
                f'<text x="{x}" y="280" font-size="23" font-weight="bold">{duration(r[key])}</text>',
            ]
        )
    shapes += [
        '<path d="M38 307H922" stroke="#37405b"/>',
        f'<text x="38" y="340" font-size="14" fill="#b6c1dc">Start: {r["anchor"]}    /    Height: active jobs    /    *Metadata offset outside the chart</text>',
        "</g></svg>",
    ]
    return "\n".join(shapes)


def read(name):
    if name == "-":
        return measure(json.loads(sys.stdin.buffer.read()))
    return measure(json.loads(Path(name).read_bytes()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="gh run view or REST jobs JSON, or - for stdin")
    parser.add_argument(
        "--base", action="append", default=[], help="earlier JSON export (repeatable)"
    )
    parser.add_argument(
        "--svg", type=Path, help="save the current run as a new SVG file"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--markdown", action="store_true")
    group.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        current = read(args.run)
        result = compare(current, [read(name) for name in args.base])
        if args.svg is not None:
            with args.svg.open("x", encoding="utf-8", newline="\n") as out:
                print(chart(result), file=out)
        print(
            json.dumps(result, indent=2)
            if args.json
            else describe(result, args.markdown)
        )
        return 0
    except (TypeError, ValueError, OverflowError, RecursionError, OSError) as exc:
        print(f"actions-gap-map: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
