# Day 14 – IAM and security in depth (Week 6, exam §5.1, §5.2, §1.1)

**Goal:** give one service account *just enough* access, for *just long enough*, and then prove who did what.
- **Custom role** `fruitReader` with only the permissions needed.
- **Impersonation:** act as a service account with short-lived tokens and **no key file**.
- **Conditional role:** access that expires by itself after 30 minutes.
- **Audit logs:** Admin Activity (always on) and Data Access (you turn it on, then off).
- **Policy Troubleshooter:** find out *why* access is allowed or denied.
- **Delete everything** at the end.

**What it costs (rough):** IAM, custom roles, impersonation and Policy Troubleshooter are free. The bucket holds one tiny file, and the few log entries are far below the free 50 GiB. Expect **US$0.00**. No VM, database or Cloud Run service today.

**Time:** 2 to 2.5 hours, including some waiting for IAM changes to take effect.

> Public repo: **never paste a token or your email address** into a file here. Today's commands use variables, so neither is needed.
> PowerShell from `D:\dev\gcp`. Use **one window** for the whole lesson, because variables only exist in their own window.

## Starting point (checked 2026-12-26)

| Item | State |
|---|---|
| `fn-fruits` | Clean: no buckets, services, VMs, secrets or custom roles. Only the two default service accounts. |
| Log bucket `fruit-logs` | Deleted on Day 13. It can show as `DELETE_REQUESTED` until about 2026-12-27. |
| APIs | `iam`, `iamcredentials`, `logging`, `storage` are enabled. `policytroubleshooter` isn't (Step 7). |
| Data Access audit logs | Off (the default). |
| Your access | You're the project **Owner**. |
| Git | Day 13 is committed, tagged `v-13` and pushed. The comments in `settings.py`, `mysql_db.py`, `startup-fruit.sh` and `day05.md` get committed with this lesson. |

## How the pieces connect

```
 you (Owner)
   │  roles/iam.serviceAccountTokenCreator  ON the service account     (Step 3)
   ▼
 fruit-reader-sa  ◄── you impersonate it: Google gives you a token that expires, no key file
   │  custom role fruitReader  ON the bucket,  only until 30 min from now  (Step 4)
   ▼
 gs://fn-fruits-day14/fruits.csv
   │
   ├──► Admin Activity log:  who changed roles and policies      (always on)
   └──► Data Access log:     who READ the file, and as whom      (you turn it on, Step 2)
```

**The one sentence to remember:** *who* (principal) can do *what* (role = list of permissions) on *which resource*, and optionally *when* (condition).

---

## Step 1 – A bucket, a file and a service account with no access

Ledger rows first (they're already in `resources.md`; add the date). Then:
```powershell
$BUCKET = "gs://fn-fruits-day14"
$SA = "fruit-reader-sa@fn-fruits.iam.gserviceaccount.com"
$ME = "user:" + (gcloud config get-value account)

gcloud storage buckets create $BUCKET --location=us-central1 --uniform-bucket-level-access --public-access-prevention "--labels=course=ace,week=6"
gcloud storage cp gcs\fruits.csv $BUCKET/
gcloud iam service-accounts create fruit-reader-sa --display-name="Day 14 reader (no roles yet)"
```
Exam facts:
- **Uniform bucket-level access** turns off per-object ACLs, so only IAM decides. IAM **conditions** on a bucket need it.
- A service account is both an **identity** (it can hold roles) and a **resource** (others can hold roles *on* it). Today uses both sides.
- A new service account has **no access** at all.

## Step 2 – Turn on Data Access audit logs for Cloud Storage

Do this **before** any reads, because it only records what happens afterwards.

In the console: **IAM & Admin → Audit Logs**. Filter for **Google Cloud Storage**, tick its box, tick **Data Read** in the panel on the right, and click **Save**.

Check it:
```powershell
gcloud projects get-iam-policy fn-fruits --format="yaml(auditConfigs)"
```
Expect `service: storage.googleapis.com` with `logType: DATA_READ`. Notice that the setting lives **inside the project's IAM policy**.

**The four audit logs (very common exam question):**

| Log | Records | On by default? | Kept in / for |
|---|---|---|---|
| **Admin Activity** | Changes to settings or resources (create VM, change IAM) | Always, can't be turned off | `_Required`, 400 days, free |
| **System Event** | Changes made by Google itself (live migration) | Always | `_Required`, 400 days, free |
| **Data Access** | Reads of settings, and reads or writes of user data | **Off**, except BigQuery | `_Default`, 30 days, can cost money |
| **Policy Denied** | Access denied by a security policy (VPC Service Controls) | Always; can be excluded | `_Default`, 30 days |

To read Data Access logs you need `roles/logging.privateLogViewer`. `roles/logging.viewer` isn't enough. (Owner includes both.)

## Step 3 – Impersonate the service account

**3a. Try it before you have permission:**
```powershell
gcloud storage ls $BUCKET --impersonate-service-account=$SA
```
Expect an error that mentions **`iam.serviceAccounts.getAccessToken`**. Even an **Owner** doesn't have this permission: the Owner role leaves it out.

**3b. Give yourself the role, on this one service account only:**
```powershell
gcloud iam service-accounts add-iam-policy-binding $SA --member=$ME --role=roles/iam.serviceAccountTokenCreator
gcloud iam service-accounts get-iam-policy $SA --format="value(bindings.role)"
```

**3c. Wait 2–5 minutes, then try again:**
```powershell
gcloud storage ls $BUCKET --impersonate-service-account=$SA
```
The error is **different** now: a **403** saying `fruit-reader-sa` doesn't have **`storage.objects.list`**. That's progress. You can now *become* the service account, but the service account itself can't do anything. If you still see `getAccessToken`, wait a little longer.

Exam facts:

| Role on a service account | Lets you |
|---|---|
| `roles/iam.serviceAccountTokenCreator` | **Impersonate** it: create short-lived tokens and sign as it |
| `roles/iam.serviceAccountUser` | **Attach** it to a resource, such as a VM or Cloud Run service (`actAs`) |
| `roles/iam.serviceAccountKeyAdmin` | Create and delete its **keys** (avoid) |

Granting either of the first two on the **project** covers **every** service account in it, so grant it on the single account.

## Step 4 – A custom role that expires

**4a. Create the role with only two permissions:**
```powershell
gcloud iam roles create fruitReader --project=fn-fruits --title="Fruit Reader" --stage=GA "--permissions=storage.objects.get,storage.objects.list"
gcloud iam roles describe fruitReader --project=fn-fruits
```

**4b. Grant it on the bucket, for the next 30 minutes only:**
```powershell
$EXP = (Get-Date).ToUniversalTime().AddMinutes(30).ToString("yyyy-MM-ddTHH:mm:ssZ")
$EXP
gcloud storage buckets add-iam-policy-binding $BUCKET --member="serviceAccount:$SA" --role=projects/fn-fruits/roles/fruitReader "--condition=expression=request.time < timestamp('$EXP'),title=day14-temp"
```
- `$EXP` is in **UTC**. Write it down; you need it in Steps 7 and 8.
- The **single quotes** around `$EXP` are on purpose. PowerShell 5.1 would strip inner double quotes. The outer double quotes still fill in `$EXP`.

**4c. Wait 2–5 minutes, then read as the service account:**
```powershell
gcloud storage ls $BUCKET --impersonate-service-account=$SA
gcloud storage cat $BUCKET/fruits.csv --impersonate-service-account=$SA
```
Both work now. A warning that "all API calls will be executed as [fruit-reader-sa...]" is normal.

**4d. Try something it isn't allowed to do:**
```powershell
gcloud storage cp gcs\fruits.csv $BUCKET/copy.csv --impersonate-service-account=$SA
```
Expect a **403** for `storage.objects.create`. That's least privilege working.

**4e. Change the role:** a custom role can be edited, and everyone who has it gets the change.
```powershell
gcloud iam roles update fruitReader --project=fn-fruits --add-permissions=run.services.get
gcloud iam roles describe fruitReader --project=fn-fruits --format="value(includedPermissions)"
```

Exam facts:

| Role type | Example | Use when |
|---|---|---|
| **Basic** | `roles/editor` | Almost never in production: far too broad |
| **Predefined** | `roles/storage.objectViewer` | **First choice.** Google maintains it and adds new permissions. |
| **Custom** | `projects/fn-fruits/roles/fruitReader` | No predefined role is narrow enough. **You** maintain it. |

- A custom role is created in a **project** or an **organisation**, **not in a folder**. A project role works only in that project.
- Not every permission is allowed in custom roles.
- To start from an existing role: `gcloud iam roles copy`.
- Conditions can check the **time**, the **resource** name or type, and more. They **can't** be used with basic roles, or with `allUsers` and `allAuthenticatedUsers`.
- "A contractor needs access until Friday" means an **IAM condition with an expiry time**.

## Step 5 – Short-lived tokens

See that a token exists, **without printing it**:
```powershell
$TOKEN = gcloud auth print-access-token --impersonate-service-account=$SA --lifetime=600s
$TOKEN.Length
(Invoke-RestMethod "https://storage.googleapis.com/storage/v1/b/fn-fruits-day14/o" -Headers @{ Authorization = "Bearer $TOKEN" }).items | Select-Object name,size
Remove-Variable TOKEN
```
The number shows that you got a token. The REST call shows that any program holding it can act as `fruit-reader-sa`, but only for 10 minutes.

Compare that with service account **keys** (this only lists them, don't create one):
```powershell
gcloud iam service-accounts keys list --iam-account=$SA --managed-by=user        # must be empty
```

| | Impersonation / short-lived token | Downloaded JSON key |
|---|---|---|
| Lasts | Minutes; 1 hour by default | Until someone deletes it (unless an expiry is enforced) |
| If it leaks | Useless soon after | An attacker gets in until you notice |
| Who used it | The audit log shows the **real person** | Only the service account |

**Two token types:**

| | Access token | Identity (ID) token |
|---|---|---|
| Used for | Google APIs (Storage, BigQuery...) | Your own services, such as a private Cloud Run URL |
| Says | "I may do these things" | "I am this account, and this is for that audience" |
| Command | `gcloud auth print-access-token` | `gcloud auth print-identity-token` |

**How code should sign in, best choice first (exam favourite):**
1. **On Google Cloud** (VM, Cloud Run, functions): **attach a service account**. No token or key to handle.
2. **On GKE:** **Workload Identity Federation for GKE**.
3. **Outside Google** (AWS, Azure, GitHub Actions): **Workload Identity Federation**.
4. **On your PC:** your own login, or impersonation.
5. **Last resort:** a service account key.

## Step 6 – Audit logs: who did what?

Entries can take a minute or two to show up.

**Admin Activity:** the role, the service account and the policy changes you made today.
```powershell
gcloud logging read "logName:activity AND protoPayload.serviceName=iam.googleapis.com" --limit=10 --freshness=3h --format="table(timestamp,protoPayload.methodName)"
```
Look for `CreateServiceAccount`, `CreateRole`, `UpdateRole` and `SetIAMPolicy`.

**Data Access:** the reads from Step 4.
```powershell
gcloud logging read "logName:data_access AND resource.type=gcs_bucket AND resource.labels.bucket_name=fn-fruits-day14" --limit=10 --freshness=3h --format="table(timestamp,protoPayload.methodName,protoPayload.authenticationInfo.principalEmail)"
```
Look for `storage.objects.get` and `storage.objects.list` by `fruit-reader-sa`.

**Who was really behind it?** Impersonation is recorded in a separate field:
```powershell
gcloud logging read "logName:data_access AND resource.type=gcs_bucket AND protoPayload.authenticationInfo.principalEmail:fruit-reader-sa" --limit=1 --freshness=3h --format="yaml(protoPayload.authenticationInfo)"
```
`serviceAccountDelegationInfo` shows **your own account**. This output contains your email address, so **don't paste it into these notes**.

If the Data Access log is empty, check the Step 2 setting and run the two commands from 4c again.

## Step 7 – Policy Troubleshooter: why is it allowed or denied?

Write the ledger row, then enable the API:
```powershell
gcloud services enable policytroubleshooter.googleapis.com
$RES = "//storage.googleapis.com/projects/_/buckets/fn-fruits-day14"
```
**7a. May the service account write to the bucket?** (No.)
```powershell
gcloud policy-troubleshoot iam $RES --principal-email=$SA --permission=storage.objects.create
```
**7b. May it read, now and after the expiry?**
```powershell
$NOW   = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$LATER = (Get-Date).ToUniversalTime().AddHours(3).ToString("yyyy-MM-ddTHH:mm:ssZ")
gcloud policy-troubleshoot iam $RES --principal-email=$SA --permission=storage.objects.get --request-time=$NOW
gcloud policy-troubleshoot iam $RES --principal-email=$SA --permission=storage.objects.get --request-time=$LATER
```
Look at the overall access result at the top, then find the `fruitReader` binding and its condition. The answer for `$LATER` should be denied. If `$EXP` has already passed, both are denied.

The same tool in the console: **IAM & Admin → Policy Troubleshooter**.

| Question | Tool |
|---|---|
| **Why** does this person (not) have access? | **Policy Troubleshooter** |
| **Who** has access to this resource? | **Policy Analyzer** |
| What would **break** if I change this policy? | **Policy Simulator** |
| Which roles are **too broad**? | **IAM Recommender** (role recommendations) |

## Step 8 – Watch the access expire

After `$EXP` has passed (allow a few extra minutes):
```powershell
(Get-Date).ToUniversalTime().ToString("HH:mm") + " UTC now, expires " + $EXP
gcloud storage cat $BUCKET/fruits.csv --impersonate-service-account=$SA
```
Expect a **403** for `storage.objects.get`. Nobody removed anything: the condition is simply no longer true.

The binding is still in the policy, though. Expired bindings **aren't cleaned up** automatically:
```powershell
gcloud storage buckets get-iam-policy $BUCKET --format="yaml(bindings)"
```

## Step 9 – Read only: controls that need an organisation

`fn-fruits` has no organisation, so you can't try most of these. The exam still asks about them.

| Control | What it does | Example |
|---|---|---|
| **IAM allow policy** | Grants access. Inherited: org → folder → project → resource. A lower level **can't take away** what a higher level grants. | Everything you did today |
| **IAM deny policy** | Blocks permissions. Checked **first**, so deny beats allow. | "Nobody but the security team may delete projects" |
| **Organization Policy** | Limits **how resources may be set up**, whoever does it | "No external IPs on VMs", "Only Canadian regions", "No service account keys" |
| **VPC Service Controls** | A perimeter around Google APIs that stops data leaving | "BigQuery data can't be copied to an outside project" |

**IAM = who can do what. Organization Policy = what is allowed at all.** An Owner is still stopped by an organization policy.

Two more things to know:
- **Give roles to groups, not to individual people.** When someone changes teams, you only change the group.
- `fn-fruits` has two default service accounts with **`roles/editor`**. That's the classic bad default: anything that runs as them can change almost everything. It's why every lesson made its own service account.

---

## Step 10 – Teardown

**1. Turn the audit logs off first**, in the console: **IAM & Admin → Audit Logs → Google Cloud Storage →** untick **Data Read → Save**.

**2. Delete the rest:**
```powershell
gcloud storage rm --recursive $BUCKET
gcloud iam service-accounts remove-iam-policy-binding $SA --member=$ME --role=roles/iam.serviceAccountTokenCreator
gcloud iam service-accounts delete $SA --quiet
gcloud iam roles delete fruitReader --project=fn-fruits
gcloud services disable policytroubleshooter.googleapis.com
```
- Deleting the bucket also deletes its conditional binding.
- In a new window the variables are empty. Set `$BUCKET`, `$SA` and `$ME` again from Step 1 first.

**3. Check that nothing is left:**
```powershell
gcloud storage buckets list --format="value(name)"                          # empty
gcloud iam service-accounts list --format="value(email)"                    # only the two defaults
gcloud iam roles list --project=fn-fruits                                   # 0 items
gcloud projects get-iam-policy fn-fruits --format="yaml(auditConfigs)"      # null
gcloud projects get-iam-policy fn-fruits --flatten="bindings[].members" --filter="bindings.members:fruit-reader-sa" --format="value(bindings.role)"   # empty
```
- With `--show-deleted`, `fruitReader` still appears. A deleted custom role can be restored for **7 days** (`gcloud iam roles undelete`), and its ID can't be reused for **37 days** in total.
- A deleted service account can be restored for **30 days**. A new one with the same name is a **different** account and doesn't get the old roles back.

**4.** Run `bash scripts/ace-leftovers.sh fn-fruits` in Cloud Shell, tick the ledger, and fill in the log below.

**5. Commit everything**, including the comments you've been saving up:
```powershell
git status --short
git add notes/day14.md notes/day05.md notes/resources.md fruit/config/settings.py fruit/repositories/mysql_db.py scripts/startup-fruit.sh
git commit -m "GCP Day 14 - IAM and security"
git tag -a v-14 -m "Day 14"
git push fn-fruit master v-14
```

## Exam summary

| Question | Answer |
|---|---|
| Access until a certain date | **IAM condition** on `request.time` |
| No predefined role is narrow enough | **Custom role** |
| Act as a service account without a key | **Impersonation** with `serviceAccountTokenCreator` |
| Deploy a VM or Cloud Run service that runs as a service account | `serviceAccountUser` on that account |
| GitHub Actions or AWS must call Google APIs | **Workload Identity Federation** |
| Who changed the firewall rule? | **Admin Activity** log |
| Who downloaded the file? | **Data Access** log (turn it on first) |
| A user should have access, but gets 403 | **Policy Troubleshooter** |
| Stop everyone creating VMs with external IPs | **Organization Policy** |
| An auditor needs to see settings, but not change anything | `roles/viewer`, or `roles/iam.securityReviewer` for the policies |
| Same access for 20 developers | A **Google Group** with a predefined role |

## Checkpoint (answer without notes)

1. You're Owner, but `--impersonate-service-account` fails. Which role is missing, and on what do you grant it?
2. What's the difference between `serviceAccountTokenCreator` and `serviceAccountUser`?
3. When do you choose a custom role over a predefined one? Where can you create it, and where can't you?
4. A contractor needs read access to one bucket until Friday 17:00. How do you do it?
5. Which audit logs are always on? Which one do you turn on yourself, and why is it off?
6. A role is granted at folder level. Can you remove that access in one project with an allow policy?
7. Policy Troubleshooter or Policy Analyzer: which one answers "who can delete this bucket?"
8. An app on AWS must read a bucket. What do you use instead of a JSON key?
9. IAM or Organization Policy: which one stops an Owner from creating a VM in Europe?

## After this lesson

This was the last lesson before the exam (Day 12, Terraform, is postponed).
1. Take Google's **official ACE sample questions**. Aim for **80% or more**.
2. For every wrong answer, reread the **Exam summary** and **Checkpoint** of the matching day.
3. Read the exam summary in [day12.md](day12.md), because Terraform can still come up.
4. Optional exercise: a Cloud Build **trigger** on GitHub (see the end of [day05.md](day05.md)).

## My log (fill in)

- Date / time spent:
- How long did the IAM changes take to work?
- Did the read fail after `$EXP`?
- What did Policy Troubleshooter show?
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
