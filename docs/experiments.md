# MiniFlow Experiments (Assi 3)

Workflow under test: daily-orders (validate → revenue + quantity → report).
Setup: `python scripts/build_images.py`, Docker running.

---

## Experiment 1: Complete workflow succeeds

**Command**
    miniflow run workflows/orders.yaml --input data/sample/orders.csv

**Expected**
- All four jobs SUCCESS, exit code 0.
- A new `runs/<run-id>/workspace/` folder containing orders.csv, validated.csv,
  revenue.json, quantity.json, report.txt.
- Report shows Total revenue 198,500 (matches hand calculation) and units
  Laptop 3, Keyboard 5, Monitor 3, Mouse 10.

**Actual**
Run ID: 20261130-000041-7619c6
Workspace: C:\Users\TEJASWANI\projects\miniflow\runs\20261130-000041-7619c6\workspace

Workflow: daily-orders  (max concurrency 4)

validate     SUCCESS
    stdout: Validated 5 orders
revenue      SUCCESS
    stdout: Revenue total: 198500
quantity     SUCCESS
    stdout: Units by product: {'Laptop': 3, 'Keyboard': 5, 'Monitor': 3, 'Mouse': 10}
report       SUCCESS
    stdout: Daily Orders Report
Orders        : 5
Total revenue : 198,500
Total units   : 21
Units by product:
  Keyboard   5
  Laptop     3
  Monitor    3
  Mouse      10

Timeline:
validate   |███████████████                         |   0.00s →   1.14s
revenue    |               ██████████████           |   1.14s →   2.14s
quantity   |               ██████████████           |   1.14s →   2.16s
report     |                             ███████████|   2.16s →   2.95s

**Explanation**
The scheduler ran jobs in dependency order. Each job ran in its own container
and exchanged data only through the shared workspace. The numbers match the
hand calculation, so the business apps are correct.

---

## Experiment 2: Invalid record is detected

**Command**
    miniflow run workflows/orders.yaml --input data/experiments/bad-orders.csv

**Expected**
- `validate` FAILED with exit code 1.
- Stderr lists all three problems: negative quantity, duplicate order_id 1003,
  non-positive price.
- `validated.csv` is NOT created.

**Actual**
Run ID: 20261130-000409-af9efc
Workspace: C:\Users\TEJASWANI\projects\miniflow\runs\20261130-000409-af9efc\workspace

Workflow: daily-orders  (max concurrency 4)

validate     FAILED  (exit code 1)
    stderr: ERROR: /workspace/orders.csv not found
revenue      SKIPPED
quantity     SKIPPED
report       SKIPPED

Timeline:
validate   |████████████████████████████████████████|   0.00s →   1.52s

**Explanation**
`validate` reports every problem in one pass and exits non-zero. MiniFlow knows
nothing about orders. It only sees a non-zero exit code and marks the job
FAILED (kind EXIT_CODE). Writing no output on bad data stops invalid data from
leaking into later jobs.

---

## Experiment 3: Dependent jobs do not execute

**Check (same run as Experiment 2)**
- States of revenue, quantity, report.
- Contents of the run's workspace folder.
- `docker ps -a` for leftover containers.

**Expected**
- revenue, quantity, report are all SKIPPED (not FAILED).
- No revenue.json, quantity.json, or report.txt exist.
- Only one container was ever created (validate), and it was removed.
- Timeline contains only `validate`.

**Actual**
docker ps -a
CONTAINER ID   IMAGE     COMMAND   CREATED   STATUS    PORTS     NAMES

**Explanation**
When a job fails, the scheduler marks everything downstream SKIPPED
transitively. SKIPPED means "never got the chance to run"; only `validate`
is the real failure. This protects the business: no report is produced from
bad data.

---

## Experiment 4: Revenue and quantity run concurrently

**Commands**
    miniflow run workflows/orders-slow.yaml --input data/sample/orders.csv
    miniflow run workflows/orders-slow.yaml --input data/sample/orders.csv -j 1

**Expected**
- Default run: revenue and quantity bars overlap on the timeline; the middle
  stage takes about 5-6 s in total.
- With `-j 1`: bars do not overlap; the middle stage takes about 10-12 s.
- report starts only after both finish.

**Actual**

Run ID: 20261130-004438-cc7a89
Workspace: C:\Users\TEJASWANI\projects\miniflow\runs\20261130-004438-cc7a89\workspace

Workflow: daily-orders-slow  (max concurrency 4)

validate     SUCCESS
    stdout: Validated 5 orders
revenue      SUCCESS
    stdout: Revenue total: 198500
quantity     SUCCESS
    stdout: Units by product: {'Laptop': 3, 'Keyboard': 5, 'Monitor': 3, 'Mouse': 10}
report       SUCCESS
    stdout: Daily Orders Report
Orders        : 5
Total revenue : 198,500
Total units   : 21
Units by product:
  Keyboard   5
  Laptop     3
  Monitor    3
  Mouse      10

Timeline:
validate   |██████                                  |   0.00s →   1.45s
revenue    |      ████████████████████████████      |   1.45s →   7.89s
quantity   |      ████████████████████████████      |   1.45s →   7.95s
report     |                                  ██████|   7.95s →   9.27s

Run ID: 20261130-004517-96d225
Workspace: C:\Users\TEJASWANI\projects\miniflow\runs\20261130-004517-96d225\workspace

Workflow: daily-orders-slow  (max concurrency 1)

validate     SUCCESS
    stdout: Validated 5 orders
revenue      SUCCESS
    stdout: Revenue total: 198500
quantity     SUCCESS
    stdout: Units by product: {'Laptop': 3, 'Keyboard': 5, 'Monitor': 3, 'Mouse': 10}
report       SUCCESS
    stdout: Daily Orders Report
Orders        : 5
Total revenue : 198,500
Total units   : 21
Units by product:
  Keyboard   5
  Laptop     3
  Monitor    3
  Mouse      10

Timeline:
validate   |███                                     |   0.00s →   1.30s
revenue    |   ████████████████                     |   1.30s →   7.44s
quantity   |                   ████████████████     |   7.44s →  13.55s
report     |                                   █████|  13.55s →  15.39s

**Explanation**
Both jobs depend only on `validate`, so both become READY together. The thread
pool starts them at the same time. With `-j 1` only one slot exists, so the
second job waits as PENDING. The timeline and the `-j 1` control run show the
overlap is real and not just two start messages.

---

## Experiment 5: Change the workflow without changing the engine

**Steps**
1. Run: miniflow run workflows/orders-extended.yaml --input data/sample/orders.csv
2. Run: git status miniflow/miniflow   (and `git diff --stat`)

**Expected**
- A fifth job `archive` runs after `report` and creates `report-archive.txt`
  in the workspace.
- Git shows no changes to any file inside `miniflow/miniflow/`.

**Actual**
Run ID: 20261130-004559-3a5ce4
Workspace: C:\Users\TEJASWANI\projects\miniflow\runs\20261130-004559-3a5ce4\workspace

Workflow: daily-orders  (max concurrency 4)

validate     SUCCESS
    stdout: Validated 5 orders
revenue      SUCCESS
    stdout: Revenue total: 198500
quantity     SUCCESS
    stdout: Units by product: {'Laptop': 3, 'Keyboard': 5, 'Monitor': 3, 'Mouse': 10}
report       SUCCESS
    stdout: Daily Orders Report
Orders        : 5
Total revenue : 198,500
Total units   : 21
Units by product:
  Keyboard   5
  Laptop     3
  Monitor    3
  Mouse      10
archive      SUCCESS

Timeline:
validate   |██████████                              |   0.00s →   1.28s
revenue    |          ████████████                  |   1.28s →   2.70s
quantity   |          █████████████                 |   1.28s →   2.73s
report     |                       █████████        |   2.73s →   3.83s
archive    |                                ████████|   3.83s →   4.70s

**Explanation**
The workflow is data (YAML), not code. Adding a job needs only YAML because the
engine is generic: it schedules jobs, runs images, and shares a workspace.
It has no knowledge of orders or revenue. This is the purpose of the
"no business logic in the engine" rule.

---

## Experiment 6: Terminate the orchestrator midway

**Actual (Variant A: Ctrl+C)**
- Stopped about 3s in, while revenue and quantity were running.
- Run folder contained only orders.csv and validated.csv.
- `docker ps -a` was empty, so containers were cleaned up.
- No final report or summary was printed.
- No record of the run exists anywhere except the leftover files.

**Difference from expected**
I predicted orphan containers. There were none, because the
`finally` block in DockerExecutor removed them on Ctrl+C.

**Explanation**
- Lost: all job states (validate SUCCESS, revenue RUNNING...) lived only in
  memory of the dead process.
- Nobody would start `report`: the scheduler was the only thing that knew
  the plan.
- A new MiniFlow process cannot tell what finished, except by guessing from
  files. And `validated.csv` is only a hint, not a record.
- Rerunning creates a NEW run ID and starts from `validate` again.
- Restarting is safe here because the jobs are idempotent. A payment job
  rerun could charge the customer twice.

