# Actions Gap Map · GitHub Actions timeline analysis

**The workflow took 13 minutes. The jobs ran for 6. Where did the rest go?** Turn a GitHub Actions JSON export into a timeline of time before, during and between jobs. Compare with earlier runs and keep the final metadata update separate.

[**Try the browser example ↗**](https://abdallah-mosulhy.github.io/kitfold-html/examples.html#actions-gap-map) · [Downloads](https://github.com/abdallah-mosulhy/actions-gap-map/releases/latest) · No sign-in

[![13 min workflow → Map active job time → 6 min in jobs](walkthrough.gif)](https://abdallah-mosulhy.github.io/kitfold-html/examples.html#actions-gap-map)

<details>
<summary>View the original still image</summary>

![Six example jobs with two gaps, a peak of three active jobs and a separate update offset](example.svg)

</details>

Single Python file · No dependencies · No log downloads · [العربية](README_AR.md)

## Try the included runs

```sh
git clone https://github.com/abdallah-mosulhy/actions-gap-map.git
cd actions-gap-map
python gapmap.py example.json --base previous.json
```

The example took **105 seconds longer** through the last job. Only 23 seconds came from additional time with a job running. The leading interval grew by 15 seconds and internal gaps grew by **67 seconds**. The update offset grew by another 75 seconds, outside this window.

## Inspect a completed run

Download [gapmap.py](https://raw.githubusercontent.com/abdallah-mosulhy/actions-gap-map/main/gapmap.py) and use Python 3.10+. Export the timestamps with [GitHub CLI](https://cli.github.com/manual/gh_run_view) from your repository. Replace `RUN_ID` with the run number from its URL.

```sh
gh run view RUN_ID --json attempt,status,createdAt,startedAt,updatedAt,jobs > run.json
python gapmap.py run.json --svg local-timeline.svg
```

Already have an export? The analyzer runs offline. The export step uses your existing GitHub CLI login. Keep raw exports private. Successful reports omit repository names, job names, IDs, absolute timestamps, step details and logs. Durations and job counts remain visible.

```sh
# Compare a run with independent medians from matching successful runs
python gapmap.py run.json --base run1.json --base run2.json --base run3.json --markdown

# Skip the intermediate file
gh run view RUN_ID --json attempt,status,createdAt,startedAt,updatedAt,jobs | python gapmap.py - --json
```

Use `--svg NEW_PATH` for a standalone chart. Existing files are refused. `--json` includes all internal gaps and concurrency spans as millisecond offsets. Use `--markdown` for a table. Exit 0 means success and 2 indicates an invalid export or file error.

## How to read it

| Metric | Interpretation |
| --- | --- |
| Through last job | Elapsed time from the selected anchor through the last reported completion |
| Before first job | Time to the earliest recorded job start. This can include scheduling and preparation. |
| Any job running | Union of job intervals. Three jobs running together for 10 seconds contribute 10 seconds. |
| Between jobs | Internal intervals with no recorded job running. Inspect dependencies, approvals and concurrency settings. |
| Last job to update | Distance from the final job completion to `updatedAt`. A later metadata update can widen it. |
| Job time summed | Sum of individual durations. Three simultaneous 10-second jobs contribute 30 seconds here. |
| Parallel excess | Sum minus union. Overlap can be useful. |

When the leading time is known, **before first + any job running + between jobs = through last job**. The final update offset stays outside this equation. The analyzer cannot infer the cause of a delay or determine billed minutes from job timestamps. See [GitHub's job execution time guide](https://docs.github.com/en/actions/how-tos/monitor-workflows/view-job-execution-time).

### Inputs and limits

- Use all jobs from one completed attempt. Skipped jobs are counted separately. Missing or reversed timestamps, duplicate IDs, detectable mixed attempts and incomplete REST pages fail with an error. A canceled job with no end time cannot be measured.
- A [REST jobs response](https://docs.github.com/en/rest/actions/workflow-jobs) with `jobs` and `total_count` also works. Without run timestamps, the window starts at the first job and unavailable fields read `unknown`. If using REST, merge the corresponding run metadata into the object to include the outer intervals.
- The first attempt prefers `createdAt`. Reruns use `startedAt` when available because the creation timestamp can belong to an older attempt. Verify the export and select the matching attempt in `gh run view`. A flat jobs list may omit attempt identifiers.
- Pick comparable baselines with the same workflow and matrix. The report requires a consistent anchor and uses each metric's median independently. Medians need not add up. Missing jobs without counts or IDs cannot always be detected.
- Times have millisecond precision at most. The input determines actual resolution. Adjacent intervals share no time.

## Development

Run `python -m unittest -v`. Tests include a randomized comparison against a discrete clock, time zone offsets, missing data, reruns, filtering of identifiers and SVG validation. Both example files are synthetic. Use synthetic examples in issues.

[MIT License](LICENSE)

## Related tools

- [Pathsolo](https://github.com/abdallah-mosulhy/pathsolo) — Find files that would stop triggering CI on their own.
- [Shard Replay](https://github.com/abdallah-mosulhy/shard-replay) — Compare parallel test schedules on saved Playwright runs.
