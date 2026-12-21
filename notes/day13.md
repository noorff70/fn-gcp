# Day 13 – Cloud Logging and Cloud Monitoring (Week 6, exam §4.6, §1.1)

**Goal:**
- **Logging:** make the fruit app write **structured logs**, filter them, and **route** copies to BigQuery and to your own log bucket with **sinks**.
- **Monitoring:** a **log-based metric**, two **alert policies** that email you, and an **uptime check**.
- (Optional) The **Ops Agent** on a VM, for memory and disk metrics.
- **Delete everything** at the end.

**What it costs (rough):** the first 50 GiB of logs a month, uptime checks at this volume and Cloud Run at this traffic are free. BigQuery stores a few KB. Alert policies can be billed at a few cents a month, so a few hours is close to nothing. Expect **under US$0.10**.

> Public repo: no password, token or signed URL here, and **not your email address** (Step 5 uses it in the console only).
> PowerShell from `D:\dev\gcp`, venv active (`.\.venv\Scripts\Activate.ps1`). Variables only exist in their own window.
> Log filters here have **no inner quotes** (`resource.type=cloud_run_revision`), because PowerShell 5.1 strips them.

## Starting point (checked 2026-12-19)

| Item | State |
|---|---|
| `fn-fruits` | Clean. Only the built-in sinks and log buckets `_Required` and `_Default`. No log-based metrics, alerts or uptime checks. |
| APIs | `logging`, `monitoring`, `run`, `bigquery` are enabled. |
| Git | **Day 11 isn't committed or tagged yet** (Step 0). |
| Day 12 (Terraform) | **Postponed until after the exam.** Its ledger rows say "not created". Read the state facts, the tools table and the exam summary in [day12.md](day12.md). |
| App | No endpoint returns 404 for a missing fruit. You add one in Step 1. |
| New files (from me) | `monitoring/alert-fruit-not-found.json` and `monitoring/alert-run-5xx.json` (Step 6) |

## How the pieces connect

```
 fruit app prints JSON ──► Cloud Logging ──► Log Router (every sink checks every entry)
                                                │
      ┌─────────────────┬───────────────────────┼──────────────────────────┐
      ▼                 ▼                       ▼                          ▼
  _Required          _Default              fruit-to-bq               fruit-to-bucket
  admin audit logs   everything else       only fruit_not_found      all Cloud Run logs
  400 days, fixed    30 days               ▼                         ▼
                                           BigQuery logs_ds          log bucket fruit-logs
                                                                     (7 days, Log Analytics)

 log-based metric fruit_not_found ──► alert "many fruits not found" ─┐
 run.googleapis.com/request_count ──► alert "Cloud Run 5xx" ─────────┼─► email channel ──► you
 uptime check fruit-up ──► GET https://.../health every 5 minutes    ┘   (uptime alert optional)
```

---

## Step 0 – Commit Day 11

Tick the 13 Day 11 rows, fill in its log, and decide about the two deleted `fruit/readme.*` files (`git restore fruit/readme.bk.txt fruit/readme.txt.bak` brings them back). Then:
```powershell
git add notes/day11.md notes/resources.md
git commit -m "GCP- Day 11"
git tag -a v-11 -m "Day 11"
git push fn-fruit master v-11
```

## Step 1 – Structured logging in the app

Cloud Run sends everything the app prints to Cloud Logging. If a line is **JSON**, its fields become searchable `jsonPayload` fields, and the special field **`severity`** sets the log level.

**1a.** In `fruit/api/fruit_api.py`, add `import json` at the top, and add `HTTPException` to the FastAPI import:
```python
import json
from fastapi import APIRouter, Depends, HTTPException
```
(`import os` is already there. Now it gets used.)

**1b.** Add this at the **end** of the same file:
```python
def log_event(severity, event, message, **fields):
    # One JSON object per line: Cloud Logging turns it into jsonPayload
    print(json.dumps({"severity": severity, "event": event, "message": message, **fields}), flush=True)


@router.get("/fruits/{name}")
def get_fruit(name: str, service=Depends(get_service)):
    for fruit in service.get_all_fruits():
        if fruit.fruit_name.lower() == name.lower():
            return fruit
    log_event("WARNING", "fruit_not_found", f"No fruit named {name}", fruit=name)
    raise HTTPException(status_code=404, detail="Fruit not found")


# Only for the Day 13 alert test: off unless ENABLE_DEBUG=true
@router.get("/debug/error")
def debug_error():
    if os.getenv("ENABLE_DEBUG") != "true":
        raise HTTPException(status_code=404)
    raise RuntimeError("Forced error for the Day 13 alert")
```

**1c.** Test locally:
```powershell
python -m pytest -q
$env:ENABLE_DEBUG = "true"
uvicorn fruit.main:app --port 8000
```
In a second window:
```powershell
curl.exe -s http://127.0.0.1:8000/fruits/apple
curl.exe -s http://127.0.0.1:8000/fruits/Mango
```
Expect the Apple record, then `Fruit not found`. The first window shows the JSON line. Stop uvicorn with Ctrl+C and run `Remove-Item Env:ENABLE_DEBUG`.

## Step 2 – Create the sinks and the metric **before** any traffic

Sinks and log-based metrics only see entries that arrive **after** they're created. Ledger rows first, then:

**A log-based metric** (counts matching entries):
```powershell
gcloud logging metrics create fruit_not_found --description="Requests for a fruit that does not exist" "--log-filter=resource.type=cloud_run_revision AND jsonPayload.event=fruit_not_found"
```

**A log bucket with 7-day retention and Log Analytics, plus its sink:**
```powershell
gcloud logging buckets create fruit-logs --location=global --retention-days=7 --enable-analytics --description="Day 13"
gcloud logging sinks create fruit-to-bucket logging.googleapis.com/projects/fn-fruits/locations/global/buckets/fruit-logs "--log-filter=resource.type=cloud_run_revision AND resource.labels.service_name=fruit"
```

**A BigQuery dataset, plus its sink:**
```powershell
bq --location=us-central1 mk --dataset fn-fruits:logs_ds
gcloud logging sinks create fruit-to-bq bigquery.googleapis.com/projects/fn-fruits/datasets/logs_ds --use-partitioned-tables "--log-filter=resource.type=cloud_run_revision AND jsonPayload.event=fruit_not_found"
```

**Let the sink write to BigQuery.** A sink writes as its own **writer identity**, which has no access until you grant it:
```powershell
$WRITER = gcloud logging sinks describe fruit-to-bq --format="value(writerIdentity)"
$WRITER
gcloud projects add-iam-policy-binding fn-fruits --member=$WRITER --role=roles/bigquery.dataEditor --condition=None
gcloud logging sinks list --format="table(name,destination)"
```
- `$WRITER` already starts with `serviceAccount:`.
- Best practice is to grant `dataEditor` on the **dataset only**. The project-level grant keeps today's command simple, and Step 9 removes it.
- `fruit-to-bucket` needs no grant, because the log bucket is in the same project.

Exam facts:
- The **Log Router** checks every entry against **every** sink, so one entry can go to several places.
- `_Required` holds **Admin Activity** and **System Event** audit logs for **400 days**. You can't change, exclude or delete it. `_Default` keeps the rest for **30 days** and can be changed.
- Sink destinations: **log bucket** (search and retention), **BigQuery** (SQL analysis), **Cloud Storage** (cheap long-term archive), **Pub/Sub** (stream to a tool such as Splunk).
- An **exclusion filter** on a sink keeps noisy logs out of it, which saves money.
- **Aggregated sink**: set on a folder or organisation with `--include-children`, it collects logs from every project below.

## Step 3 – Deploy

```powershell
gcloud artifacts repositories create fruit-repo --repository-format=docker --location=us-central1 "--labels=course=ace,week=6"
gcloud iam service-accounts create fruit-run-sa --display-name="Fruit Cloud Run SA"
gcloud builds submit --config=cloudbuild.yaml --substitutions=_TAG=day13
$SA = "fruit-run-sa@fn-fruits.iam.gserviceaccount.com"
gcloud run deploy fruit --image=us-central1-docker.pkg.dev/fn-fruits/fruit-repo/fruit:day13 --region=us-central1 --service-account=$SA --allow-unauthenticated --min-instances=0 --max-instances=2 --set-env-vars=ENABLE_DEBUG=true "--labels=course=ace,week=6"
$URL = gcloud run services describe fruit --region=us-central1 --format="value(status.url)"
Invoke-RestMethod "$URL/fruits/apple"
```
If `infra/` contains a `.terraform` folder, add `infra/` to `.gcloudignore` first (Day 12 Step 2).

## Step 4 – Make some logs and read them

Ten requests for a fruit that doesn't exist:
```powershell
1..10 | ForEach-Object { curl.exe -s -o NUL -w "%{http_code} " "$URL/fruits/Mango" }
```
Expect ten times `404`. Wait about 30 seconds, then:
```powershell
gcloud logging read "resource.type=cloud_run_revision AND jsonPayload.event=fruit_not_found" --limit=5 --freshness=1h --format="table(timestamp,severity,jsonPayload.event,jsonPayload.fruit)"
gcloud logging read "resource.type=cloud_run_revision AND httpRequest.status=404" --limit=3 --freshness=1h --format="table(timestamp,httpRequest.requestUrl,httpRequest.latency)"
```
- The first reads **your** log lines. The second reads Cloud Run's own **request log**, which you get without any code.
- In the console: **Logging → Logs Explorer**. Click a value in an entry and choose **Show matching entries** to build a filter.

**Query the copies.** BigQuery (the table can take a few minutes to appear):
```powershell
bq ls --format=json fn-fruits:logs_ds
bq --project_id=fn-fruits query --use_legacy_sql=false "SELECT jsonPayload.fruit, COUNT(*) AS n FROM logs_ds.run_googleapis_com_stdout GROUP BY 1"
```
- **Where to run `bq`:** in the same local PowerShell window as `gcloud`. `bq` is BigQuery's command-line tool and comes with the Cloud SDK, so it has nothing to do with Cloud SQL. You can also run it in Cloud Shell, or paste just the `SELECT ...` into **BigQuery → SQL workspace** in the console.
- Keep `--format=json` on `bq ls`. The sink sets the table to expire on 31 Dec 9999, and on Windows plain `bq ls` crashes with `OSError: [Errno 22]` when it tries to show that date. It's only a display bug: the table is fine, and plain `bq ls` works in Cloud Shell.
Log Analytics, in the console under **Logging → Log Analytics**:
```sql
SELECT severity, JSON_VALUE(json_payload.event) AS event, COUNT(*) AS n
FROM `fn-fruits.global.fruit-logs._AllLogs`
GROUP BY severity, event
```
If the `bq` table doesn't appear after 5 minutes, send a few more 404s. Entries sent before the IAM grant took effect can be missing.

**Log Analytics vs a BigQuery sink:** Log Analytics runs SQL on the log bucket itself, with no copy. Use a BigQuery sink to join logs with other data or keep them in your own dataset.

## Step 5 – An email notification channel

In the console, so your address never appears in a command or a file:
1. **Monitoring → Alerting → Edit notification channels**.
2. **Email → Add new**, enter your address, and name it `ace-email`.

Get its ID:
```powershell
$TOKEN = gcloud auth print-access-token
$CH = (Invoke-RestMethod "https://monitoring.googleapis.com/v3/projects/fn-fruits/notificationChannels" -Headers @{ Authorization = "Bearer $TOKEN" }).notificationChannels[0].name
$CH
```
Expect `projects/fn-fruits/notificationChannels/` and a number. (gcloud's own `channels` command is only in `beta`, which isn't installed on your PC.)

Other channel types: SMS, the Google Cloud mobile app, PagerDuty, Slack, webhooks and **Pub/Sub**.

## Step 6 – Two alert policies

Read the two files in `monitoring/`, then:
```powershell
gcloud monitoring policies create --policy-from-file=monitoring\alert-run-5xx.json --notification-channels=$CH
gcloud monitoring policies create --policy-from-file=monitoring\alert-fruit-not-found.json --notification-channels=$CH
gcloud monitoring policies list --format="table(displayName,enabled,name)"
```
If the second one says it **can't find the metric**, the new metric has no data yet. Send the ten 404s again, wait 2–5 minutes and retry.

**Trigger both:**
```powershell
1..10 | ForEach-Object { curl.exe -s -o NUL -w "%{http_code} " "$URL/fruits/Mango" }
1..5  | ForEach-Object { curl.exe -s -o NUL -w "%{http_code} " "$URL/debug/error" }
```
Expect ten `404` and five `500`. The emails take about **3–10 minutes**. Meanwhile, look at **Monitoring → Alerting** (open incidents) and **Error Reporting**, where the forced `RuntimeError` is grouped with its stack trace.

- Parts of a policy: **condition** (metric, threshold, duration) + **notification channel** + **documentation** (what to do about it).
- `duration: 0s` fires on the first bad value. In production, a few minutes avoids alerts for short spikes.
- A policy can also alert when a metric is **missing** (metric absence).

## Step 7 – An uptime check

```powershell
$RUNHOST = ([Uri]$URL).Host
gcloud monitoring uptime create fruit-up --resource-type=uptime-url "--resource-labels=host=$RUNHOST,project_id=fn-fruits" --protocol=https --path=/health --period=5 --timeout=10
gcloud monitoring uptime list-configs --format="table(displayName,name,period)"
```
After about 5 minutes, open **Monitoring → Uptime checks → fruit-up**: several regions should show green.

- `/health`, not `/healthz`: Cloud Run reserves `/healthz` (Day 5).
- The variable is `$RUNHOST` because `$HOST` is reserved in PowerShell.
- An uptime check calls your app from **outside**, from several places in the world. It sends no email by itself: you add an **alert policy** on it (**Create alert policy** in its menu, optional today).

## Step 8 – (Optional, about 20 minutes) Ops Agent on a VM

Compute Engine reports CPU, disk I/O and network by itself. It **can't see memory use, disk space used or your app's log files**, because those are inside the OS. The **Ops Agent** adds them.

Ledger row first, then:
```powershell
gcloud compute instances create ops-vm --zone=us-central1-a --machine-type=e2-small --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=10GB --scopes=cloud-platform "--metadata=startup-script=cd /tmp && curl -sSO https://dl.google.com/cloudagents/add-google-cloud-ops-agent-repo.sh && bash add-google-cloud-ops-agent-repo.sh --also-install" "--labels=course=ace,week=6"
```
The startup script installs the agent, so you don't need SSH. Wait about 5 minutes, then in **Monitoring → Metrics Explorer** choose **VM Instance → Agent → Memory utilization**.

- The VM's service account needs `roles/monitoring.metricWriter` and `roles/logging.logWriter`. The Compute default SA has both through `roles/editor`.
- Delete it as soon as you've seen the graph:
```powershell
gcloud compute instances delete ops-vm --zone=us-central1-a --quiet
```

---

## Step 9 – Teardown

**Alerts and uptime check first**, or they email you when the app disappears. These lines delete **every** alert policy and uptime check in `fn-fruits`. There were none before today:
```powershell
gcloud monitoring policies list --format="value(name)" | ForEach-Object { gcloud monitoring policies delete $_ --quiet }
gcloud monitoring uptime list-configs --format="value(name)" | ForEach-Object { gcloud monitoring uptime delete $_ --quiet }
```
The notification channel, in the console: **Monitoring → Alerting → Edit notification channels →** delete `ace-email`.

Logging and BigQuery:
```powershell
gcloud logging sinks delete fruit-to-bq --quiet
gcloud logging sinks delete fruit-to-bucket --quiet
gcloud logging buckets delete fruit-logs --location=global --quiet
gcloud logging metrics delete fruit_not_found --quiet
gcloud projects remove-iam-policy-binding fn-fruits --member=$WRITER --role=roles/bigquery.dataEditor --condition=None
bq rm -r -f -d fn-fruits:logs_ds
```
In a new window, `$WRITER` is empty. Run its line from Step 2 again **before** you delete `fruit-to-bq`.

The app:
```powershell
gcloud run services delete fruit --region=us-central1 --quiet
gcloud artifacts repositories delete fruit-repo --location=us-central1 --quiet
gcloud iam service-accounts delete fruit-run-sa@fn-fruits.iam.gserviceaccount.com --quiet
gcloud storage rm --recursive gs://fn-fruits_cloudbuild
```
Check that nothing is left:
```powershell
gcloud monitoring policies list
gcloud monitoring uptime list-configs
gcloud logging sinks list --format="value(name)"            # only _Required and _Default
gcloud logging metrics list
gcloud logging buckets list
bq --project_id=fn-fruits ls                                # no datasets
gcloud run services list
gcloud compute instances list
gcloud storage buckets list --format="value(name)"          # empty
```
- **`fruit-logs` can stay listed as `DELETE_REQUESTED` for 7 days.** That's normal: it can be restored in that time. `ace-leftovers.sh` may show it too.
- Then run `bash scripts/ace-leftovers.sh fn-fruits`, tick the ledger, fill in the log, and commit with tag `v-13`.

## Exam summary

| Question | Answer |
|---|---|
| Keep logs for years, cheaply | Sink to **Cloud Storage** (Archive class) |
| Analyse logs with SQL | **Log Analytics** on the log bucket, or a sink to **BigQuery** |
| Stream logs to Splunk or another tool | Sink to **Pub/Sub** |
| Logs from all projects in one place | **Aggregated sink** on the organisation or folder |
| The sink exists, but nothing arrives | The **writer identity** lacks a role on the destination |
| Alert on a text or field in the logs | **Log-based metric** + alert policy (or a log-based alert) |
| Is the site reachable from outside? | **Uptime check** |
| VM memory or disk space used | **Ops Agent** |
| Prometheus metrics without running Prometheus storage | **Managed Service for Prometheus** |
| One dashboard for several projects | Add the projects to one **metrics scope** |
| Who deleted the VM? | **Admin Activity** audit log (always on, 400 days) |
| Who **read** the object in the bucket? | **Data Access** audit log (off by default, except BigQuery) |

**Cloud SQL vs BigQuery:**

| | Cloud SQL | BigQuery |
|---|---|---|
| What it is | Managed MySQL, PostgreSQL or SQL Server | Serverless data warehouse |
| Built for | Transactions (OLTP): the app's reads and writes | Analytics (OLAP): scanning large data |
| Tool | `gcloud sql ...` and a `mysql` client | `bq` or the BigQuery console |
| Billing | The instance, while it runs | Storage, plus the bytes each query scans |

Rule of thumb: "analyze logs or large datasets with SQL" means **BigQuery**. "The app's relational database" means **Cloud SQL**.

Roles to know: `roles/logging.viewer` (read logs), `roles/logging.privateLogViewer` (also Data Access logs), `roles/logging.configWriter` (sinks and metrics), `roles/monitoring.viewer`, `roles/monitoring.editor`.

## Checkpoint (answer without notes)

1. What's the difference between the `_Required` and `_Default` log buckets?
2. You made a sink to BigQuery, but the dataset stays empty. What do you check first?
3. Why did the sinks and the metric have to exist before the traffic?
4. An auditor wants 5 years of logs at the lowest cost. Which destination?
5. Name the three parts of an alert policy.
6. Why can't Cloud Monitoring show a VM's memory use without the Ops Agent?
7. Uptime check or log-based metric: which one tells you that DNS for your site is broken?
8. Which audit log shows who deleted a bucket? Which one shows who read a file in it?

## My log (fill in)

- Date / time spent:
- Did both alert emails arrive? After how long?
- Rows in BigQuery / Log Analytics:
- Uptime check green?
- Optional Step 8 done?
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
