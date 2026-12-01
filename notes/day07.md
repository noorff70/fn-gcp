# Day 7 – Cloud SQL (MySQL) and Secret Manager (Week 4, exam §2.2, §3.4, §4.4, §5.2)

**Goal:**
- Move the fruit data from SQLite into a real managed database:
  - create the smallest **Cloud SQL for MySQL** instance
  - generate a password that **only ever lives in `private/`**, and store it in **Secret Manager**
  - create the database `inventory` and the user `fruit`
  - **import** the data from a Cloud Storage bucket
  - query it, take a **backup**, delete a row, and **restore**
- **Delete everything** at the end. Cloud SQL is the most expensive thing in this course, so it never stays overnight.
- Day 8 connects Cloud Run to this database: a MySQL repository in the app, `--add-cloudsql-instances` and `--set-secrets`.

**What it costs (rough, check current pricing):**
- Cloud SQL Enterprise `db-f1-micro`: about US$0.01/hour, plus 10 GB SSD storage (about US$1.70/month, so pennies for a few hours), plus a small hourly charge for the public IPv4 address.
- **It's billed every hour the instance exists**, even with no queries. A stopped instance still pays for storage and the IP. Only **delete** stops all charges.
- Secret Manager: 6 active secret versions and 10,000 access operations a month are free.
- The import bucket is a few KB.
- Expect **well under US$0.25** for a 3-hour session. **Everything is deleted in Step 10.**

> Public repo: the **password never appears in this file, in the ledger or in chat**. It's read from `private/fruit-db-pass.txt` (git-ignored) whenever it's needed.
> PowerShell from `D:\dev\gcp`. Quote arguments that contain commas.

## Starting point (checked 2026-11-30)

| Item | State |
|---|---|
| gcloud | `ace` config → `md.faizul.noor@gmail.com`, `fn-fruits`, `us-central1` |
| Git | `master` at `e1c30f1` (`GCP- Day 05`), tag `v-05`. **Day 6 isn't committed yet**: `notes/day06.md`, `gcs/`, `loader/`, the ledger change and `Study_Aid_GCP_Architecture.pdf` are untracked or modified. |
| Day 6 teardown | Verified clean: no functions, Eventarc triggers, Pub/Sub topics or subscriptions, buckets, Artifact Registry repos, Day 6 service accounts or IAM bindings. **The 8 Day 6 ledger rows are still `[ ]`. Tick them.** |
| `fn-fruits` | 0 VMs, disks, IPs, forwarding rules, Cloud Run services, buckets. Service accounts: only the Compute default and `fn-fruits@appspot...` (App Engine default, appeared with Day 6, free). |
| APIs | `sqladmin` (Cloud SQL Admin) and `secretmanager` are **not enabled** yet (Step 0) |
| New file (made for today) | [`sql/inventory-mysql.sql`](../sql/inventory-mysql.sql): your SQLite schema and data (4 tables, 12 rows) rewritten for MySQL 8 |

## How the pieces connect

```
 your PC                                   Google Cloud (us-central1)
 private/fruit-db-pass.txt ──(Step 1)──┐
                                       ├─► Secret Manager: fruit-db-pass (version 1)          ◄── Day 8: Cloud Run reads it
                                       └─► Cloud SQL user "fruit" password
 sql/inventory-mysql.sql ── cp ──► bucket gs://fn-fruits-sql ── gcloud sql import ──► Cloud SQL instance $SQL
                                                (read by the instance's own service account)      └─ database "inventory"
 Cloud Shell ── gcloud sql connect (starts the Cloud SQL Auth Proxy) ──► mysql> SELECT ...
```

## Who does what

| Step | Who | Role | On which resource | What it does |
|---|---|---|---|---|
| 0 | You | Owner | project | Enable `sqladmin` and `secretmanager` |
| 2–4 | You | Owner (includes `cloudsql.admin`) | instance | Create the instance, database and user |
| 3 | You | Owner (includes `secretmanager.admin`) | secret | Create the secret and read it back |
| 5 | **Instance service account** (`p…-…@gcp-sa-cloud-sql.iam.gserviceaccount.com`, Google-managed, one per instance) | `storage.objectViewer` | **bucket** `fn-fruits-sql` only | Cloud SQL reads the `.sql` file itself. Your Owner role is not used for that. |
| 6 | You, in Cloud Shell | Owner + the MySQL user `fruit` | instance | `gcloud sql connect` starts the Auth Proxy (IAM), then you log in to MySQL with the password |
| Day 8 | `fruit-run-sa` | `cloudsql.client` + `secretmanager.secretAccessor` | project / secret | Cloud Run connects to the database and reads the password |

**Two different kinds of login, a classic exam point:**
- **IAM** decides who may **manage** the instance (create, patch, back up, delete), through the Cloud SQL Admin API.
- **MySQL users** (`fruit`, `root`) decide who may **log in to the database** and run SQL.
- They're separate. Being project Owner doesn't give you a MySQL login, and a MySQL user can't delete the instance. The exception is **IAM database authentication**, an optional feature that maps IAM principals to MySQL users.

---

## Step 0 – Variables and APIs

```powershell
$SQL = "fruit-sql-$(Get-Date -Format MMdd)"       # e.g. fruit-sql-1130
$B   = "fn-fruits-sql"
$SQL
gcloud services enable sqladmin.googleapis.com secretmanager.googleapis.com
```
- **Why the date in the name:** after you delete a Cloud SQL instance, **its name stays reserved for up to a week**. Day 8 creates a new instance, and `fruit-sql` again would fail. A date suffix avoids that.
- Variables are lost when you close PowerShell. In a new window, set `$SQL` and `$B` again, using **the same date** as the instance you created.

## Step 1 – Generate the password into `private/` (never printed)

```powershell
$bytes = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$pw = ([Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', '').Substring(0, 24)
[IO.File]::WriteAllText("$PWD\private\fruit-db-pass.txt", $pw, (New-Object Text.UTF8Encoding $false))
Remove-Variable pw, bytes
(Get-Content -Raw private\fruit-db-pass.txt).Length          # 24, and no newline at the end
git check-ignore -v private\fruit-db-pass.txt                # must print: .gitignore:4:private/ ...
```
- `RandomNumberGenerator` is a cryptographic random generator. `Get-Random` isn't, so don't use that for passwords.
- Letters and digits only, so the password never needs escaping in PowerShell, URLs or MySQL.
- `WriteAllText` writes **no trailing newline**. With a newline at the end, the password stored in Secret Manager would be different from the MySQL one.

## Step 2 – Create the Cloud SQL instance (takes 5–10 minutes)

Write the ledger row first (use the real name from `$SQL`), then:
```powershell
gcloud sql instances create $SQL --database-version=MYSQL_8_0 --edition=ENTERPRISE --tier=db-f1-micro --region=us-central1 --availability-type=ZONAL --storage-type=SSD --storage-size=10GB --no-storage-auto-increase --no-backup
```
- **No `--labels` here (seen 2026-11-30):** gcloud 593 has no labels flag for `sql instances create` or `patch` ("unrecognized arguments"). Cloud SQL calls them *user labels*. You set them in the console, the API or Terraform instead. Nothing is created when gcloud rejects a flag.
While it's being created, do **Step 3** in a second PowerShell window (set `$SQL` and `$B` there too). Then check:
```powershell
gcloud sql instances describe $SQL --format="yaml(name,state,databaseVersion,settings.edition,settings.tier,settings.availabilityType,ipAddresses,serviceAccountEmailAddress,settings.ipConfiguration.authorizedNetworks)"
```
- `state: RUNNABLE` means it's ready.
- It has a **public IP**, but `authorizedNetworks` is empty, so **nobody can reach MySQL directly**. Only the Cloud SQL Auth Proxy, the language connectors and `gcloud sql connect` (Step 6) get in. They authenticate with IAM and encrypt with TLS.
- `--no-backup` turns off *automated* daily backups to save cost. *On-demand* backups (Step 7) still work.

Exam facts:
- **Editions:** **Enterprise** (standard, `db-f1-micro` / `db-g1-small` shared-core tiers allowed) and **Enterprise Plus** (faster machines, 99.99% SLA, data cache, near-zero-downtime maintenance). Pass `--edition` explicitly, because the default can differ by database version.
- **HA:** `--availability-type=REGIONAL` keeps a standby in a **second zone** with synchronous replication and automatic failover. It's for **availability**, not for reading.
- **Read replicas** (`gcloud sql instances create NAME --master-instance-name=$SQL`) use **asynchronous** replication to scale **reads**. They can be in another region (cross-region replica, for DR), and need binary logging (automated backups) on the primary.
- **Storage:** it can grow automatically (`--storage-auto-increase`, on by default) but **never shrink**.
- **Machine type changes** (`instances patch --tier`) restart the instance.

## Step 3 – Secret Manager (do this while Step 2 runs)

Write the ledger row first, then:
```powershell
gcloud secrets create fruit-db-pass --replication-policy=automatic --data-file=private\fruit-db-pass.txt "--labels=course=ace,week=4"
gcloud secrets versions list fruit-db-pass
(gcloud secrets versions access latest --secret=fruit-db-pass).Length     # 24: checks the value without printing it
```
Exam facts:
- A **secret** is a named container. Its **versions** hold the actual values: `1`, `2`, … and the alias `latest`. Adding a version (`gcloud secrets versions add`) is how you **rotate** a password. Old versions can be **disabled** or **destroyed**.
- Reading needs **`roles/secretmanager.secretAccessor`**. Grant it on the **single secret**, not the project, to keep least privilege (Day 8 does this for `fruit-run-sa`).
- Replication: **automatic** (Google chooses the locations) or **user-managed** (you list the regions, e.g. for data residency).
- Cloud Run can inject a secret as an **env var** or a **mounted file** (`--set-secrets=DB_PASS=fruit-db-pass:latest`). Then the password never appears in code, the image or the deploy command.

## Step 4 – Database and user

When the instance is `RUNNABLE`. Write the ledger rows first (they go with the instance, but list them anyway), then:
```powershell
gcloud sql databases create inventory --instance=$SQL
$pw = Get-Content -Raw private\fruit-db-pass.txt; gcloud sql users create fruit --instance=$SQL --host=% "--password=$pw"; Remove-Variable pw
gcloud sql databases list --instance=$SQL
gcloud sql users list --instance=$SQL
```
- `--host=%` means `fruit` may log in from any host. That's safe here because the network path is already closed (no authorized networks). Every connection comes through the proxy or connector.
- `users list` also shows `root` and Google's own `cloudsqlxxx` users. Leave those alone.
- **Gotcha (seen 2026-11-30):** `--password=(Get-Content ...)` **without quotes** is split by PowerShell into two arguments. gcloud then fails with `unrecognized arguments: <the password>` and **prints the password**. Always use `"--password=$pw"` in quotes. If it ever leaks, **rotate**: generate a new password (Step 1), `gcloud secrets versions add fruit-db-pass --data-file=private\fruit-db-pass.txt`, then `gcloud secrets versions destroy 1 --secret=fruit-db-pass`.
- PowerShell history stores `"--password=$pw"` as text, not the password itself.

## Step 5 – Import the data from Cloud Storage

Write the ledger row (bucket) first, then:
```powershell
gcloud storage buckets create "gs://$B" --location=us-central1 --uniform-bucket-level-access --public-access-prevention "--labels=course=ace,week=4"
gcloud storage cp sql\inventory-mysql.sql "gs://$B/inventory-mysql.sql"
$SQLSA = gcloud sql instances describe $SQL --format="value(serviceAccountEmailAddress)"
$SQLSA                                                       # p<number>-<id>@gcp-sa-cloud-sql.iam.gserviceaccount.com
gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$SQLSA" --role=roles/storage.objectViewer
gcloud sql import sql $SQL "gs://$B/inventory-mysql.sql" --database=inventory --quiet
gcloud sql operations list --instance=$SQL --limit=3
```
- **Gotcha to expect:** without the `objectViewer` binding, the import fails with a "not authorized" error that mentions the instance's service account. **Cloud SQL** reads the file, not you.
- If the import fails with "already exists", the tables are there from an earlier try. Drop them in Step 6 (`DROP TABLE fruit_type_location, fruit_type, location, fruit;`) and import again.

Exam facts:
- `gcloud sql import sql` / `export sql` use a **SQL dump**. `import csv` / `export csv` load or dump **one table**. Both go through a **Cloud Storage** bucket, never straight from your PC.
- Exports also run as the instance SA, which then needs `storage.objectCreator` (or `objectAdmin`) on the bucket.
- For big migrations with minimal downtime, use **Database Migration Service**, not dump and import.

## Step 6 – Query it from Cloud Shell

Cloud Shell already has the `mysql` client and `cloud-sql-proxy`. Your PC doesn't need either. The password is read **from Secret Manager**, so nothing is copied, pasted or shown.

1. Open **Cloud Shell** in the console and run (replace `1130` with your date):
   ```bash
   gcloud config set project fn-fruits
   cloud-sql-proxy fn-fruits:us-central1:fruit-sql-1130 --port 3306 &
   mysql -h 127.0.0.1 -u fruit -p"$(gcloud secrets versions access latest --secret=fruit-db-pass)" inventory
   ```
   - The proxy runs in the background (`&`) and listens on `127.0.0.1:3306`. `mysql` connects to it and opens the database `inventory` directly.
   - MySQL warns that a password on the command line can be insecure. The value comes from `$(...)` and is never shown, so that's acceptable for this lab.
2. At the `mysql>` prompt:
   ```sql
   SHOW TABLES;
   SELECT f.fruit_name, t.fruit_type_name, l.location_name, p.price
   FROM fruit_type_location p
   JOIN fruit_type t ON t.fruit_type_id = p.fruit_type_id
   JOIN fruit f      ON f.fruit_id      = t.fruit_id
   JOIN location l   ON l.location_id   = p.location_id
   ORDER BY p.price;
   ```
   Expect 4 rows: Gala, Golden Delicious and Red Delicious at Costco and Food Basic.
3. Leave with `exit`, then stop the proxy with `kill %1`.

**Gotchas (seen 2026-12-01). These leaked the password twice, which forced two rotations:**
- `USE inventory;` typed at the **bash** prompt gives "command not found". SQL only works at `mysql>`.
- With `gcloud sql connect fruit-sql-1130 --user=fruit` you have to paste the password into a **hidden** prompt. A failed paste gives `ERROR 1045 Access denied`, and pasting again at the **bash** prompt prints the password in your history. If that happens: rotate (new password → `gcloud secrets versions add` → `versions destroy <old>` → `gcloud sql users set-password fruit --instance=$SQL --host=% "--password=$pw"`), then run `history -c && history -w && clear` in Cloud Shell.
- `gcloud sql connect ... --database=inventory` fails for MySQL ("only valid for PostgreSQL or SQL Server instances").

Exam facts:
- `gcloud sql connect` (seen 2026-12-01) starts the **Cloud SQL Auth Proxy** on `127.0.0.1:<port>` and points the `mysql` client at it. It authenticates with IAM and encrypts with TLS, and no IP is added to the authorized networks. (Older gcloud versions instead added your IP to the authorized networks for 5 minutes. You may still see that in exam material.)
- **No-client alternative:** the console's **Cloud SQL → your instance → Cloud SQL Studio** runs queries in the browser.

## Step 7 – Backup, delete a row, restore

```powershell
gcloud sql backups create --instance=$SQL --description="day7 before delete"
gcloud sql backups list --instance=$SQL --format="table(id,windowStartTime,type,status)"
$BID = gcloud sql backups list --instance=$SQL --limit=1 --format="value(id)"
$BID
```
In Cloud Shell, connect again as in Step 6 (if the proxy is still running from before, skip the `cloud-sql-proxy` line). Delete a row and check it's gone:
```sql
DELETE FROM fruit_type_location WHERE fruit_type_location_id = 4;
SELECT COUNT(*) FROM fruit_type_location;       -- 3
exit
```
Restore the backup over the same instance. It takes a few minutes, and the instance **restarts**:
```powershell
gcloud sql backups restore $BID --restore-instance=$SQL --quiet
gcloud sql operations list --instance=$SQL --limit=2
```
Connect once more (the restore restarted the instance, so stop the old proxy with `kill %1` and start it again first): `SELECT COUNT(*) FROM fruit_type_location;` should be **4** again.

Exam facts:
- A restore overwrites the **whole instance**, not one table or row. To get back a single row safely, restore to a **different** instance (`--restore-instance=OTHER`) and copy the row over.
- **Automated backups** run daily in a window you choose, and are kept for 7 days by default (configurable).
- **Point-in-time recovery (PITR)** needs automated backups **plus binary logging** (MySQL). It restores to any second in the retention window, as a **new** instance (`gcloud sql instances clone $SQL NEW --point-in-time=...`).
- **Export vs backup:** an export (SQL or CSV file in GCS) is portable and survives deleting the instance. Backups belong to the instance's lifecycle (see Step 10).

## Step 8 – (Optional, 5 min) Stop and start

```powershell
gcloud sql instances patch $SQL --activation-policy=NEVER     # stop
gcloud sql instances describe $SQL --format="value(state,settings.activationPolicy)"
gcloud sql instances patch $SQL --activation-policy=ALWAYS    # start again
```
- A stopped instance pays **no CPU/RAM**, but still pays **storage and the IP address**. That's why we **delete** at the end instead.
- `gcloud sql instances restart $SQL` reboots it (applies some flag changes, clears connections).

## Step 9 – Read only: how apps connect (for Day 8 and the exam)

| Way to connect | How | When |
|---|---|---|
| **Cloud SQL Auth Proxy** | A small program (`cloud-sql-proxy fn-fruits:us-central1:NAME`) listens on `127.0.0.1:3306`, authenticates with IAM and encrypts with TLS | From your PC, a VM or GKE (as a sidecar) |
| **Language connectors** (Python, Java, Go, Node) | The same thing as a library inside the app | App code. Day 8 uses the Python connector. |
| **Cloud Run built-in** | `--add-cloudsql-instances=fn-fruits:us-central1:NAME` mounts a Unix socket at `/cloudsql/...` | Cloud Run. The SA needs `roles/cloudsql.client`. |
| **Private IP** | The instance gets an IP inside your VPC (private services access / VPC peering, or Private Service Connect) | VMs and GKE in the VPC. No public exposure at all. Week 5 networking. |
| **Public IP + authorized networks** | A direct MySQL connection from listed IP ranges | Legacy. **Avoid** opening `0.0.0.0/0`. |

The instance's **connection name** is `PROJECT:REGION:INSTANCE` (`fn-fruits:us-central1:fruit-sql-1130`). Every proxy and connector uses it:
```powershell
gcloud sql instances describe $SQL --format="value(connectionName)"
```

**Which database? (exam favourite, short version)**

| Need | Pick |
|---|---|
| Regular relational DB (MySQL, PostgreSQL, SQL Server), one region, up to tens of TB | **Cloud SQL** |
| PostgreSQL with high performance and analytics | **AlloyDB** |
| Relational, **global**, horizontal scale, strong consistency, 99.999% | **Spanner** |
| Document DB, mobile and web, serverless | **Firestore** |
| Huge time-series or IoT, wide-column, single-digit-ms latency | **Bigtable** |
| Analytics / data warehouse, SQL over TB–PB | **BigQuery** (Day 9) |
| In-memory cache | **Memorystore** (Redis/Valkey/Memcached) |

---

## Step 10 – Teardown (everything created today)

```powershell
gcloud sql instances delete $SQL --quiet                        # deletes its databases, users, and normal backups
gcloud secrets delete fruit-db-pass --quiet                     # deletes all versions
gcloud storage rm --recursive "gs://$B"                         # the .sql file + bucket (the SQL SA's binding goes with it)
```
If the delete says **deletion protection** is on: `gcloud sql instances patch $SQL --no-deletion-protection`, then delete again.

Check that nothing is left:
```powershell
gcloud sql instances list                                       # must be empty
gcloud sql backups list --instance=- 2>&1                        # must be empty (a "final backup" kept after deletion would show here)
gcloud secrets list                                             # must be empty
gcloud storage buckets list --format="value(name)"              # must be empty
```
- If `backups list` shows a backup from your deleted instance (newer Cloud SQL can **retain** backups after deletion), delete it with `gcloud sql backups delete <ID> --quiet`. If `--instance=-` isn't accepted by your gcloud version, check **Cloud SQL → Backups** in the console instead.
- **`private/fruit-db-pass.txt`:** the password is useless once the instance is gone. Keep it or delete it; Day 8 generates a new one either way. It's git-ignored, so it never reaches GitHub.
- **Kept on purpose:** the `sqladmin` and `secretmanager` APIs (free), `sql/inventory-mysql.sql` (needed again on Day 8), this note. Commit and tag `v-07` (after committing Day 6 as `v-06`).
- Then run `bash scripts/ace-leftovers.sh fn-fruits` (Git Bash or Cloud Shell). It must print `CLEAN`.

## Checkpoint (answer without notes)

1. Which two things are billed while a Cloud SQL instance is **stopped**? What's the only way to stop all charges?
2. HA vs read replica: which one is synchronous, which one is for reads, and which one fails over automatically?
3. The import fails with "not authorized". Which identity needs which role on what?
4. What's the difference between IAM roles on Cloud SQL and MySQL users?
5. How do you restore a single deleted row without overwriting the live instance?
6. What does PITR need to be turned on, and what does a PITR restore create?
7. Name four ways an app can connect to Cloud SQL. Which one avoids any public IP?
8. How do you rotate a password stored in Secret Manager, and which role does an app need to read it?

## My log (fill in)

- Date / time spent:
- Instance name used (`$SQL`):
- Steps done:
- Output worth remembering:
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
