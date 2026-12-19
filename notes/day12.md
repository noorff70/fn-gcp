# Day 12 – Terraform: infrastructure as code (Week 5, exam §3.6)

**Goal:**
- Describe a VPC, a subnet, a firewall rule, an image repository, a service account and a Cloud Run service **in files**, and let **Terraform** create them.
- Practise the cycle: `init` → `fmt` / `validate` → `plan` → `apply` → `destroy`.
- Read a plan: create (`+`), update in place (`~`), replace (`-/+`), destroy (`-`).
- See what **state** is, fix **drift**, **import** something made by hand, and move the state to a **Cloud Storage backend**.
- **Delete everything** at the end. Today that's mostly one command.

**What it costs (rough):** the VPC, subnet, firewall rule and service account are free. Cloud Run scales to zero. The image and the state file are tiny. Expect **under US$0.05**.

> Public repo: no password, token or signed URL here. **Terraform state can contain secrets**, so it's git-ignored.
> PowerShell from `D:\dev\gcp`. Variables only exist in their own window.
> Quote any flag that contains a comma or a dot (`"-out=.terraform/day12.tfplan"`), or PowerShell can split it.

## Starting point (checked 2026-12-19)

| Item | State |
|---|---|
| `fn-fruits` | Clean after Day 11: only the `default` VPC and its 4 rules, the two default SAs, no VMs, disks, IPs, routers or DNS zones. OS Login has no keys. |
| Git | `master` at `f151a46`, with `v-09` and `v-10`. **Day 11 isn't committed** (Step 0). |
| Ledger | The 13 Day 11 rows are unticked. All verified deleted, so tick them. |
| Terraform | **Not installed.** `winget` offers 1.17.3 (Step 1). |
| APIs | Everything needed is enabled: `compute`, `run`, `artifactregistry`, `iam`, `cloudresourcemanager`, `cloudbuild`, `storage`. |
| New files (from me) | `infra/versions.tf`, `variables.tf`, `network.tf`, `app.tf`, `outputs.tf`. Checked against the provider 8.12 docs, but **not run**, because Terraform isn't installed yet. Step 3 validates them. |

## How the pieces connect

```
 infra/*.tf  (desired state, in git)
      │
      ▼
 terraform plan ──compares──► state file (what Terraform created)  ──refresh──► real resources in fn-fruits
      │                        local first, then gs://fn-fruits-tfstate (Step 9)
      ▼
 terraform apply ──Google provider──► Google Cloud APIs
      │
      ├── fruit-tf-vpc ──► fruit-tf-subnet 10.30.0.0/24
      │        └────────► fruit-tf-allow-iap-ssh
      ├── fruit-repo (Artifact Registry) ◄── image pushed by Cloud Build, not by Terraform
      ├── fruit-run-sa
      └── Cloud Run "fruit" + allUsers invoker   (only when deploy_run = true)
```

---

## Step 0 – Finish Day 11 in git

1. Tick the 13 Day 11 rows in `notes/resources.md` and fill in the dates.
2. Fill in the Day 11 log.
3. `git status` also shows `fruit/readme.bk.txt` and `fruit/readme.txt.bak` as **deleted**. If you meant to delete them, add `fruit` below. If not, run `git restore fruit/readme.bk.txt fruit/readme.txt.bak`.
```powershell
git add notes/day11.md notes/resources.md
git status
git commit -m "GCP- Day 11"
git tag -a v-11 -m "Day 11"
git push fn-fruit master v-11
```
`resources.md` already holds the Day 12 rows. That's fine. Leave `infra/` and `day12.md` for today's commit.

## Step 1 – Install Terraform

```powershell
winget install --id Hashicorp.Terraform -e
```
**Close and reopen PowerShell** (the PATH changed), then:
```powershell
cd D:\dev\gcp
terraform version
```
If the install isn't possible, use Cloud Shell. Check there with `terraform version`.

## Step 2 – Let Terraform log in

Terraform doesn't use your `gcloud` login by itself. Give it a short-lived token through an environment variable:
```powershell
$env:GOOGLE_OAUTH_ACCESS_TOKEN = gcloud auth print-access-token
```
- The token lasts about **1 hour** and only exists in this window. On a **401** or "invalid authentication credentials" error, run the line again.
- Don't print it or paste it anywhere.
- The usual alternative is `gcloud auth application-default login`. It writes a long-lived credentials file (**Application Default Credentials**, ADC) to your PC. The token avoids that file.
- In a pipeline, Terraform runs as a **service account**, by impersonation or Workload Identity Federation, never with a downloaded key.

Now keep Cloud Build from uploading the provider (over 100 MB) and the state. Add this line to `.gcloudignore`:
```
infra/
```

## Step 3 – Read the files, then init

| File | Contents |
|---|---|
| `versions.tf` | Terraform and provider versions, the `provider "google"` block, `default_labels` |
| `variables.tf` | Inputs with defaults |
| `network.tf` | VPC, subnet, firewall rule (Day 11 as code) |
| `app.tf` | Repository, service account, Cloud Run service, public access |
| `outputs.tf` | Values printed after `apply` |

```powershell
cd infra
terraform init
terraform fmt -check
terraform validate
```
Expect `Success! The configuration is valid.` **If `validate` reports an error, paste it to me.**

- `init` downloads the provider into `.terraform\` (ignored by git) and writes **`.terraform.lock.hcl`**, which records the exact provider version. **Commit the lock file.**
- `fmt` fixes formatting. `validate` checks syntax and arguments without creating anything.
- Terraform reads **all** `.tf` files in the folder as one configuration. File names and order don't matter. It works out the order from **references**: the subnet mentions `google_compute_network.fruit.id`, so the VPC comes first.

## Step 4 – Plan and apply (without Cloud Run)

Cloud Run needs an image, and the image needs the repository. So the first apply creates everything **except** Cloud Run (`deploy_run` is `false`).

Check that the ledger rows are written, then:
```powershell
terraform plan "-out=.terraform/day12.tfplan"
```
Expect **`Plan: 5 to add, 0 to change, 0 to destroy.`** Read it, then apply exactly that plan:
```powershell
terraform apply .terraform/day12.tfplan
terraform state list
terraform output
```
- Applying a **saved plan** doesn't ask for confirmation, because you already reviewed it. A plain `terraform apply` makes a new plan and asks for `yes`.
- `(known after apply)` means GCP decides the value, for example an ID.

Check with gcloud that they're ordinary resources:
```powershell
gcloud compute networks list
gcloud artifacts repositories list
```

## Step 5 – Build the image, then deploy Cloud Run

```powershell
cd ..
gcloud builds submit --config=cloudbuild.yaml --substitutions=_TAG=v1
cd infra
```
Terraform manages infrastructure. **Building images is the pipeline's job.**

Now switch Cloud Run on with a variables file:
```powershell
Set-Content -Encoding ascii terraform.tfvars 'deploy_run = true'
terraform plan
```
Expect **`2 to add`**: the service and its public access. Then:
```powershell
terraform apply
```
Type `yes`, then:
```powershell
$URL = terraform output -raw service_url
Invoke-RestMethod "$URL/health"
Invoke-RestMethod "$URL/fruits"
```
Expect `version: v1` and the fruit list. (A 403 in the first minute is the IAM delay you saw on Day 5.)

- `terraform.tfvars` is loaded **automatically**. Other files need `-var-file=`. This one has no secret, but `.gitignore` excludes all `*.tfvars` to be safe.
- Why a file and not `"-var=deploy_run=true"`: you'd have to repeat `-var` **every time**. Forget it once and the default `false` applies, so Terraform plans to **destroy** the service.

## Step 6 – Change things, and read the plan symbols

**6a. Update in place (`~`).** Put both lines in `infra\terraform.tfvars`:
```
deploy_run  = true
app_version = "v2"
subnet_cidr = "10.30.0.0/23"
```
```powershell
terraform plan
terraform apply
Invoke-RestMethod "$URL/health"
gcloud run revisions list --service=fruit --region=us-central1
```
Expect **`0 to add, 2 to change, 0 to destroy`**, then `version: v2` and a second revision. The subnet is expanded, as on Day 11.

**6b. Replacement (`-/+`), plan only.** In `network.tf`, change the firewall rule's name to `"fruit-tf-allow-iap-ssh2"`, then:
```powershell
terraform plan
```
Expect **`1 to add, 0 to change, 1 to destroy`** and the words **`forces replacement`**. GCP can't rename a firewall rule, so Terraform would delete it and create a new one. **Don't apply.** Change the name back, then:
```powershell
terraform plan
```
Expect `No changes.`

**Always look for `forces replacement` before you type `yes`.** On a database, it means losing the data. Protections: `deletion_protection` (GCP resources) and `lifecycle { prevent_destroy = true }` (Terraform).

## Step 7 – Drift

Someone changes a resource outside Terraform. Play that person:
```powershell
gcloud compute firewall-rules update fruit-tf-allow-iap-ssh --disabled
terraform plan
```
Terraform reads the real resource, sees the difference (**drift**), and plans `disabled = true -> false`. Put it back:
```powershell
terraform apply
terraform plan
```
Expect `No changes.` at the end.

- **The files win.** If the manual change was right, change the `.tf` file instead.
- `terraform plan -refresh-only` only shows drift and proposes no changes to resources.

## Step 8 – Import something made by hand

Create a service account with gcloud (its ledger row is there):
```powershell
gcloud iam service-accounts create fruit-legacy-sa --display-name="Made by hand"
```
Create `infra\legacy.tf`:
```hcl
import {
  to = google_service_account.legacy
  id = "projects/fn-fruits/serviceAccounts/fruit-legacy-sa@fn-fruits.iam.gserviceaccount.com"
}

resource "google_service_account" "legacy" {
  account_id   = "fruit-legacy-sa"
  display_name = "Made by hand"
}
```
```powershell
terraform plan
terraform apply
terraform state list
```
Expect **`1 to import, 0 to add, 0 to change, 0 to destroy`**. From now on Terraform manages it, so `destroy` deletes it too.

- Import only adds the resource to the **state**. You still need the `resource` block, and it must match the real thing.
- Without an import, Terraform would try to **create** it and fail with **409 already exists**.

## Step 9 – Remote state in Cloud Storage

The state is now in `infra\terraform.tfstate` on your PC. A team needs it shared, locked and versioned:
```powershell
gcloud storage buckets create gs://fn-fruits-tfstate --location=us-central1 --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://fn-fruits-tfstate --versioning
```
Create `infra\backend.tf`:
```hcl
terraform {
  backend "gcs" {
    bucket = "fn-fruits-tfstate"
    prefix = "day12"
  }
}
```
```powershell
terraform init -migrate-state
```
Answer `yes` to copy the state, then:
```powershell
gcloud storage ls --recursive gs://fn-fruits-tfstate
terraform plan
```
Expect `day12/default.tfstate` in the bucket, and `No changes.`

Exam facts, state:
- State maps each block in your files to a real resource. **Lose it, and Terraform no longer knows what it created.**
- The `gcs` backend **locks** the state, so two people can't apply at the same time. **Versioning** on the bucket lets you recover an older state.
- State can hold passwords in **plain text**. Restrict access to the bucket, and never commit state to git.
- The bucket itself is made **outside** this configuration. Otherwise `destroy` would delete the state it's using.

## Step 10 – (Read only) The other IaC tools

| Tool | What it is | Pick it when |
|---|---|---|
| **Terraform** | Declarative HCL files, many clouds, has state | The default answer for IaC on Google Cloud |
| **Infrastructure Manager** | Google-managed service that runs your Terraform and keeps its state | You want Terraform without running it yourself |
| **Config Connector** | GCP resources as **Kubernetes** objects (`kubectl apply`) | The team already runs everything through GKE |
| **Helm** | Package manager for **Kubernetes apps**: a chart (templates) + values | Installing or versioning apps **inside** a cluster |
| **Cloud Foundation Toolkit** | Google's ready-made Terraform modules and blueprints | You want best-practice building blocks |
| **Deployment Manager** | Google's older IaC service | Not for new work: use Terraform |

- **Helm vs Terraform:** Terraform creates the cluster, Helm installs apps in it: `helm install`, `helm upgrade`, `helm rollback`, `helm uninstall`.
- **Module:** a reusable folder of `.tf` files with inputs and outputs. Yours is the **root module**.

---

## Step 11 – Teardown

Refresh the token if it's been about an hour (Step 2). Then, in `infra`:
```powershell
terraform plan -destroy
terraform destroy
```
Expect **8 to destroy** (5 + 2 + the imported SA). Type `yes`. Deleting the repository deletes its image too.

Then what Terraform **didn't** create:
```powershell
gcloud storage rm --recursive --all-versions gs://fn-fruits-tfstate
gcloud storage rm --recursive gs://fn-fruits_cloudbuild
```
**Destroy first, state bucket last.** The other way round, Terraform forgets everything and you delete by hand.

Local clean-up (still in `infra`):
```powershell
Remove-Item backend.tf, legacy.tf, terraform.tfvars
Remove-Item terraform.tfstate* 
Remove-Item -Recurse -Force .terraform
Remove-Item Env:GOOGLE_OAUTH_ACCESS_TOKEN
cd ..
```
`backend.tf` and `legacy.tf` point at things that no longer exist, so the next `init` or `plan` would fail. Keep the five original files and `.terraform.lock.hcl`.

Check that nothing is left:
```powershell
gcloud run services list
gcloud artifacts repositories list
gcloud compute networks list                                # only default
gcloud compute firewall-rules list --format="value(name)"   # only the 4 default-allow-*
gcloud iam service-accounts list --format="value(email)"    # only the 2 defaults
gcloud storage buckets list --format="value(name)"          # empty
```
Then run `bash scripts/ace-leftovers.sh fn-fruits` (it must print `CLEAN`). Tick the ledger, fill in the log, and commit `infra/`, `.gcloudignore` and `notes/` with tag `v-12`. **Before the commit, check that `git status` shows no `tfstate`, `tfvars` or `.terraform/`.**

## Exam summary

| Question | Answer |
|---|---|
| See what will change, without changing it | `terraform plan` |
| First command in a new folder, or after changing provider or backend | `terraform init` |
| `+` / `~` / `-/+` / `-` | Create / update in place / replace / destroy |
| Team shares state safely | **Cloud Storage backend** (locking) + bucket versioning |
| Resource already exists, made by hand | **Import** it, plus a matching `resource` block |
| Someone changed it in the console | **Drift**: `plan` shows it, `apply` puts it back |
| Manage GCP resources with `kubectl` | **Config Connector** |
| Package an app for Kubernetes | **Helm** |
| Google runs Terraform for you | **Infrastructure Manager** |

## Checkpoint (answer without notes)

1. What's the difference between the `.tf` files, the state, and the real resources?
2. A plan says `-/+ ... forces replacement` on a Cloud SQL instance. What happens if you apply?
3. Why shouldn't state be in git? Where should it be, and which two features protect it there?
4. How did Terraform know to create the VPC before the subnet?
5. Which file do you commit, `.terraform.lock.hcl` or `terraform.tfstate`? Why?
6. A colleague opened a firewall port in the console. What does the next `plan` show?
7. `apply` fails with 409 "already exists". What are your two options?
8. Terraform, Helm or Config Connector: which one for (a) a new VPC, (b) an app in GKE, (c) a bucket managed with `kubectl`?

## My log (fill in)

- Date / time spent:
- `validate` result:
- Plan counts in Steps 4, 5, 6a, 6b, 8:
- Drift: what did the plan show?
- Remote state migrated?
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
