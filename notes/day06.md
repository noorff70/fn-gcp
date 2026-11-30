# Day 6 – Cloud Storage and an event-driven Cloud Run function (Week 3, exam §3.3, §4.4, §5.2)

**Goal:**
- Create the bucket **`fn-fruits-uploads`** with **uniform bucket-level access**, **public access prevention**, **object versioning** and a **lifecycle policy** (→ Nearline after 30 days, delete after 365 days, remove old versions after 7 days).
- Practise **versions**: overwrite, delete, and restore an object from an older generation.
- Create a **signed URL** by **impersonating** a service account. No key file is involved.
- Deploy a **Cloud Run function** (2nd gen) that **Eventarc** triggers on `google.cloud.storage.object.v1.finalized`. It logs the rows of an uploaded `fruits.csv`.
- **Delete everything** at the end. That finishes Week 3.

**What it costs (rough, check current pricing):**
- Cloud Storage: 5 GB of Standard storage a month is free in US regions. Today's files are a few KB.
- The function runs on Cloud Run, so it uses the same free tier as Day 5. Its build uses Cloud Build free minutes, and its image goes into an auto-created Artifact Registry repo, `gcf-artifacts`, which is **deleted in Step 9**.
- Eventarc for Cloud Storage uses a Pub/Sub topic, which falls inside the Pub/Sub free tier.
- Expect **close to 0** for the day.

> Public repo: never write a **signed URL** or a token in this file. Each one is a secret until it expires.
> PowerShell from `D:\dev\gcp`. Quote arguments that contain commas.

## Starting point (checked 2026-11-26)

| Item | State |
|---|---|
| gcloud | `ace` config (same account as Day 5), project `fn-fruits`, `us-central1` |
| Git | `master` at `e1c30f1` (`GCP- Day 05`), tagged `v-05`, working tree clean before today's new files |
| APIs | `run`, `cloudbuild`, `artifactregistry`, `pubsub`, `storage`, `iam`, `iamcredentials`, `logging` are **enabled**. **`cloudfunctions` and `eventarc` are not** (Step 0). |
| `fn-fruits` | Clean: 0 buckets, 0 Artifact Registry repos, 0 Cloud Run services. The only service account is the Compute Engine default one, `904127384278-compute@...`. |
| New files (made for today) | `gcs/fruits.csv`, `gcs/lifecycle.json`, `loader/main.py`, `loader/requirements.txt` |
| Ledger | Day 6 rows are already in [`resources.md`](resources.md), unticked. Tick each one after its delete command succeeds. |

## How the pieces connect

```
 your PC ── gcloud storage cp fruits.csv ──► bucket gs://fn-fruits-uploads (us-central1, UBLA, versioning, lifecycle)
                                                │  object finalized
                                                ▼
                       Cloud Storage service agent ── publishes ──► Pub/Sub topic (made by Eventarc)
                                                                         │
                                       Eventarc trigger (runs as fruit-loader-sa) ── pushes CloudEvent ──►
                                                                         ▼
                       Cloud Run function fruit-loader (us-central1, runs as fruit-loader-sa)
                         └─ reads the object (storage.objectViewer on the bucket) and prints each row → Cloud Logging

 Signed URL:  you ── impersonate fruit-run-sa (Token Creator) ── signBlob ──► URL valid for 10 min
              anyone with the URL ──► GET object (works because fruit-run-sa has objectViewer on the bucket)
```

## Who does what (identities, roles, resources)

**Identities used today:**
- **You** (`$ME`, Owner on `fn-fruits`): a person.
- **`fruit-run-sa`, `fruit-loader-sa`:** service accounts you create.
- **Compute default SA** (`PNUM-compute@developer...`, Editor): made by Google and used by default.
- **Service agents** (`service-PNUM@gs-project-accounts...` for Cloud Storage, `service-PNUM@gcp-sa-eventarc...` for Eventarc): Google-managed. You grant them roles, but never create or delete them.

| Step | Who | Role | On which resource | What it does |
|---|---|---|---|---|
| 0 | You | Owner | project `fn-fruits` | Enable the `cloudfunctions` and `eventarc` APIs |
| 0 | Eventarc service agent | `eventarc.serviceAgent` (granted automatically) | project | Later checks the bucket and creates the Pub/Sub topic for triggers |
| 1–3 | You | Owner | bucket `fn-fruits-uploads` | Create the bucket, set versioning and lifecycle, upload, delete and restore objects |
| 4 | You | Owner | project | Create `fruit-run-sa` and add the two bindings below |
| 4 | `fruit-run-sa` | `storage.objectViewer` | **bucket** only | Can read objects, which is what the signed URL allows |
| 4 | You | `iam.serviceAccountTokenCreator` | **SA** `fruit-run-sa` only | Can sign **as** `fruit-run-sa` (impersonation). Owner doesn't include this. |
| 4 | Anyone with the URL | none (it carries `fruit-run-sa`'s signature) | object `fruits.csv` | GET for 10 minutes |
| 5 | `fruit-loader-sa` | `storage.objectViewer` | **bucket** only | Function code can read the uploaded CSV (runtime identity) |
| 5 | `fruit-loader-sa` | `eventarc.eventReceiver` | project | Can receive events (trigger identity) |
| 5 | Cloud Storage service agent | `pubsub.publisher` | project | Publishes "object finalized" events to Pub/Sub |
| 6 | You | Owner (includes `iam.serviceAccountUser`) | project, SA `fruit-loader-sa` | Deploy the function and attach `fruit-loader-sa` to it |
| 6 | Compute default SA | Editor | project | Cloud Build builds the function image and pushes it to `gcf-artifacts` |
| 6 | `fruit-loader-sa` | `run.invoker` | **function** `fruit-loader` only | Eventarc may call the function |
| 7 | You | Owner | bucket | Upload `fruits.csv`, which starts the chain below |
| 7 | Cloud Storage service agent | `pubsub.publisher` | Eventarc topic | Publishes the upload event |
| 7 | Eventarc, acting as `fruit-loader-sa` | `eventReceiver` + `run.invoker` | function | Pushes the CloudEvent to the function |
| 7 | Function, running as `fruit-loader-sa` | `storage.objectViewer` | bucket | Reads the CSV. Cloud Run sends stdout to Cloud Logging (no role needed). |
| 9 | You | Owner | everything above | Delete the function, repo, buckets, bindings and both SAs. Service agents and the default SAs (compute, App Engine) stay. |

**Event flow, step by step (Step 7).** The **upload** starts the event; the function only receives it.
```
1. You upload fruits.csv to the bucket
        │
2. Cloud Storage notices "object finalized" and creates a CloudEvent describing it
        │   (published to a Pub/Sub topic by the Cloud Storage service agent → needs pubsub.publisher)
        ▼
3. Eventarc picks up the event and sends an HTTPS POST to the fruit-loader Cloud Run URL
        │   authenticating AS fruit-loader-sa  (needs eventarc.eventReceiver + run.invoker)
        ▼
4. Cloud Run starts an instance if none is running, and calls on_upload(cloud_event)
        │   your code now runs AS fruit-loader-sa  (needs storage.objectViewer on the bucket)
        ▼
5. The code reads the CSV named in the event and prints the rows to Cloud Logging
```
Remember it as: **Cloud Storage produces the event → Eventarc delivers it → the function consumes it.** `fruit-loader-sa` is the identity on the delivering and consuming side.

**Terms in the table:**
- **The function** = `fruit-loader`: your Python code in [`loader/main.py`](../loader/main.py), specifically `on_upload(cloud_event)`. Deploying it builds a container image and runs it as a **Cloud Run service** named `fruit-loader` (it shows up in `gcloud run services list`). It has no work to do until an event arrives. It runs as `fruit-loader-sa`.
- **CloudEvent** = a small standard message (the open CloudEvents format) describing *what happened*, not the file itself. For an upload it carries:
  - `id`
  - `type` = `google.cloud.storage.object.v1.finalized`
  - `source` (the bucket)
  - `data`: `bucket`, `name`, `generation`, size, content type, and so on

  The function reads `cloud_event.data["name"]` to know which object to download.
- **"Pushes the CloudEvent to the function"** = Eventarc sends an **HTTPS POST** to the function's Cloud Run URL, with the CloudEvent in the request. It authenticates with an identity token for `fruit-loader-sa`, which is why that SA needs `run.invoker`. A `2xx` response means "handled". Without `--retry`, a failed event isn't redelivered.

**Rule of thumb:** every grant goes on the **smallest resource** that works: a bucket, one SA, or one function. Only the two event roles (`eventReceiver`, `pubsub.publisher`) are project-level, because that's where Eventarc and Pub/Sub check them.

---

## Step 0 – Variables and APIs

```powershell
$B    = "fn-fruits-uploads"									#Bucket name
$ME   = gcloud config get-value account						#user name
$PNUM = gcloud projects describe fn-fruits --format="value(projectNumber)"
$PNUM                                                   # 904127384278
gcloud services enable cloudfunctions.googleapis.com eventarc.googleapis.com
gcloud functions runtimes list --region=us-central1 --filter="name~python" --format="table(name,stage)"
```
- Choose the newest **GA** Python runtime from the list (for example `python313`) and use it in Step 6.
- Enabling an API is free, so it doesn't get a ledger row. The APIs stay enabled.
- Enabling Eventarc creates its **service agent** (`service-PNUM@gcp-sa-eventarc.iam.gserviceaccount.com`). It can take a few minutes before it's ready, which is the reason this happens first.

## Step 1 – Create the bucket

Ledger row: bucket. Then:
```powershell
gcloud storage buckets create "gs://$B" --location=us-central1 --default-storage-class=STANDARD --uniform-bucket-level-access --public-access-prevention "--labels=course=ace,week=3"
gcloud storage buckets describe "gs://$B" --format="yaml(name,location,location_type,default_storage_class,uniform_bucket_level_access,public_access_prevention,labels)"
```
Exam facts:
- **Bucket names are global** across all of Google Cloud. If the name is taken, the create fails, and you have to pick another.
- **Location types:**
  - **region** (lowest latency to compute in that region, cheapest)
  - **dual-region**
  - **multi-region** (`US`, `EU`, `ASIA`: highest availability, geo-redundant)
  - The location **can't be changed** after creation. To move, copy into a new bucket.
- **Storage classes** and their **minimum storage durations:**
  - **Standard:** none
  - **Nearline:** 30 days
  - **Coldline:** 90 days
  - **Archive:** 365 days
  - Colder classes have lower storage prices but **retrieval fees**. Deleting before the minimum is billed as if the object stayed. Every class has the same millisecond access time, so there's no "restore" wait (unlike AWS Glacier).
- **Uniform bucket-level access (UBLA)** turns off per-object ACLs, so only IAM applies. It's the recommended setting. It can be turned off again only within 90 days.
- **Public access prevention** blocks `allUsers` / `allAuthenticatedUsers` even if someone grants them later.

## Step 2 – Versioning and lifecycle rules

Look at [`gcs/lifecycle.json`](../gcs/lifecycle.json) first. It has three rules:

| Rule | Condition | Action |
|---|---|---|
| 1 | age ≥ 30 days **and** class is STANDARD | change class to **NEARLINE** |
| 2 | age ≥ 365 days | **Delete** |
| 3 | object is a noncurrent version for ≥ 7 days | **Delete** (keeps versioning from growing forever) |

```powershell
gcloud storage buckets update "gs://$B" --versioning --lifecycle-file=gcs\lifecycle.json
gcloud storage buckets describe "gs://$B" --format="yaml(versioning_enabled,lifecycle_config)"
```
Exam facts:
- Lifecycle actions run **in the background**. A change can take up to **24 hours** to show.
- `SetStorageClass` can only move objects to a **colder** class, e.g. Standard → Nearline → Coldline → Archive.
- With versioning on, **Delete** on a live object makes it **noncurrent** instead of erasing it. The 7-day rule deletes it for good later.
- Conditions in one rule are **AND**ed. Separate rules act independently, which works like OR.
- **Autoclass** is the managed alternative, where Google moves each object by its access pattern. It can't be combined with `SetStorageClass` rules.
- **Retention policy / bucket lock** is the opposite of lifecycle: objects **can't** be deleted before an age (compliance). Locking it is **irreversible**.

## Step 3 – Versions: overwrite, delete, restore

No function exists yet, so these uploads don't trigger anything.
```powershell
gcloud storage cp gcs\fruits.csv "gs://$B/fruits.csv"
gcloud storage cp gcs\fruits.csv "gs://$B/fruits.csv"            # same file again: a NEW generation
gcloud storage ls --all-versions "gs://$B/fruits.csv"              # two lines: fruits.csv#<generation>
gcloud storage rm "gs://$B/fruits.csv"                             # removes the live version only
gcloud storage ls "gs://$B"                                        # empty: no live object
gcloud storage ls --all-versions "gs://$B"                         # both versions still there, now noncurrent
```
Restore by copying the newest generation back over the name. Copy the `#<number>` from the listing:
```powershell
$GEN = "<paste the larger generation number>"
gcloud storage cp "gs://$B/fruits.csv#$GEN" "gs://$B/fruits.csv"
gcloud storage ls -l "gs://$B"                                     # fruits.csv is live again
```
Exam facts:
- Each version has a **generation** number. Its **metageneration** goes up when its metadata changes.
- Noncurrent versions are **billed** like normal objects. That's why rule 3 exists.
- **Soft delete** (default 7 days, bucket setting) is a separate safety net. It also keeps deleted objects restorable, even with versioning off.

## Step 4 – Signed URL with impersonation (no key file)

Ledger rows: SA `fruit-run-sa`, its bucket binding, and your Token Creator binding. Then:
```powershell
gcloud iam service-accounts create fruit-run-sa --display-name="Fruit Cloud Run SA"
$SA = "fruit-run-sa@fn-fruits.iam.gserviceaccount.com"
gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$SA" --role=roles/storage.objectViewer
gcloud iam service-accounts add-iam-policy-binding $SA --member="user:$ME" --role=roles/iam.serviceAccountTokenCreator
```
Wait about a minute, because IAM changes take time to spread. Then sign without printing the URL:
```powershell
$SIGNED = gcloud storage sign-url "gs://$B/fruits.csv" --duration=10m --region=us-central1 --impersonate-service-account=$SA --format="value(signed_url)"
Invoke-RestMethod $SIGNED                                    # the CSV: works for anyone holding the URL (Invoke-WebRequest .Content would print text/csv as raw byte numbers in PS 5.1)
try { Invoke-WebRequest "https://storage.googleapis.com/$B/fruits.csv" -UseBasicParsing } catch { $_.Exception.Message }   # 403: the bucket isn't public
Remove-Variable SIGNED
```
- **Gotcha (seen 2026-11-26):** without `--region`, gcloud first looks up the bucket's region **as `fruit-run-sa`** (impersonation applies to every API call). That needs `storage.buckets.get`, which `roles/storage.objectViewer` doesn't include, so it fails with "Failed to auto-detect the region". Passing `--region=us-central1` skips the lookup, so the SA keeps only the role it needs.
- If signing fails with `iam.serviceAccounts.signBlob` **permission denied**, the Token Creator binding hasn't spread yet. Wait a minute and retry.
- Why the SA needs `objectViewer`: the URL acts **as `fruit-run-sa`**. Your signature proves it, but GCS still checks the SA's own access to the object.
- **Owner doesn't include Token Creator.** Impersonating an SA needs it explicitly, even for a project owner.

Exam facts:
- A V4 signed URL lasts **at most 7 days**. Anyone with the URL can use it until then, and you can't revoke it early except by removing the SA's access or deleting the SA.
- The no-key way is **impersonation** (`iam.serviceAccounts.signBlob` through the IAM Credentials API). Key files (`gcloud iam service-accounts keys create`) are the exam's "avoid this" answer.
- Other ways to share an object: IAM on the bucket (`roles/storage.objectViewer` for a user or group), or making the bucket public (`allUsers`). Public access prevention blocks the second one here.

## Step 5 – Service account and IAM for the function

Ledger rows: SA `fruit-loader-sa`, its bindings, and the Cloud Storage service agent binding. Then:
```powershell
gcloud iam service-accounts create fruit-loader-sa --display-name="Fruit loader function SA"
$LSA = "fruit-loader-sa@fn-fruits.iam.gserviceaccount.com"

# runtime: read objects in this bucket only
gcloud storage buckets add-iam-policy-binding "gs://$B" --member="serviceAccount:$LSA" --role=roles/storage.objectViewer

# trigger: receive events from Eventarc
gcloud projects add-iam-policy-binding fn-fruits --member="serviceAccount:$LSA" --role=roles/eventarc.eventReceiver --condition=None

# Cloud Storage must be allowed to publish its events to Pub/Sub
gcloud storage service-agent --project=fn-fruits                  # shows (and if needed creates) the Cloud Storage service agent
$GCS_SA = "service-$PNUM@gs-project-accounts.iam.gserviceaccount.com"
$GCS_SA.Length                                                    # 64; don't assign the gcloud output directly (seen 2026-11-26: it returned 2 lines, so the variable became an array and IAM said "does not exist")
gcloud projects add-iam-policy-binding fn-fruits --member="serviceAccount:$GCS_SA" --role=roles/pubsub.publisher --condition=None
```
Exam facts:
- A function has **two identities**:
  - the **runtime SA** (`--service-account`), which the code runs as
  - the **trigger SA** (`--trigger-service-account`), which Eventarc uses to call the function
  - If you leave either out, gcloud uses the **Compute Engine default SA (Editor)**, the same trap as Day 5.
- The trigger SA needs `roles/eventarc.eventReceiver` and `roles/run.invoker` on the function (granted in Step 6).
- **Google-managed service agents** (`service-PNUM@gs-project-accounts...`, `...@gcp-sa-eventarc...`) are Google's identities acting in your project. You grant them roles, but you don't create or delete them.

## Step 6 – Look at the code, then deploy the function

Read [`loader/main.py`](../loader/main.py):
- `@functions_framework.cloud_event` means the function receives a **CloudEvent**. `cloud_event.data` holds `bucket`, `name` and `generation`.
- It reads exactly the generation that fired the event, skips non-CSV files, and prints each row. `print` goes to Cloud Logging.
- The `storage.Client()` is created **once per instance**, outside the function, so warm instances reuse it.

Ledger rows: function `fruit-loader`, plus what it auto-creates (`gcf-artifacts` repo, `gcf-v2-*` buckets). Then deploy, using the runtime you picked in Step 0. This takes 2–4 minutes:
```powershell
gcloud functions deploy fruit-loader --gen2 --runtime=python313 --region=us-central1 --source=loader --entry-point=on_upload --trigger-location=us-central1 --trigger-event-filters="type=google.cloud.storage.object.v1.finalized" --trigger-event-filters="bucket=$B" --service-account=$LSA --trigger-service-account=$LSA --max-instances=2 --memory=256Mi "--update-labels=course=ace,week=3"
gcloud functions add-invoker-policy-binding fruit-loader --region=us-central1 --member="serviceAccount:$LSA"
```
If the deploy fails with a message about the **Eventarc service agent** or **Pub/Sub permissions**, the Step 0 / Step 5 changes haven't spread yet. Wait 2–3 minutes and run the same deploy command again.

Then look at what it created:
```powershell
gcloud functions describe fruit-loader --region=us-central1 --format="yaml(state,environment,serviceConfig.uri,serviceConfig.serviceAccountEmail,eventTrigger)"
gcloud eventarc triggers list --location=us-central1
gcloud run services list                               # fruit-loader shows up: a 2nd-gen function IS a Cloud Run service
gcloud artifacts repositories list                     # gcf-artifacts (made by the build)
gcloud storage buckets list --format="value(name)"     # gcf-v2-sources-... / gcf-v2-uploads-... next to fn-fruits-uploads
gcloud pubsub topics list --format="value(name)"       # the Eventarc topic for the bucket
```
Write the exact `gcf-v2-*` bucket names into the ledger now.

Exam facts:
- **Cloud Run functions** is the new name for Cloud Functions 2nd gen. `gcloud functions deploy --gen2` and `gcloud run deploy --function` both build your source with **Cloud Build** (buildpacks) and run it on **Cloud Run**.
- `--trigger-bucket=NAME` is a shortcut for the same `finalized` filter. Other Cloud Storage event types: `...object.v1.deleted`, `...archived` (versioning), `...metadataUpdated`.
- The **trigger location must match the bucket's location** (here `us-central1`).
- Event-driven vs HTTP: `--trigger-http` gives the function a URL instead of an Eventarc trigger.

## Step 7 – Test: upload and read the logs

```powershell
gcloud storage cp gcs\fruits.csv "gs://$B/fruits.csv"        # overwrite = new generation = finalized event
gcloud storage cp gcs\lifecycle.json "gs://$B/lifecycle.json" # not a .csv: should log "skip"
```
Wait 30–60 seconds, then:
```powershell
gcloud functions logs read fruit-loader --region=us-central1 --limit=30
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=fruit-loader AND textPayload:row" --limit=10 --format="value(timestamp,textPayload)"
```
Expect `fruits.csv: 5 rows`, five `row: {...}` lines, and `skip: lifecycle.json ...`.

In the console:
- **Cloud Storage → fn-fruits-uploads:** look at the **Lifecycle**, **Protection** (versioning, soft delete) and **Permissions** tabs.
- **Cloud Run functions → fruit-loader:** look at the **Trigger**, **Logs** and **Metrics** tabs.

Exam facts:
- Delivery is **at least once**, so a function can get the same event twice. Real loaders must be **idempotent**, e.g. keyed on `bucket/name#generation`.
- Retries: `--retry` makes Eventarc redeliver after the function fails, for up to 24 h. It's off by default.

## Step 8 – (Optional, 5 min) Storage class of one object

```powershell
gcloud storage objects update "gs://$B/fruits.csv" --storage-class=NEARLINE
gcloud storage ls -L "gs://$B/fruits.csv" | Select-String "Storage class"
```
This rewrites the object as a new generation, so it fires a `finalized` event and the function logs the rows again. It's the "change class manually" counterpart to lifecycle rule 1. Deleting it today triggers Nearline's 30-day early-deletion charge, but on a few KB that rounds to zero.

---

## Step 9 – Teardown (everything created today)

Order: the function first (it uses the trigger, topic and SA), then storage, then IAM, then the SAs.
```powershell
gcloud functions delete fruit-loader --gen2 --region=us-central1 --quiet          # also deletes its Eventarc trigger
gcloud artifacts repositories delete gcf-artifacts --location=us-central1 --quiet   # function images
gcloud storage rm --recursive --all-versions "gs://$B"                             # all objects, all versions, and the bucket
gcloud storage buckets list --format="value(name)"                                 # copy the gcf-v2-* names
# The two names look like this (PNUM = project number):
#   gcf-v2-sources-PNUM-us-central1
#   gcf-v2-uploads-PNUM.us-central1.cloudfunctions.appspot.com
# In the next two commands, replace <...> INCLUDING the < > with the listed name.
gcloud storage rm --recursive --all-versions "gs://<gcf-v2-sources-...>"
gcloud storage rm --recursive --all-versions "gs://<gcf-v2-uploads-...>"           # only if it exists
gcloud projects remove-iam-policy-binding fn-fruits --member="serviceAccount:$GCS_SA" --role=roles/pubsub.publisher --condition=None
gcloud projects remove-iam-policy-binding fn-fruits --member="serviceAccount:$LSA" --role=roles/eventarc.eventReceiver --condition=None
gcloud iam service-accounts delete $LSA --quiet
gcloud iam service-accounts delete $SA --quiet                                    # also removes your Token Creator binding on it
```
The bucket-level bindings (`objectViewer`) disappear with the bucket.

Check that nothing is left:
```powershell
gcloud functions list
gcloud eventarc triggers list --location=us-central1
gcloud run services list
gcloud artifacts repositories list
gcloud pubsub topics list --format="value(name)"                  # must be empty; delete any eventarc-* topic left behind
gcloud pubsub subscriptions list --format="value(name)"           # must be empty
gcloud storage buckets list --format="value(name)"                # must be empty
gcloud iam service-accounts list --format="value(email)"          # only 904127384278-compute@... must remain
gcloud projects get-iam-policy fn-fruits --flatten="bindings[].members" --filter="bindings.members~fruit-loader OR bindings.members~gs-project-accounts" --format="value(bindings.role)"   # must be empty
```
Then run `bash scripts/ace-leftovers.sh fn-fruits` (Cloud Shell or Git Bash). It must print `CLEAN`.

- **Kept on purpose:** the `cloudfunctions` and `eventarc` APIs (free), and the files `gcs/`, `loader/` and this note. Commit them and tag `v-06`. Week 4 can extend `loader/main.py` to insert the rows into Cloud SQL.
- **Build history** stays in `gcloud builds list`. It can't be deleted and costs nothing.

## Checkpoint (answer without notes)

1. Name the four storage classes with their minimum storage durations. Which one would you use for monthly reports that are rarely read, and why?
2. What does uniform bucket-level access turn off? What does public access prevention stop?
3. With versioning on, what happens when you `rm` a live object? How do you get it back?
4. Write a lifecycle rule (in words) that moves objects to Coldline after 90 days and deletes noncurrent versions after 30 days.
5. How do you create a signed URL without a key file? Which role do *you* need, and which role does the *service account* need?
6. A 2nd-gen function has two service accounts. Which ones, and what does each need?
7. Why must a Cloud Storage–triggered function be idempotent? Which event type fires on upload and on overwrite?
8. What does `gcloud functions deploy --gen2` create behind the scenes that you must clean up?

## My log (fill in)

- Date / time spent:
- Steps done:
- Output worth remembering:
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
