# Day 9 – Finish Day 8, then BigQuery and Pub/Sub (Week 4, exam §2.2, §3.4, §4.4)

**Goal:**
- **Part A, finish Day 8 properly:** rebuild the database and deploy the **fixed** code. Insert **Banana** in MySQL and see Cloud Run return it, which proves the app reads Cloud SQL.
- **Part B, BigQuery:** export prices from Cloud SQL to CSV in Cloud Storage, load it into a BigQuery table, and query it, always checking the cost with `--dry_run` first.
- **Part C, Pub/Sub:** a topic and a pull subscription. Publish, pull, ack, and watch redelivery when you don't ack.
- **Delete everything** at the end. That completes Week 4.

**What it costs (rough):**
- Cloud SQL as on Day 8: about US$0.01/hour plus storage and IP, **billed every hour it exists**. Part B reuses the same instance, so delete it only at the end.
- BigQuery: the first **1 TiB of queries** and **10 GiB of storage** each month are free. Today's table is a few hundred bytes.
- Pub/Sub: the first **10 GiB of messages** a month are free.
- Expect **well under US$0.30**. **Everything is deleted in Step 12.**

> Public repo: no password, token or signed URL here.
> PowerShell from `D:\dev\gcp`, with your venv active (`.\.venv\Scripts\Activate.ps1`). Variables only exist in their own window.
> `bq` may print a `RequestsDependencyWarning` about urllib3 on every call. It's harmless: gcloud's bundled Python libraries.

## Starting point (checked 2026-12-07)

| Item | State |
|---|---|
| Git | `master` at `dbe7798` (`GCP- Day 07`). **Day 8 isn't committed yet:** the fixed `fruit/api/*.py`, the three `mysql_*` files, `settings.py`, `requirements.txt`, `.gitignore` (`.venv/`), `notes/day08.md`, the ledger. Commit and tag `v-08` first (Step 0). |
| Code | Each API file has **one** `get_service()`, above the routes. With `DB_BACKEND=mysql`, the routes get the MySQL repositories (checked 2026-12-04). |
| `fn-fruits` | Clean: no Cloud SQL, Cloud Run, secrets, buckets, Pub/Sub topics or BigQuery datasets. Only the two default SAs. |
| APIs | `bigquery` and `pubsub` are **already enabled**. So are `sqladmin`, `secretmanager`, `run`, `cloudbuild`, `artifactregistry`. |
| Ledger | Two rows unticked: the Day 3 Cloud Shell clone, and **`fruit-sql-1202`**, which was verified deleted on 2026-12-04, so tick it. |

## How the pieces connect

```
 Part A (Day 8 again):  Cloud Run "fruit" (fruit-run-sa) ──socket──► Cloud SQL $SQL / inventory     ◄── Banana inserted from Cloud Shell
 Part B:                Cloud SQL ──export csv (as $SQLSA)──► gs://fn-fruits-sql/prices.csv ──bq load──► BigQuery fruit_ds.prices ──► bq query
 Part C:                you ──publish──► topic fruit-events ──► subscription fruit-sub (pull) ──► you pull + ack
```

---

## Step 0 – Commit Day 8 first

```powershell
git status
git add .gitignore requirements.txt fruit notes
git status                 # check: no .venv, nothing from private/
git commit -m "GCP- Day 08"
git tag -a v-08 -m "Day 08"
git push fn-fruit master
git push fn-fruit v-08
```
This way, today's build in Step 4 comes from committed, reviewed code.

# Part A – Finish Day 8 (about 40 minutes)

This is a condensed repeat of [Day 8](day08.md). Look there for the explanations.

## Step 1 – Variables, then start the instance

```powershell
$SQL  = "fruit-sql-$(Get-Date -Format MMdd)"       # e.g. fruit-sql-1207
$B    = "fn-fruits-sql"
$IMG  = "us-central1-docker.pkg.dev/fn-fruits/fruit-repo/fruit"
$SA   = "fruit-run-sa@fn-fruits.iam.gserviceaccount.com"
$CONN = "fn-fruits:us-central1:$SQL"
$SQL; $CONN
```
Write the ledger rows first. Then:
```powershell
$bytes = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes); $pw = ([Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', '').Substring(0, 24); [IO.File]::WriteAllText("$PWD\private\fruit-db-pass.txt", $pw, (New-Object Text.UTF8Encoding $false)); Remove-Variable pw, bytes
gcloud sql instances create $SQL --database-version=MYSQL_8_0 --edition=ENTERPRISE --tier=db-f1-micro --region=us-central1 --availability-type=ZONAL --storage-type=SSD --storage-size=10GB --no-storage-auto-increase --no-backup
```
While it's being created (second window, same variables):
```powershell
gcloud secrets create fruit-db-pass --replication-policy=automatic --data-file=private\fruit-db-pass.txt "--labels=course=ace,week=4"
gcloud artifacts repositories create fruit-repo --repository-format=docker --location=us-central1 "--labels=course=ace,week=4"
gcloud iam service-accounts create fruit-run-sa --display-name="Fruit Cloud Run SA"
gcloud builds submit --config=cloudbuild.yaml --substitutions=_TAG=mysql
```
The build runs the tests and pushes `fruit:mysql` while the instance is being created.

## Step 2 – Database, user, import (when the instance is `RUNNABLE`)

```powershell
gcloud sql databases create inventory --instance=$SQL
$pw = Get-Content -Raw private\fruit-db-pass.txt; gcloud sql users create fruit --instance=$SQL --host=% "--password=$pw"; Remove-Variable pw
gcloud sql databases list --instance=$SQL          # inventory must be listed before the import
gcloud storage buckets create "gs://$B" --location=us-central1 --uniform-bucket-level-access --public-access-prevention "--labels=course=ace,week=4"
gcloud storage cp sql\inventory-mysql.sql "gs://$B/inventory-mysql.sql"
$SQLSA = gcloud sql instances describe $SQL --format="value(serviceAccountEmailAddress)"
gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$SQLSA" --role=roles/storage.objectAdmin
gcloud sql import sql $SQL "gs://$B/inventory-mysql.sql" --database=inventory --quiet
```
- This time the instance SA gets **`objectAdmin`**, not just `objectViewer`, because Part B **exports** a file into this bucket (read **and** write). It's still limited to this one bucket.
- **Keep this bucket** until the end. Part B uses it.

## Step 3 – IAM for the app

```powershell
gcloud projects add-iam-policy-binding fn-fruits --member="serviceAccount:$SA" --role=roles/cloudsql.client --condition=None
gcloud secrets add-iam-policy-binding fruit-db-pass --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
```

## Step 4 – Deploy and test

```powershell
gcloud run deploy fruit --image="${IMG}:mysql" --region=us-central1 --service-account=$SA --allow-unauthenticated --min-instances=0 --max-instances=2 --add-cloudsql-instances=$CONN --set-secrets=DB_PASS=fruit-db-pass:latest "--set-env-vars=DB_BACKEND=mysql,DB_USER=fruit,DB_NAME=inventory,INSTANCE_CONNECTION_NAME=$CONN" "--labels=course=ace,week=4"
$URL = gcloud run services describe fruit --region=us-central1 --format="value(status.url)"
Invoke-RestMethod "$URL/fruits"
Invoke-RestMethod "$URL/locations"
```
Expect Apple and Orange, and the three locations.

## Step 5 – The Banana test (the real proof)

In **Cloud Shell** (replace `1207` with your date):
```bash
gcloud config set project fn-fruits
cloud-sql-proxy fn-fruits:us-central1:fruit-sql-1207 --port 3306 &
mysql -h 127.0.0.1 -u fruit -p"$(gcloud secrets versions access latest --secret=fruit-db-pass)" inventory
```
```sql
INSERT INTO fruit (fruit_name) VALUES ('Banana');
SELECT * FROM fruit;
exit
```
```bash
kill %1
```
Back in PowerShell:
```powershell
Invoke-RestMethod "$URL/fruits"
```
**Banana must appear**, with no redeploy. The image's SQLite file has no Banana, so this proves the data comes from Cloud SQL. If Banana is missing, the app is still on SQLite: check `DB_BACKEND` in `gcloud run services describe fruit --region=us-central1 --format="yaml(spec.template.spec.containers[0].env)"`.

You can delete the Cloud Run service now (Step 12 lists it too). Parts B and C don't need it:
```powershell
gcloud run services delete fruit --region=us-central1 --quiet
```

# Part B – BigQuery

## Step 6 – Export prices from Cloud SQL to CSV

Write the ledger row (the export file goes in the existing bucket), then:
```powershell
gcloud sql export csv $SQL "gs://$B/prices.csv" --database=inventory "--query=SELECT l.location_name, t.fruit_type_name, p.price FROM fruit_type_location p JOIN fruit_type t ON t.fruit_type_id = p.fruit_type_id JOIN location l ON l.location_id = p.location_id"
gcloud storage cat "gs://$B/prices.csv"
```
Expect 4 lines like `"Costco","Gala","2.50"`. The CSV has **no header row**.

Exam facts:
- `export csv` takes a **`--query`** (one result set). `export sql` dumps whole databases or tables.
- The export runs **as the instance SA**, which needs **write** access to the bucket. That's why Step 2 used `objectAdmin`. With only `objectViewer`, the export fails with "not authorized".
- Exports from a busy production instance can slow it down. **Serverless export** (`--offload`) runs it on a temporary copy, at extra cost.

## Step 7 – Dataset and load

Write the ledger row (dataset), then:
```powershell
bq --location=us-central1 mk --dataset --description="ACE day 9" --label=course:ace --label=week:4 fn-fruits:fruit_ds
bq load --source_format=CSV fn-fruits:fruit_ds.prices "gs://$B/prices.csv" location:STRING,fruit_type:STRING,price:NUMERIC
bq show --schema --format=prettyjson fn-fruits:fruit_ds.prices
bq head -n 10 fn-fruits:fruit_ds.prices
```
- The schema is given inline (`name:TYPE,...`), because the CSV has no header. `--autodetect` would guess types and name the columns `string_field_0`, and so on.
- `bq head` previews rows for free: it reads storage directly and runs no query.

Exam facts:
- Hierarchy: **project → dataset → table** (`project:dataset.table` in `bq`, `` `project.dataset.table` `` in SQL).
- **The dataset location is fixed at creation**, and a load from Cloud Storage must come from a compatible location. Here both are `us-central1`.
- Ways to get data in: **load jobs** (batch, free), **streaming / Storage Write API** (real time, billed), **external tables** (query files in Cloud Storage without loading), **Data Transfer Service** (scheduled imports), and **federated queries** to Cloud SQL (`EXTERNAL_QUERY`).

## Step 8 – Query, dry run first

The table name has no hyphen here, so `--project_id` lets you write `fruit_ds.prices` without backticks. In PowerShell, a backtick is the escape character, which makes `` `fn-fruits.fruit_ds.prices` `` awkward.
```powershell
bq --project_id=fn-fruits query --use_legacy_sql=false --dry_run "SELECT location, AVG(price) AS avg_price, COUNT(*) AS n FROM fruit_ds.prices GROUP BY location ORDER BY avg_price"
bq --project_id=fn-fruits query --use_legacy_sql=false "SELECT location, AVG(price) AS avg_price, COUNT(*) AS n FROM fruit_ds.prices GROUP BY location ORDER BY avg_price"
bq --project_id=fn-fruits ls -j -n 5
```
- The dry run prints **"this query will process N bytes"** and runs nothing, so it costs nothing.
- `bq ls -j` lists your **jobs**: loads and queries, each with an ID, a type and a state.

Exam facts:
- **On-demand pricing** charges by **bytes scanned** (US$6.25 per TiB, the first 1 TiB per month free). There's a **10 MB minimum per table referenced**. `--dry_run` (or the console's estimate at the top right) shows the bytes **before** you run.
- Scan less: select only the columns you need (`SELECT *` reads every column), and use **partitioned** tables (by date) and **clustered** tables. `LIMIT` does **not** reduce bytes scanned for normal tables.
- Protect the budget: `--maximum_bytes_billed=...` per query, custom **quotas** per user or project, or **capacity pricing** (reservations, slots).
- IAM: `roles/bigquery.dataViewer` (read tables) + `roles/bigquery.jobUser` (run jobs in a project) is the classic analyst pair. `dataEditor` writes, `admin` manages.

# Part C – Pub/Sub

## Step 9 – Topic, subscription, publish, pull

Write the ledger rows (topic, subscription), then:
```powershell
gcloud pubsub topics create fruit-events "--labels=course=ace,week=4"
gcloud pubsub subscriptions create fruit-sub --topic=fruit-events --ack-deadline=20 --message-retention-duration=1h "--labels=course=ace,week=4"
gcloud pubsub topics publish fruit-events --message="Apple price changed" "--attribute=fruit=Apple,event=price_changed"
gcloud pubsub topics publish fruit-events --message="Banana added" "--attribute=fruit=Banana,event=added"
gcloud pubsub subscriptions pull fruit-sub --limit=5 --auto-ack
```
- Why plain text and not JSON: Windows PowerShell 5.1 **strips the inner double quotes** when it passes an argument to a native program, so `'{"fruit":"Apple"}'` would arrive at gcloud as `{fruit:Apple}`. **Attributes** (key=value pairs next to the message body) carry the structured part. Real apps publish JSON from code, where this isn't a problem.
- `--auto-ack` acknowledges what it pulled, so the messages are done and won't come back.

## Step 10 – No ack means redelivery

```powershell
gcloud pubsub topics publish fruit-events --message="Orange added"
gcloud pubsub subscriptions pull fruit-sub --limit=5                 # no --auto-ack: shows an ACK_ID
```
Wait about 20 seconds (the ack deadline), then pull again:
```powershell
gcloud pubsub subscriptions pull fruit-sub --limit=5
```
The **same message comes back**: it was never acknowledged. Acknowledge it with the `ACK_ID` from the output:
```powershell
gcloud pubsub subscriptions ack fruit-sub --ack-ids="<paste ACK_ID>"
gcloud pubsub subscriptions pull fruit-sub --limit=5                 # now: Listed 0 items
```

Exam facts:
- **Topic** = where publishers send. **Subscription** = a named queue on a topic. **Each subscription gets every message.** Several subscribers sharing **one** subscription split the messages (load balancing); separate subscriptions = fan-out.
- **Pull** (the subscriber asks) vs **push** (Pub/Sub POSTs to an HTTPS endpoint, e.g. Cloud Run, with an OIDC token). There are also **BigQuery** and **Cloud Storage** subscriptions, which write messages straight into a table or bucket.
- Delivery is **at least once** by default, so consumers must be **idempotent** (as with Day 6's event function). **Exactly-once** delivery and **ordering keys** are optional per-subscription features.
- **Ack deadline** (10–600 s): if a message isn't acked in time, it's redelivered. A **dead-letter topic** catches messages that fail too many times.
- Retention: unacked messages are kept for 7 days by default (`--message-retention-duration`, up to 31 days). **Seek** replays a subscription to a timestamp or snapshot.
- When to use it: decoupling services (e.g. the order → notification flow in your OrderProcessing project), event ingestion, fan-out. Eventarc for Cloud Storage (Day 6) used a Pub/Sub topic under the hood.

## Step 11 – (Read only) Which data service?

| Need | Pick |
|---|---|
| Transactions, joins, an app's main database | **Cloud SQL** (or AlloyDB, or Spanner for global scale) |
| Analytics over large data, SQL, pay per scan | **BigQuery** |
| Messaging and events between services | **Pub/Sub** |
| Files, images, backups, data lake | **Cloud Storage** |
| Key/value at massive scale, low latency | **Bigtable** |
| Document DB for apps | **Firestore** |

---

## Step 12 – Teardown (everything created today)

```powershell
gcloud run services delete fruit --region=us-central1 --quiet           # skip if already deleted in Step 5
gcloud pubsub subscriptions delete fruit-sub --quiet
gcloud pubsub topics delete fruit-events --quiet
bq rm -r -f -d fn-fruits:fruit_ds                                          # dataset + its tables
gcloud sql instances delete $SQL --quiet
gcloud secrets delete fruit-db-pass --quiet
gcloud storage rm --recursive "gs://$B"                                    # import file + prices.csv + bucket
gcloud artifacts repositories delete fruit-repo --location=us-central1 --quiet
gcloud projects remove-iam-policy-binding fn-fruits --member="serviceAccount:$SA" --role=roles/cloudsql.client --condition=None
gcloud iam service-accounts delete $SA --quiet
gcloud storage rm --recursive gs://fn-fruits_cloudbuild
```
Check that nothing is left:
```powershell
gcloud run services list
gcloud sql instances list
gcloud sql backups list --instance=- 2>&1
gcloud secrets list
gcloud pubsub topics list --format="value(name)"
gcloud pubsub subscriptions list --format="value(name)"
bq --project_id=fn-fruits ls                                               # no datasets
gcloud artifacts repositories list
gcloud storage buckets list --format="value(name)"                         # must be empty
gcloud iam service-accounts list --format="value(email)"                   # only the compute and appspot defaults
gcloud projects get-iam-policy fn-fruits --flatten="bindings[].members" --filter="bindings.members~fruit-run-sa" --format="value(bindings.role)"   # must be empty
```
- **Job history** (`bq ls -j`) stays. It can't be deleted and costs nothing.
- **Kept on purpose:** this note. Commit and tag `v-09`.
- Then run `bash scripts/ace-leftovers.sh fn-fruits` (Git Bash or Cloud Shell). It must print `CLEAN`.

## Checkpoint (answer without notes)

1. What did the Banana test prove that a plain `/fruits` response couldn't?
2. Why did the instance SA need `objectAdmin` today instead of `objectViewer`?
3. How do you see what a BigQuery query will cost before running it? Name two ways to make a query scan fewer bytes.
4. Does `LIMIT 10` make a query cheaper on a normal table? Why or why not?
5. Which two roles does an analyst typically need to query a dataset?
6. Topic vs subscription: three apps each need every message. How many subscriptions?
7. What happens to a pulled message that is never acknowledged?
8. Pull vs push subscription: when would you use push?

## My log (fill in)

- Date / time spent:
- Instance name used (`$SQL`):
- Did Banana appear in Step 5?
- Dry-run bytes in Step 8:
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
