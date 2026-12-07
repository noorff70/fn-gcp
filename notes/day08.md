# Day 8 – Cloud Run + Cloud SQL + Secret Manager (Week 4, exam §3.3, §3.4, §5.2)

**Goal:**
- Fruit on **Cloud Run** reads its data from **Cloud SQL (MySQL)** instead of the SQLite file baked into the image.
- The password is **never in code, the image, an env file or the deploy command**. Cloud Run takes it from **Secret Manager** at runtime.
- The app's identity `fruit-run-sa` gets **only two roles**: `cloudsql.client` and `secretAccessor` on the one secret.
- You write a small **`MySQL...Repository`** next to the SQLite one. An env var `DB_BACKEND` picks which one to use, so local runs and tests still use SQLite.
- **Delete everything** at the end.

**Repetition first:** Steps 1–3 rebuild Day 5 and Day 7 (repo, password, secret, instance, database, user, import) in condensed form. That's the review.

**What it costs (rough):**
- Cloud SQL: about US$0.01/hour plus storage and IP, **billed every hour it exists**.
- Cloud Run, Cloud Build, Artifact Registry and Secret Manager are inside their free tiers.
- Expect **well under US$0.30** for a 3-hour session. **Everything is deleted in Step 9.**

> Public repo: never write the password, a token or a signed URL here. The password lives only in `private/fruit-db-pass.txt` and Secret Manager.
> PowerShell from `D:\dev\gcp`. Variables only exist in the window where you set them (use `$X = "..."`, not `set`).

## Starting point (checked 2026-12-02)

| Item | State |
|---|---|
| gcloud | `ace` config → `md.faizul.noor@gmail.com`, `fn-fruits`, `us-central1` |
| Git | `master` at `dbe7798` (`GCP- Day 07`), tag `v-07`, working tree clean |
| `fn-fruits` | Clean: 0 Cloud SQL instances, Cloud Run services, secrets, buckets, Artifact Registry repos. Service accounts: only the Compute and App Engine defaults. |
| APIs | `sqladmin`, `secretmanager`, `run`, `cloudbuild`, `artifactregistry` are all **enabled** |
| Ledger | All rows ticked except the Day 3 Cloud Shell clone (`~/fn-gcp`, free). Tick it if the clone is gone. |
| App | `fruit/api/*.py` always build `SQLite...Repository(settings.DATABASE_URL)`. Today adds a MySQL option. |

## How the pieces connect

```
 browser ──► https://fruit-....run.app ──► Cloud Run service "fruit" (runs as fruit-run-sa)
                                              │  env: DB_BACKEND=mysql, DB_USER=fruit, DB_NAME=inventory,
                                              │       INSTANCE_CONNECTION_NAME=fn-fruits:us-central1:fruit-sql-1202
                                              │  env DB_PASS  ◄── Secret Manager fruit-db-pass:latest   (secretAccessor on the secret)
                                              │
                                              │  --add-cloudsql-instances → Unix socket /cloudsql/fn-fruits:us-central1:fruit-sql-1202
                                              ▼                               (cloudsql.client on the project)
                                    Cloud SQL instance fruit-sql-1202 ── database inventory ── user fruit
```
- `--add-cloudsql-instances` makes Cloud Run run the **Cloud SQL Auth Proxy for you**, inside the platform. The app just opens a **Unix socket** file. There's no IP, no TLS setup, and no proxy in your image.
- The proxy authenticates **as the service's SA**, which is why `fruit-run-sa` needs `roles/cloudsql.client`.

## Who does what

| Step | Who | Role | On which resource | What it does |
|---|---|---|---|---|
| 1–3 | You | Owner | project | Recreate the repo, instance, secret, database, user and import |
| 3 | Instance SA (`p…@gcp-sa-cloud-sql…`) | `storage.objectViewer` | bucket `fn-fruits-sql` | Reads the `.sql` file for the import |
| 5 | `fruit-run-sa` | `cloudsql.client` | **project** (the role only exists at project level) | Connect to Cloud SQL instances through the proxy or socket |
| 5 | `fruit-run-sa` | `secretmanager.secretAccessor` | **secret** `fruit-db-pass` only | Read the password, nothing else |
| 6 | You | Owner (includes `iam.serviceAccountUser`) | SA `fruit-run-sa` | Deploy a service that runs as that SA |
| 6 | Cloud Run | n/a | n/a | At each instance start, reads `fruit-db-pass:latest` as `fruit-run-sa` and puts it in `DB_PASS` |

---

## Step 0 – Variables
$IMG = the full Artifact Registry path for a Docker container image in Google Cloud Platform (GCP)- GCP region + Artifact Registry domain + GCP Project ID + Artifact Registry repository + name of the container image.
$CONN = project id + location + db instance name
```powershell
$SQL  = "fruit-sql-$(Get-Date -Format MMdd)"        # e.g. fruit-sql-1202 (Day 7's name is still reserved)
$B    = "fn-fruits-sql"
$IMG  = "us-central1-docker.pkg.dev/fn-fruits/fruit-repo/fruit"
$SA   = "fruit-run-sa@fn-fruits.iam.gserviceaccount.com"
$CONN = "fn-fruits:us-central1:$SQL"
$SQL; $CONN
```
Using a second PowerShell window? Set all five there too, with **the same date**.

## Step 1 – Start the instance first (takes 5–10 min)

Write the ledger rows first (instance, secret, bucket, repo, SA, image), then generate the password and start the instance:
```powershell
$bytes = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes); $pw = ([Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', '').Substring(0, 24); [IO.File]::WriteAllText("$PWD\private\fruit-db-pass.txt", $pw, (New-Object Text.UTF8Encoding $false)); Remove-Variable pw, bytes
gcloud sql instances create $SQL --database-version=MYSQL_8_0 --edition=ENTERPRISE --tier=db-f1-micro --region=us-central1 --availability-type=ZONAL --storage-type=SSD --storage-size=10GB --no-storage-auto-increase --no-backup
```
**While it's being created**, in a second window (variables set): the secret, the Artifact Registry repo, and the service account.
```powershell
gcloud secrets create fruit-db-pass --replication-policy=automatic --data-file=private\fruit-db-pass.txt "--labels=course=ace,week=4"
gcloud artifacts repositories create fruit-repo --repository-format=docker --location=us-central1 "--labels=course=ace,week=4"
gcloud iam service-accounts create fruit-run-sa --display-name="Fruit Cloud Run SA"
```
Then go on with **Step 4 (the code)** while you wait. It doesn't need the instance.

## Step 2 – Database and user (when the instance is `RUNNABLE`)

```powershell
gcloud sql instances describe $SQL --format="value(state)"
gcloud sql databases create inventory --instance=$SQL
$pw = Get-Content -Raw private\fruit-db-pass.txt; gcloud sql users create fruit --instance=$SQL --host=% "--password=$pw"; Remove-Variable pw
```
`"--password=$pw"` **in quotes**. Day 7's lesson: without the quotes, gcloud prints the password in its error.

## Step 3 – Import the data

```powershell
gcloud storage buckets create "gs://$B" --location=us-central1 --uniform-bucket-level-access --public-access-prevention "--labels=course=ace,week=4"
gcloud storage cp sql\inventory-mysql.sql "gs://$B/inventory-mysql.sql"
$SQLSA = gcloud sql instances describe $SQL --format="value(serviceAccountEmailAddress)"
gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$SQLSA" --role=roles/storage.objectViewer
gcloud sql import sql $SQL "gs://$B/inventory-mysql.sql" --database=inventory --quiet
```
The bucket is only needed for the import. You can delete it right away (`gcloud storage rm --recursive "gs://$B"`) or in Step 9.

## Step 4 – Code: a MySQL repository next to the SQLite one

You make these changes, and I review them. The SQLite path stays the default, so `pytest` and local runs work as before.

**4a. Add the driver.**
```powershell
python -m pip install PyMySQL
python -m pip freeze | Select-String -Pattern "PyMySQL"
```
Add that exact line (e.g. `PyMySQL==1.1.x`) to `requirements.txt`. Keep the file **UTF-8** (Day 2's lesson); editing it in VS Code is fine.

**4b. `fruit/config/settings.py`: new settings, all with defaults.**
```python
class Settings(BaseSettings):
    DATABASE_URL: str
    ENVIRONMENT: str = "dev"

    # Day 8: which repository to use. "sqlite" (default) or "mysql"
    DB_BACKEND: str = "sqlite"
    DB_USER: str = ""
    DB_PASS: str = ""                      # on Cloud Run this comes from Secret Manager (--set-secrets)
    DB_NAME: str = ""
    INSTANCE_CONNECTION_NAME: str = ""     # set → connect through the Cloud Run socket /cloudsql/<name>
    DB_HOST: str = "127.0.0.1"             # used when INSTANCE_CONNECTION_NAME is empty (e.g. a local Auth Proxy)
    DB_PORT: int = 3306
    ...
```

**4c. New file `fruit/repositories/mysql_db.py`: one place that opens a connection.**
```python
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from fruit.config.settings import settings


@contextmanager
def mysql_cursor():
    """Open a connection, yield a cursor that returns rows as dicts, always close."""
    kwargs = dict(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        database=settings.DB_NAME,
        cursorclass=DictCursor,
        connect_timeout=10,
    )
    if settings.INSTANCE_CONNECTION_NAME:
        # Cloud Run: --add-cloudsql-instances creates this Unix socket
        kwargs["unix_socket"] = f"/cloudsql/{settings.INSTANCE_CONNECTION_NAME}"
    else:
        kwargs["host"] = settings.DB_HOST
        kwargs["port"] = settings.DB_PORT

    conn = pymysql.connect(**kwargs)
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()
```

**4d. New file `fruit/repositories/mysql_fruit_repository.py`.** Same methods as `SQLiteFruitRepository`, so it fits the `FruitRepository` Protocol.
```python
from fruit.models.fruit import Fruit
from fruit.models.fruit_type import FruitType
from fruit.models.fruit_with_type import FruitWithType
from fruit.repositories.mysql_db import mysql_cursor


class MySQLFruitRepository:

    def get_all_fruits(self) -> list[Fruit]:
        with mysql_cursor() as cur:
            cur.execute("SELECT fruit_id, fruit_name FROM fruit ORDER BY fruit_id")
            return [Fruit(fruit_id=r["fruit_id"], fruit_name=r["fruit_name"]) for r in cur.fetchall()]

    def get_fruits_with_types(self) -> list[FruitWithType]:
        with mysql_cursor() as cur:
            cur.execute("""
                SELECT f.fruit_id, f.fruit_name, ft.fruit_type_id, ft.fruit_type_name
                FROM fruit f
                LEFT JOIN fruit_type ft ON f.fruit_id = ft.fruit_id
            """)
            rows = cur.fetchall()

        fruits_map = {}
        for r in rows:
            if r["fruit_id"] not in fruits_map:
                fruits_map[r["fruit_id"]] = FruitWithType(
                    fruit=Fruit(fruit_id=r["fruit_id"], fruit_name=r["fruit_name"]),
                    types=[],
                )
            if r["fruit_type_id"] is not None:
                fruits_map[r["fruit_id"]].types.append(
                    FruitType(fruit_type_id=r["fruit_type_id"], fruit_type_name=r["fruit_type_name"])
                )
        return list(fruits_map.values())
```

**4e. New file `fruit/repositories/mysql_location_repository.py`.**
```python
from fruit.models.location import Location
from fruit.repositories.mysql_db import mysql_cursor


class MySQLLocationRepository:

    def get_all_locations(self) -> list[Location]:
        with mysql_cursor() as cur:
            cur.execute("SELECT location_id, location_name FROM location ORDER BY location_id")
            return [Location(location_id=r["location_id"], location_name=r["location_name"]) for r in cur.fetchall()]
```

**4f. Pick the repository in `fruit/api/fruit_api.py` and `fruit/api/location_api.py`.**
```python
# fruit_api.py
from fruit.repositories.mysql_fruit_repository import MySQLFruitRepository

def get_service():
    if settings.DB_BACKEND == "mysql":
        repo = MySQLFruitRepository()
    else:
        repo = SQLiteFruitRepository(settings.DATABASE_URL)
    return FruitService(repo)
```
```python
# location_api.py
from fruit.repositories.mysql_location_repository import MySQLLocationRepository

def get_service():
    if settings.DB_BACKEND == "mysql":
        repo = MySQLLocationRepository()
    else:
        repo = SQLiteLocationRepository(settings.DATABASE_URL)
    return LocationService(repo)
```
This is the **repository pattern** paying off: the services and the API routes don't change at all. Only the factory (`get_service`) picks another implementation, just like swapping a Spring `@Repository` bean by profile.

**4g. Run the tests and the app locally (still SQLite).**
```powershell
python -m pytest -q
```
Make sure you see 0 failed. Then, optionally, `uvicorn fruit.main:app --port 8080` and open `http://127.0.0.1:8080/fruits`.

## Step 5 – IAM for the app's service account

```powershell
gcloud projects add-iam-policy-binding fn-fruits --member="serviceAccount:$SA" --role=roles/cloudsql.client --condition=None
gcloud secrets add-iam-policy-binding fruit-db-pass --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
gcloud secrets get-iam-policy fruit-db-pass
```
Exam facts:
- `roles/cloudsql.client` grants `cloudsql.instances.connect` (plus `get`). That's enough for the proxy, the connectors and Cloud Run's socket. It does **not** let the SA manage, patch or delete instances.
- `secretAccessor` on **one secret** means a bug in the app can't read your other secrets.

## Step 6 – Build and deploy

Build the image with the new code (tests run first in Cloud Build):
```powershell
gcloud builds submit --config=cloudbuild.yaml --substitutions=_TAG=mysql
```
Deploy:
```powershell
gcloud run deploy fruit --image="${IMG}:mysql" --region=us-central1 --service-account=$SA --allow-unauthenticated --min-instances=0 --max-instances=2 --add-cloudsql-instances=$CONN --set-secrets=DB_PASS=fruit-db-pass:latest "--set-env-vars=DB_BACKEND=mysql,DB_USER=fruit,DB_NAME=inventory,INSTANCE_CONNECTION_NAME=$CONN" "--labels=course=ace,week=4"
$URL = gcloud run services describe fruit --region=us-central1 --format="value(status.url)"
Invoke-RestMethod "$URL/fruits"
Invoke-RestMethod "$URL/fruits-with-types"
Invoke-RestMethod "$URL/locations"
```
Expect Apple and Orange, the types under Apple, and Costco / Food Basic / Freshco, now **from Cloud SQL**.

Check that the password isn't visible in the service's configuration:
```powershell
gcloud run services describe fruit --region=us-central1 --format="yaml(spec.template.spec.containers[0].env)"
```
`DB_PASS` shows a `secretKeyRef` (`name: fruit-db-pass`, `key: latest`), **not the value**.

If the deploy fails:
- **"Permission denied on secret"**: the Step 5 `secretAccessor` binding is missing, or hasn't spread yet. Wait a minute and deploy again.
- **The app returns 500** and the log shows `Access denied` or `Can't connect`: check `cloudsql.client`, the `$CONN` spelling, and that the user's password equals the secret.

## Step 7 – Prove it's live data (Cloud Shell)

Add a fruit directly in MySQL, and see the API return it **without a redeploy** (replace `1202` with your date):
```bash
gcloud config set project fn-fruits
cloud-sql-proxy fn-fruits:us-central1:fruit-sql-1202 --port 3306 &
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
Then, on your PC, `Invoke-RestMethod "$URL/fruits"` should show **Banana**.

With SQLite (Day 5), each Cloud Run instance had its **own copy** of `inventory.db` inside the image, so a write was lost on restart and invisible to other instances. Now every instance shares one database. That's the "why Cloud SQL" answer.

## Step 8 – Logs, and how secret rotation reaches Cloud Run (read + one command)

```powershell
gcloud run services logs read fruit --region=us-central1 --limit=20
```
Exam facts, secrets on Cloud Run:
- `--set-secrets=DB_PASS=fruit-db-pass:latest` as an **env var** is read **once, when an instance starts**. After a rotation (new version plus `users set-password`), running instances keep the old value until they're replaced. A new revision or a restart picks up the new one.
- Mounted as a **file** (`--set-secrets=/secrets/db-pass=fruit-db-pass:latest`), the value is re-read on each file access, so `latest` updates without a restart.
- Pinning a version (`fruit-db-pass:3`) instead of `latest` gives controlled rollouts: you change the deploy to move to a new version.
- A **Cloud Run job** or a VM reads secrets the same way through the client library or `gcloud secrets versions access`.

Exam facts, connections:
- Cloud Run → Cloud SQL **without public IP**: give the instance a **private IP**, and give Cloud Run **Direct VPC egress** or a **Serverless VPC Access connector** into that VPC (Week 5).
- Too many connections? Lower `--max-instances` × `--concurrency`, or use a **connection pool** in the app. `db-f1-micro` allows only a small number of connections.

---

## Step 9 – Teardown (everything created today)

Order: the service (it uses the instance and secret), then the instance, then the rest. Remove the project-level binding **before** deleting the SA.
```powershell
gcloud run services delete fruit --region=us-central1 --quiet
gcloud sql instances delete $SQL --quiet
gcloud secrets delete fruit-db-pass --quiet
gcloud storage rm --recursive "gs://$B"                                    # skip if already deleted in Step 3
gcloud artifacts repositories delete fruit-repo --location=us-central1 --quiet
gcloud projects remove-iam-policy-binding fn-fruits --member="serviceAccount:$SA" --role=roles/cloudsql.client --condition=None
gcloud iam service-accounts delete $SA --quiet
gcloud storage rm --recursive gs://fn-fruits_cloudbuild                    # source uploads from Step 6
```
Check that nothing is left:
```powershell
gcloud run services list
gcloud sql instances list
gcloud sql backups list --instance=- 2>&1
gcloud secrets list
gcloud artifacts repositories list
gcloud storage buckets list --format="value(name)"                         # must be empty
gcloud iam service-accounts list --format="value(email)"                   # only the compute and appspot defaults
gcloud projects get-iam-policy fn-fruits --flatten="bindings[].members" --filter="bindings.members~fruit-run-sa" --format="value(bindings.role)"   # must be empty
```
- If you used `gcloud builds submit --tag` instead of `--config`, also delete the logs bucket (`gs://904127384278-global-cloudbuild-logs`), as on Day 5.
- **Kept on purpose:** the code changes (they're the point of today), `sql/inventory-mysql.sql`, this note. Commit and tag `v-08`. `private/fruit-db-pass.txt` stays git-ignored. It's useless once the instance is gone.
- Then run `bash scripts/ace-leftovers.sh fn-fruits` (Git Bash or Cloud Shell). It must print `CLEAN`.

## Checkpoint (answer without notes)

1. What does `--add-cloudsql-instances` do inside Cloud Run, and what does the app connect to?
2. Which two roles does `fruit-run-sa` need, and on which resource is each one granted?
3. Where does `DB_PASS` come from at runtime? What does `gcloud run services describe` show for it?
4. You rotate the password. When does a Cloud Run instance using an env-var secret see the new value? And a mounted-file secret?
5. Why was SQLite inside the image a problem on Cloud Run, and how does Cloud SQL fix it?
6. How would you connect Cloud Run to a Cloud SQL instance that has **only a private IP**?
7. Why remove the project IAM binding before deleting the service account?

## My log (fill in)

- Date / time spent:
- Instance name used (`$SQL`):
- Steps done:
- Output worth remembering:
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
