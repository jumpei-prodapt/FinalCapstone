# CI run records

Committed copies of the CI runs cited in [`../ci-failures.md`](../ci-failures.md), plus the
latest green run on main. GitHub deletes run logs after 90 days; these files keep the
result. One JSON file per run: run id, URL, head SHA, branch, event, times, conclusion,
and for each job its conclusion, start and end times, and a few result lines from its log
(test counts, `pip-audit`'s "No known vulnerabilities found", the eval gate's PASS/FAIL
lines, the failing assertion). Whole logs are not committed. `promote-staging` needs all
five gate jobs; where a gate failed it shows `skipped`, which is the release being blocked.

Fetched 2026-12-19. All 11 runs still had their logs. Two more main runs added on 2026-12-20
(50426444036, cited in the evidence index, and 50525223177 on the final candidate b8b71b4), both
with their logs. One more on 2026-12-21: 50687754102 on 094f0bb (after PRs #158 to #162), with its log.

| Run | Gate exercised | Result | Red jobs | Promotion | Date (UTC) | Commit |
|---|---|---|---|---|---|---|
| [49189920001](49189920001.json) | baseline, main before any break | failure | ai-quality (eval-gate step only, W92) | skipped | 2026-12-14 | `713a435` |
| [49192404020](49192404020.json) | functional, first try (note 1 in ci-failures) | failure | check, functional (ruff F841), ai-quality (W92) | skipped | 2026-12-14 | `0451809` |
| [49193038027](49193038027.json) | functional break | failure | functional, check (`assert 200 == 403`, 2 failed / 1268 passed), ai-quality (W92) | skipped | 2026-12-14 | `201ef16` |
| [49193923952](49193923952.json) | functional, after revert | failure | ai-quality (W92) only | skipped | 2026-12-14 | `765879d` |
| [49192407063](49192407063.json) | security, first try (note 1) | failure | security (`LEAK-ERRORS`), check, functional (mypy), ai-quality (W92) | skipped | 2026-12-14 | `88b8f80` |
| [49193044052](49193044052.json) | security break | failure | security (`log:app: personal.name`, 1 failed / 139 passed), check, functional, ai-quality (W92) | skipped | 2026-12-14 | `394725e` |
| [49193929951](49193929951.json) | security, after revert | failure | ai-quality (W92) only | skipped | 2026-12-14 | `146073f` |
| [49192410457](49192410457.json) | ai-quality break | failure | ai-quality (5 failed / 25 passed), check, functional | skipped | 2026-12-14 | `2d872bf` |
| [49193070259](49193070259.json) | ai-quality, after revert | failure | ai-quality (W92) only | skipped | 2026-12-14 | `aef5138` |
| [49448626213](49448626213.json) | promoted green run cited in ci-failures (merge of PR #42) | success | none; eval gate PASS | success | 2026-12-15 | `1cbea7e` |
| [50426444036](50426444036.json) | green main run cited in the evidence index (E1) | success | none; eval gate PASS, 2960 passed | success | 2026-12-19 | `ea35826` |
| [50426548326](50426548326.json) | green main run | success | none; eval gate PASS, 2960 passed | success | 2026-12-19 | `4a5167e` |
| [50525223177](50525223177.json) | green main run, the final candidate of 2026-12-19 (merge of PR #155) | success | none; eval gate PASS, 3007 passed | success | 2026-12-19 | `b8b71b4` |
| [50687754102](50687754102.json) | latest green main run (merge of PR #162, after #158 to #162) | success | none; eval gate PASS, 3304 passed | success | 2026-12-20 | `094f0bb` |

W92: before 2026-12-15 no recording of the model's replies existed, so the eval-gate step
failed on every branch (`eval-gate: FAIL: no recording ...`); see `../ci-failures.md` note 3.

## Regenerate

From a checkout of the repository, with `gh` signed in:

```bash
for id in 49189920001 49192404020 49192407063 49192410457 49193038027 49193044052 49193070259 49193923952 49193929951 49448626213 50426444036 50426548326 50525223177 50687754102; do
  gh run view "$id" --json databaseId,url,headSha,headBranch,event,createdAt,updatedAt,conclusion,jobs > "$id.meta.json"
  gh run view "$id" --log > "$id.log"
done
gh run list --branch main --limit 5   # latest green main run
```

Each JSON file keeps the metadata fields as returned and, per job, the log lines matching
test counts (`N passed ... in Ns`), `No known vulnerabilities found`, `eval-gate: PASS|FAIL`
and its headline metrics, `E   assert...` lines, lint/type errors and the exit code, at most
eight per job, timestamps removed. Lines naming runner paths or environment are dropped.
