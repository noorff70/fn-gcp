# ACE practice – resource ledger

Rule: **write the row (including the delete command) *before* you run the create command.**
Tick "Deleted" only after the delete command succeeded. At the end of every session every row
must be ticked and `bash scripts/ace-leftovers.sh fn-fruits` must print `CLEAN`.

**This file is public (pushed to GitHub).** Never write a password, key, token or signed URL here.
Write `***` or point to the file instead, e.g. `--password="$(cat private/fruit-db-pass.txt)"`.

Kept on purpose until the exam: the project itself, the budget, the `billing_export` dataset.

| Date | Week | Resource (type / name / region) | Created with | Delete with | Deleted |
|---|---|---|---|---|---|
| 2026-11-16 | 1 | Budget `ace-study`, ID `f9c8671c-2547-4aa1-8cd8-d23c86bcb2fa` (15 CAD, alerts at 50%/100%, whole billing account). **Kept until the exam** | `gcloud billing budgets create --billing-account=$BILLING --display-name="ace-study" --budget-amount=15CAD --threshold-rule=percent=0.5 --threshold-rule=percent=1.0 --billing-project=fn-fruits` | `gcloud billing budgets delete f9c8671c-2547-4aa1-8cd8-d23c86bcb2fa --billing-account=$BILLING --billing-project=fn-fruits` | kept |
| 2026-11-16 | 1 | Project `fn-scratch-8998` (practice, labels `course=ace`, `week=1`) | `gcloud projects create fn-scratch-8998 --name="ACE scratch" "--labels=course=ace,week=1"` | `gcloud projects delete fn-scratch-8998 --quiet` | [x] 2026-11-16 (DELETE_REQUESTED, purged after ~30 days) |
| 2026-11-16 | 1 | IAM binding: second account → `roles/viewer` on `fn-fruits` (member in `private/second-member.txt`) | `gcloud projects add-iam-policy-binding fn-fruits --member=$MEMBER --role=roles/viewer --condition=None` | `gcloud projects remove-iam-policy-binding fn-fruits --member=$MEMBER --role=roles/viewer --condition=None` | not created (Day 2 Step 6 skipped) |
| 2026-11-22 | 1 | IAM binding: second account → `roles/run.invoker` on `fn-fruits` | `gcloud projects add-iam-policy-binding fn-fruits --member=$MEMBER --role=roles/run.invoker --condition=None` | `gcloud projects remove-iam-policy-binding fn-fruits --member=$MEMBER --role=roles/run.invoker --condition=None` | not created (Day 2 Step 6 skipped) |
| 2026-11-22 | 1 | Local Docker image `fruit:day2` (PC only, no GCP cost) | `docker build -t fruit:day2 .` | `docker rmi fruit:day2` | [ x] |
| 2026-11-22 | 1 | Local Docker containers `fruit-day2`, `fruit-day2-port` (PC only) | `docker run -d --name fruit-day2 ...` / `--name fruit-day2-port ...` | `docker rm -f fruit-day2 fruit-day2-port` | [x ] |
| 2026-11-22 | 1 | Cloud Shell clone `~/fn-gcp` (free) | `git clone https://github.com/noorff70/fn-gcp.git` | `rm -rf ~/fn-gcp` | [x ] |
| 2026-11-20 | 2 | Firewall rule `allow-fruit-8080` (default VPC, tcp:8080 from my IP → tag `fruit-web`) | `gcloud compute firewall-rules create allow-fruit-8080 ...` | `gcloud compute firewall-rules delete allow-fruit-8080 --quiet` | [x ] |
| 2026-11-22 | 2 | VM `fruit-vm` (e2-micro, us-central1-a) + 10 GB pd-standard boot disk | `gcloud compute instances create fruit-vm ...` | `gcloud compute instances delete fruit-vm --zone=us-central1-a --quiet` (boot disk goes with it) | [x ] |
| 2026-11-22 | 2 | Snapshot `fruit-snap-day3` | `gcloud compute disks snapshot fruit-vm --zone=us-central1-a --snapshot-names=fruit-snap-day3` | `gcloud compute snapshots delete fruit-snap-day3 --quiet` | [x ] |
| 2026-11-22 | 2 | Image `fruit-img-day3` (family `fruit`) | `gcloud compute images create fruit-img-day3 --source-snapshot=fruit-snap-day3 --family=fruit` | `gcloud compute images delete fruit-img-day3 --quiet` | not created (`images delete` said "not found") |
| 2026-11-22 | 2 | OS Login SSH public key on my profile (added by first `gcloud compute ssh`) | `gcloud compute ssh fruit-vm ...` | `gcloud compute os-login ssh-keys remove --key-file="$HOME\.ssh\google_compute_engine.pub"` | [x ] |
| 2026-11-22 | 2 | Cloud Shell clone `~/fn-gcp` (free) | `git clone https://github.com/noorff70/fn-gcp.git ~/fn-gcp` | `rm -rf ~/fn-gcp` | [ ] |
| 2026-11-22 | 2 | Instance template `fruit-tpl` (global) | `gcloud compute instance-templates create fruit-tpl ...` | `gcloud compute instance-templates delete fruit-tpl --quiet` | [ x] |
| 2026-11-22 | 2 | Health check `fruit-hc` (HTTP :8080 /healthz) | `gcloud compute health-checks create http fruit-hc ...` | `gcloud compute health-checks delete fruit-hc --quiet` | [x ] |
| 2026-11-22 | 2 | Firewall rule `allow-fruit-hc` (tcp:8080 from 35.191.0.0/16 + 130.211.0.0/22 → tag `fruit-web`) | `gcloud compute firewall-rules create allow-fruit-hc ...` | `gcloud compute firewall-rules delete allow-fruit-hc --quiet` | [x ] |
| 2026-11-22 | 2 | Regional MIG `fruit-mig` (us-central1, 1–3 × e2-micro, autoscaler, autohealing) + its VMs/disks | `gcloud compute instance-groups managed create fruit-mig --region=us-central1 ...` | `gcloud compute instance-groups managed delete fruit-mig --region=us-central1 --quiet` | [x ] |
| 2026-11-22 | 2 | Backend service `fruit-be` (global, EXTERNAL_MANAGED) | `gcloud compute backend-services create fruit-be --global ...` | `gcloud compute backend-services delete fruit-be --global --quiet` | [x ] |
| 2026-11-22 | 2 | URL map `fruit-map` | `gcloud compute url-maps create fruit-map --default-service=fruit-be` | `gcloud compute url-maps delete fruit-map --quiet` | [ x] |
| 2026-11-22 | 2 | Target HTTP proxy `fruit-proxy` | `gcloud compute target-http-proxies create fruit-proxy --url-map=fruit-map` | `gcloud compute target-http-proxies delete fruit-proxy --quiet` | [x ] |
| 2026-11-22 | 2 | Forwarding rule `fruit-fr` (global, port 80, ephemeral IP) – **billed hourly** | `gcloud compute forwarding-rules create fruit-fr --global ...` | `gcloud compute forwarding-rules delete fruit-fr --global --quiet` | [x ] |
| 2026-11-22 | 2 | Instance template `fruit-tpl-v2` (rolling update) | `gcloud compute instance-templates create fruit-tpl-v2 ...` | `gcloud compute instance-templates delete fruit-tpl-v2 --quiet` | [x] |
| 2026-11-22 | 2 | Spot VM `fruit-spot` (e2-custom-2-4096, us-central1-a) | `gcloud compute instances create fruit-spot --provisioning-model=SPOT ...` | `gcloud compute instances delete fruit-spot --zone=us-central1-a --quiet` | [ x] |
| 2026-11-22 | 2 | OS Login SSH key (re-added by Step 8 `gcloud compute ssh`) | `gcloud compute ssh ...` | `gcloud compute os-login ssh-keys remove --key-file="$HOME\.ssh\google_compute_engine.pub"` | [x ] |
|2026-11-23  | 3 | Artifact Registry repo `fruit-repo` (Docker, us-central1) + images `fruit:v1`, `fruit:v2` | `gcloud artifacts repositories create fruit-repo --repository-format=docker --location=us-central1 ...` | `gcloud artifacts repositories delete fruit-repo --location=us-central1 --quiet` (deletes the images) | [x ] |
|2026-11-23  | 3 | Bucket `gs://fn-fruits_cloudbuild` (made by the first `gcloud builds submit`, holds source uploads) | `gcloud builds submit --tag=...` | `gcloud storage rm --recursive gs://fn-fruits_cloudbuild` | [x ] |
| 2026-11-23 | 3 | Bucket `gs://904127384278-global-cloudbuild-logs` (made by the first `--tag` build, holds build logs) | `gcloud builds submit --tag=...` | `gcloud storage rm --recursive gs://904127384278-global-cloudbuild-logs` | [ x] |
|2026-11-23  | 3 | Service account `fruit-run-sa` (no roles) | `gcloud iam service-accounts create fruit-run-sa ...` | `gcloud iam service-accounts delete fruit-run-sa@fn-fruits.iam.gserviceaccount.com --quiet` | [x ] |
|2026-11-23  | 3 | Cloud Run service `fruit` (us-central1, revisions v1 + v2, max 2 instances) | `gcloud run deploy fruit --image=... --service-account=... ...` | `gcloud run services delete fruit --region=us-central1 --quiet` | [x ] |
|2026-11-23  | 3 | Cloud Run job `fruit-job` (optional Step 8) | `gcloud run jobs create fruit-job ...` | `gcloud run jobs delete fruit-job --region=us-central1 --quiet` | [x ] |
| 2026-11-26 | 3 | Bucket `gs://fn-fruits-uploads` (us-central1, UBLA, public access prevention, versioning, lifecycle) + objects/versions + its bucket IAM bindings | `gcloud storage buckets create gs://fn-fruits-uploads ...` | `gcloud storage rm --recursive --all-versions gs://fn-fruits-uploads` | [x ] |
| 2026-11-26 | 3 | Service account `fruit-run-sa` (objectViewer on the bucket; my account has Token Creator on it, for signed URLs) | `gcloud iam service-accounts create fruit-run-sa ...` | `gcloud iam service-accounts delete fruit-run-sa@fn-fruits.iam.gserviceaccount.com --quiet` | [x ] |
| 2026-11-26 | 3 | Service account `fruit-loader-sa` (function runtime + trigger) | `gcloud iam service-accounts create fruit-loader-sa ...` | `gcloud iam service-accounts delete fruit-loader-sa@fn-fruits.iam.gserviceaccount.com --quiet` | [x ] |
| 2026-11-26 | 3 | IAM binding: `fruit-loader-sa` → `roles/eventarc.eventReceiver` on `fn-fruits` | `gcloud projects add-iam-policy-binding fn-fruits --member=serviceAccount:$LSA --role=roles/eventarc.eventReceiver --condition=None` | `gcloud projects remove-iam-policy-binding fn-fruits --member=serviceAccount:$LSA --role=roles/eventarc.eventReceiver --condition=None` | [x ] |
| 2026-11-26 | 3 | IAM binding: Cloud Storage service agent (`$GCS_SA`) → `roles/pubsub.publisher` on `fn-fruits` | `gcloud projects add-iam-policy-binding fn-fruits --member=serviceAccount:$GCS_SA --role=roles/pubsub.publisher --condition=None` | `gcloud projects remove-iam-policy-binding fn-fruits --member=serviceAccount:$GCS_SA --role=roles/pubsub.publisher --condition=None` | [x ] |
| 2026-11-26 | 3 | Cloud Run function `fruit-loader` (2nd gen, us-central1) + its Eventarc trigger, Pub/Sub topic/subscription and Cloud Run service | `gcloud functions deploy fruit-loader --gen2 ...` | `gcloud functions delete fruit-loader --gen2 --region=us-central1 --quiet` (then check `gcloud pubsub topics list` is empty) | [x ] |
| 2026-11-26 | 3 | Artifact Registry repo `gcf-artifacts` (us-central1, made by the function build) | `gcloud functions deploy ...` | `gcloud artifacts repositories delete gcf-artifacts --location=us-central1 --quiet` | [x ] |
| 2026-11-26 | 3 | Buckets `gs://gcf-v2-sources-904127384278-us-central1` and `gs://gcf-v2-uploads-904127384278.us-central1.cloudfunctions.appspot.com` (made by the first function deploy, even though it failed) | `gcloud functions deploy ...` | `gcloud storage rm --recursive --all-versions gs://gcf-v2-sources-904127384278-us-central1` and `gcloud storage rm --recursive --all-versions gs://gcf-v2-uploads-904127384278.us-central1.cloudfunctions.appspot.com` | [x ] |
| 2026-11-30 | 4 | Cloud SQL instance `fruit-sql-1130` (MySQL 8.0, Enterprise, db-f1-micro, us-central1, 10 GB SSD) + database `inventory`, user `fruit` (password in `private/fruit-db-pass.txt`) and its on-demand backups – **billed hourly** | `gcloud sql instances create $SQL --database-version=MYSQL_8_0 --edition=ENTERPRISE --tier=db-f1-micro ...` | `gcloud sql instances delete $SQL --quiet` (then check `gcloud sql backups list --instance=-` is empty) | [x ] |
|2026-11-30  | 4 | Secret `fruit-db-pass` (Secret Manager, automatic replication, version 1) | `gcloud secrets create fruit-db-pass --data-file=private\fruit-db-pass.txt ...` | `gcloud secrets delete fruit-db-pass --quiet` | [x ] |
|2026-11-30  | 4 | Bucket `gs://fn-fruits-sql` (us-central1) + `inventory-mysql.sql` + binding: instance SA → `storage.objectViewer` on the bucket | `gcloud storage buckets create gs://fn-fruits-sql ...` | `gcloud storage rm --recursive gs://fn-fruits-sql` | [x ] |

## Session log

| Date | Teardown run | ace-leftovers.sh result |
|---|---|---|
| 2026-11-16 (Day 1) | Yes – scratch project deleted; budget kept on purpose | Not run in Cloud Shell. Manual check of `fn-fruits`: no VMs, disks, IPs, buckets or forwarding rules → clean |
