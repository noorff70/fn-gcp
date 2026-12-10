# Day 10 – GKE Autopilot: deploy, scale, roll out, autoscale (Week 5, exam §3.2, §4.2)

**Goal:**
- Run the fruit image on **Google Kubernetes Engine (GKE)**, the third way to run it after a VM/MIG (Week 2) and Cloud Run (Weeks 3–4).
- Create an **Autopilot** cluster, connect `kubectl`, then deploy with a **Deployment** and a **Service** of type `LoadBalancer`.
- Practise the day-2 operations the exam asks about: `kubectl get/describe/logs`, self-healing, **scaling**, a **rolling update**, a **failed rollout and `rollout undo`**, and a **Horizontal Pod Autoscaler (HPA)**.
- (Optional) A small **Standard** zonal cluster to see **node pools**, which Autopilot hides.
- **Delete everything** at the end. A cluster must never stay up overnight.

**What it costs (rough):**
- Cluster management fee US$0.10/hour, **covered by the GKE free tier** (US$74.40 of credit a month per billing account, enough for one Autopilot or zonal cluster).
- Autopilot bills the **pods' resource requests**, not nodes: 2 pods × (0.25 vCPU + 0.5 GiB) ≈ US$0.03/hour, more while the HPA adds pods.
- The `LoadBalancer` Service creates a forwarding rule: about US$0.025/hour.
- Cloud Build and Artifact Registry: inside the free tier.
- Expect **under US$0.40** for the day, including the optional Standard cluster. **Everything is deleted in Step 12** (and Step 13 for the optional cluster).

> Public repo: no password, token or signed URL here. Nothing today needs a secret.
> PowerShell from `D:\dev\gcp`. Variables only exist in their own window.
> Start the cluster early (Step 2). It takes **5–10 minutes**, and so does deleting it.

## Starting point (checked 2026-12-09)

| Item | State |
|---|---|
| Git | `master` at `bdb1693` (`Day 08`), pushed, tag `v-08`. **Day 9 isn't committed:** the 9 Day 9 ledger rows are unticked, the Day 9 log is empty, and `notes/day09.md:123` says `exitexit` (should be `exit`). Do Step 0 first. |
| New files (from me) | `k8s/deployment.yaml`, `k8s/service.yaml`, `k8s/hpa.yaml`. Read them before Step 5. |
| `fn-fruits` | Clean (verified 2026-12-07). Only the `default` VPC (auto mode) and the two default SAs. |
| APIs | **`container.googleapis.com` is NOT enabled** (Step 1 enables it). `compute`, `artifactregistry`, `cloudbuild` are enabled. |
| `kubectl` | Found: Docker Desktop's, client **v1.36.1**. That's fine (see Step 3). |
| `gke-gcloud-auth-plugin` | **Not installed.** `kubectl` needs it to log in to GKE. Step 1 installs it. |
| Node identity | Autopilot nodes run as the Compute default SA `904127384278-compute@...`, which has `roles/editor`, so it can pull from Artifact Registry. (Least-privilege alternative in Step 11.) |
| Quotas (us-central1) | CPUs 200, in-use IPs 8, SSD 500 GB: plenty. |
| Docker Desktop | Not needed today. Cloud Build builds the image. |

## How the pieces connect

```
 you (kubectl) ──get-credentials──► GKE control plane (Google-managed, fruit-gke, us-central1)
                                         │ schedules
                                         ▼
 browser ──► Service "fruit" (LoadBalancer, public IP, port 80)
                 │ selects pods with label app=fruit, port 8080
                 ▼
         Deployment "fruit" ──► ReplicaSet ──► Pod  Pod  (… up to 4 with the HPA)
                                               │ image pulled from Artifact Registry
                                               ▼
                          us-central1-docker.pkg.dev/fn-fruits/fruit-repo/fruit:v1
 Nodes: created, sized and patched by Autopilot. You never pick a machine type.
```

The app uses the **SQLite file inside the image** today (`DB_BACKEND` defaults to `sqlite`). That keeps the lesson on Kubernetes, with no Cloud SQL cost. Each pod has its own copy of the file, which is fine because the app only reads.

---

## Step 0 – Finish Day 9 in git

1. In `notes/resources.md`, tick the 9 Day 9 rows (`[x] 2026-12-07`, verified clean) and fill in the date column. Tick `fruit-sql-1202` too.
2. Fill in the Day 9 log, and fix `exitexit` → `exit` in `notes/day09.md`.
3. Then:
```powershell
git status
git add notes
git commit -m "GCP- Day 09"
git tag -a v-09 -m "Day 09"
git push fn-fruit master
git push fn-fruit v-09
```
Leave `k8s/` and `notes/day10.md` for today's commit.

## Step 1 – Tools and the GKE API

**1a. Install the auth plugin.** The Cloud SDK lives in `Program Files (x86)`, so open **PowerShell as Administrator** for this one command:
```powershell
gcloud components install gke-gcloud-auth-plugin
```
Then, back in your normal window:
```powershell
gke-gcloud-auth-plugin --version
```
If `gcloud components install` refuses (for example "component manager is disabled"), do today's lesson in **Cloud Shell** instead, which already has `kubectl` and the plugin.

Why it's needed: `kubectl` doesn't know Google accounts. Since Kubernetes 1.26, the plugin turns your gcloud login into a short-lived token for every `kubectl` call.

**1b. Enable the API** (takes about a minute):
```powershell
gcloud services enable container.googleapis.com
gcloud services list --enabled --format="value(config.name)" | Select-String container
```

## Step 2 – Start the cluster and build the image (in parallel)

Write the ledger rows first (cluster, repo and image, Cloud Build bucket, Service load balancer). Then, **window 1**:
```powershell
gcloud container clusters create-auto fruit-gke --region=us-central1
```
It takes 5–10 minutes. Meanwhile, **window 2**:
```powershell
gcloud artifacts repositories create fruit-repo --repository-format=docker --location=us-central1 "--labels=course=ace,week=5"
gcloud builds submit --config=cloudbuild.yaml --substitutions=_TAG=v1
gcloud artifacts docker images list us-central1-docker.pkg.dev/fn-fruits/fruit-repo --include-tags
```
Expect `fruit` with tag `v1`. The build runs the tests first, as on Day 8.

Exam facts:
- **Autopilot** is always **regional**: the control plane and nodes are spread over the region's zones. Google manages the nodes, security settings, upgrades and scaling. You pay per pod request.
- **Standard**: you manage **node pools** (machine type, count, autoscaling, upgrades) and pay per node VM. It can be **zonal** (one zone, cheaper, no HA) or **regional** (3 control-plane replicas, nodes in 3 zones).
- **Private cluster** (`--enable-private-nodes`): nodes have no public IPs. They need **Cloud NAT** to reach the internet, and Private Google Access to reach Google APIs. (Day 11 builds NAT.)
- **Release channels** (Rapid / Regular / Stable / Extended) control automatic upgrades. Autopilot is always on a channel (Regular by default).
- No `--network` today means the **`default` VPC**. Day 11 builds a custom VPC, `fruit-vpc`.

## Step 3 – Connect kubectl

When window 1 prints `STATUS: RUNNING`:
```powershell
gcloud container clusters list
gcloud container clusters get-credentials fruit-gke --region=us-central1
kubectl config current-context
kubectl version
kubectl get nodes
kubectl get pods -A
```
- `get-credentials` writes the cluster's endpoint and certificate to `%USERPROFILE%\.kube\config` and makes it the **current context**. It must be `gke_fn-fruits_us-central1_fruit-gke`. If Docker Desktop's Kubernetes is enabled, there can also be a `docker-desktop` context: **always check the context before `apply` or `delete`**.
- `kubectl version`: a client one minor version ahead of the server (e.g. 1.36 vs 1.35) is supported. If it warns about a bigger gap, the commands we use still work.
- `get nodes` may show **no nodes or very few**: Autopilot adds nodes only when pods need them. `get pods -A` shows Google's system pods in `kube-system` and `gke-*` namespaces.

## Step 4 – Read the manifests (no commands)

Open `k8s\deployment.yaml`, `k8s\service.yaml` and `k8s\hpa.yaml`.

| Object | What it does | Key lines |
|---|---|---|
| **Deployment** `fruit` | Keeps N identical pods running and replaces them on updates through a **ReplicaSet** | `replicas: 2`, `selector` = `template.labels` (`app: fruit`), `maxSurge: 1`, `maxUnavailable: 0` |
| Pod template | The container: image, port 8080, env `APP_VERSION=v1` | `resources.requests` 250m CPU / 512Mi (**Autopilot bills these**) |
| Probes | **readiness** on `/healthz`: no traffic until ready. **liveness**: restart the container if it fails | `/healthz` works here. It was only reserved on Cloud Run. |
| **Service** `fruit` | Stable name and IP in front of changing pods | `type: LoadBalancer`, `port: 80` → `targetPort: 8080`, `selector: app: fruit` |
| **HPA** `fruit` | Scales the Deployment between 2 and 4 pods on CPU | `averageUtilization: 50` (of the request) |

Declarative (`kubectl apply -f file`) means the file is the desired state. Imperative (`kubectl create deployment`, `kubectl expose`) is quick but leaves no file. The exam uses both.

## Step 5 – Deploy

```powershell
kubectl apply -f k8s\deployment.yaml
kubectl get deployment,replicaset,pods -l app=fruit
kubectl get pods -l app=fruit -w
```
Press **Ctrl+C** when both pods show `1/1 Running`. On Autopilot, the first pods can stay **`Pending` for 1–2 minutes** while a node is created. That's normal.

```powershell
kubectl describe deployment fruit
$POD = kubectl get pods -l app=fruit -o jsonpath="{.items[0].metadata.name}"
kubectl describe pod $POD
kubectl logs $POD --tail=5
```
- In `describe pod`, read the **Events** at the bottom: `Scheduled` → `Pulling` → `Pulled` → `Created` → `Started`. That's where image or scheduling errors show up.
- Container logs also go to **Cloud Logging** automatically (resource type `k8s_container`).

## Step 6 – Expose with a LoadBalancer Service

```powershell
kubectl apply -f k8s\service.yaml
kubectl get service fruit -w
```
`EXTERNAL-IP` shows `<pending>` for about 1 minute, then an IP. Press Ctrl+C.
```powershell
$IP = kubectl get service fruit -o jsonpath="{.status.loadBalancer.ingress[0].ip}"
$IP
Invoke-RestMethod "http://$IP/fruits"
Invoke-RestMethod "http://$IP/health"
gcloud compute forwarding-rules list
```
Expect the fruit list and `version: v1`. The forwarding rule (named after a long ID) is the load balancer that GKE created **for** the Service. It's why the Service must be deleted before the cluster.

Exam facts, Service types:

| Type | Reachable from | Google Cloud resource |
|---|---|---|
| `ClusterIP` (default) | Inside the cluster only | none |
| `NodePort` | Each node's IP, port 30000–32767 | none |
| `LoadBalancer` | A public IP (or internal with an annotation) | **External passthrough Network Load Balancer (layer 4)** |
| **Ingress** / Gateway (not a Service type) | HTTP(S) on a public IP, path- and host-based routing | **Application Load Balancer (layer 7)** |

## Step 7 – Self-healing and scaling

**Self-healing:** delete a pod and watch the ReplicaSet replace it:
```powershell
kubectl delete pod $POD
kubectl get pods -l app=fruit
```
A new pod with a different name appears straight away. The Deployment's desired count is still 2.

**Manual scaling:**
```powershell
kubectl scale deployment fruit --replicas=3
kubectl get pods -l app=fruit -o wide
kubectl get nodes
```
`-o wide` shows which node each pod is on. If the third pod is `Pending`, Autopilot is adding a node. Then scale back:
```powershell
kubectl scale deployment fruit --replicas=2
```
`kubectl scale` is imperative: the next `kubectl apply -f k8s\deployment.yaml` would set `replicas: 2` again from the file.

## Step 8 – Rolling update to v2

Open a **second window** and leave this running (it prints the version every second):
```powershell
$IP = "<paste the IP>"
while ($true) { try { (Invoke-RestMethod "http://$IP/health" -TimeoutSec 2).version } catch { "ERROR" }; Start-Sleep 1 }
```
In window 1:
```powershell
kubectl set env deployment/fruit APP_VERSION=v2
kubectl annotate deployment/fruit "kubernetes.io/change-cause=APP_VERSION v2"
kubectl rollout status deployment/fruit
kubectl rollout history deployment/fruit
kubectl get replicasets -l app=fruit
```
- Window 2 switches from `v1` to `v2` **without `ERROR`**: with `maxSurge: 1` and `maxUnavailable: 0`, a new pod must be **ready** before an old one stops.
- `get replicasets`: the old ReplicaSet is kept with 0 pods. That's what makes `rollout undo` possible.
- Any change to the pod template (image, env, resources) starts a rollout. `kubectl scale` doesn't.

## Step 9 – A rollout that fails, and `rollout undo`

Deploy an image tag that doesn't exist:
```powershell
kubectl set image deployment/fruit fruit=us-central1-docker.pkg.dev/fn-fruits/fruit-repo/fruit:nope
kubectl get pods -l app=fruit
```
- One new pod shows **`ErrImagePull`**, then **`ImagePullBackOff`**. `kubectl describe pod <that pod>` shows `not found` in the Events.
- Window 2 **keeps printing `v2`**: the old pods stay because the new one never becomes ready (`maxUnavailable: 0`).
- `kubectl rollout status deployment/fruit` would wait and eventually report the deadline was exceeded. Press Ctrl+C if you run it.

Roll back:
```powershell
kubectl rollout undo deployment/fruit
kubectl rollout status deployment/fruit
kubectl get pods -l app=fruit
```
Everything is back on the `v1` image with `APP_VERSION=v2`. Stop window 2's loop (Ctrl+C).

Exam facts:
- `kubectl rollout undo deployment/X --to-revision=N` goes to a specific revision from `rollout history`.
- `kubectl rollout pause` / `resume` let you batch several changes into one rollout.
- `ImagePullBackOff` causes: wrong name or tag, or the node's SA can't read the repository (`roles/artifactregistry.reader` missing).

## Step 10 – Horizontal Pod Autoscaler

```powershell
kubectl apply -f k8s\hpa.yaml
kubectl get hpa fruit
```
`TARGETS` shows `<unknown>/50%` for a minute until metrics arrive, then a low value such as `cpu: 2%/50%`.

Create load from **inside** the cluster with a throwaway busybox pod running 4 request loops:
```powershell
kubectl run load --image=busybox:1.36 --restart=Never -- /bin/sh -c "for i in 1 2 3 4; do (while true; do wget -q -O /dev/null http://fruit/fruits; done) & done; wait"
kubectl get hpa fruit -w
```
- `http://fruit` works because every Service gets a **DNS name** inside the cluster (`fruit.default.svc.cluster.local`).
- Within 1–3 minutes CPU goes above 50% and `REPLICAS` rises to 3 or 4. New pods can be `Pending` while Autopilot adds a node. Press Ctrl+C when you've seen it.
- If CPU stays below 50%, that's fine too: say so in your log. The HPA only acts on what it measures.

Stop the load:
```powershell
kubectl delete pod load
kubectl get hpa fruit
```
Scaling down waits about **5 minutes** (a stabilization window, so pods don't flap). You don't need to wait for it.

Exam facts, the autoscalers:

| What scales | Tool | Where |
|---|---|---|
| **Number of pods** | **HPA** (CPU, memory or custom metrics) | Both modes |
| **Size of pods** (requests) | **VPA** (Vertical Pod Autoscaler) | Both modes |
| **Number of nodes** | **Cluster autoscaler** (per node pool, `--enable-autoscaling --min-nodes --max-nodes`) | Standard. Autopilot does it for you. |
| **New node pools** | **Node auto-provisioning** | Standard. Built into Autopilot. |

## Step 11 – (Read only) Identity: who pulls the image, who calls Google APIs

- **Pulling images:** the **node's service account** does it. Here that's the Compute default SA, which has `roles/editor` (far too broad). Least privilege is a dedicated node SA with **`roles/container.defaultNodeServiceAccount`** (logging and monitoring) plus **`roles/artifactregistry.reader`** on the repository, passed with `--service-account=` when the cluster or node pool is created.
- **Pods calling Google APIs** (Cloud Storage, Pub/Sub…): use **Workload Identity Federation for GKE**. A Kubernetes ServiceAccount is granted IAM roles, so no key files are needed. It's **always on in Autopilot**. It's the GKE equivalent of Cloud Run's `--service-account`.
- **Who may use the cluster:** IAM roles such as `roles/container.developer` (work with Kubernetes objects) and `roles/container.admin`, plus Kubernetes **RBAC** for permissions inside one namespace.

---

## Step 12 – Teardown (in this order)

Delete the Kubernetes objects **first**, so GKE removes the load balancer it created:
```powershell
kubectl delete pod load --ignore-not-found
kubectl delete -f k8s\hpa.yaml -f k8s\service.yaml -f k8s\deployment.yaml
kubectl get all
gcloud compute forwarding-rules list
```
Wait until `forwarding-rules list` is **empty** (up to a minute), then:
```powershell
gcloud container clusters delete fruit-gke --region=us-central1 --quiet
gcloud artifacts repositories delete fruit-repo --location=us-central1 --quiet
gcloud storage rm --recursive gs://fn-fruits_cloudbuild
```
Check the local `kubectl` config. `gcloud container clusters delete` already removes the cluster's context, cluster and user entries from `%USERPROFILE%\.kube\config`, so this should list nothing for `fruit-gke`:
```powershell
kubectl config get-contexts
```
Only if an entry is still there (e.g. the cluster was deleted from the console or Cloud Shell), remove it with `kubectl config delete-context` / `delete-cluster` / `delete-user gke_fn-fruits_us-central1_fruit-gke`.
Check that nothing is left:
```powershell
gcloud container clusters list
gcloud compute forwarding-rules list
gcloud compute target-pools list
gcloud compute backend-services list
gcloud compute health-checks list
gcloud compute firewall-rules list --format="value(name)"        # only default-allow-* rules
gcloud compute disks list                                         # must be empty
gcloud compute addresses list
gcloud artifacts repositories list
gcloud storage buckets list --format="value(name)"               # must be empty
```
- If a `k8s-fw-...` or `gke-fruit-gke-...` firewall rule, or a `k8s...` / `a1b2...`-style forwarding rule, target pool, backend service or health check, is still there **after** the cluster is deleted, delete it by name and tell me.
- **Kept on purpose:** the `container.googleapis.com` API (free while unused), the auth plugin, `k8s/` and this note. Commit and tag `v-10`.
- Then run `bash scripts/ace-leftovers.sh fn-fruits` (Git Bash or Cloud Shell). It must print `CLEAN`.

## Step 13 – (Optional, about 25 minutes) Standard zonal cluster and node pools

Only after Step 12, and only if you have time. Write the ledger row first.
```powershell
gcloud container clusters create std-zonal --zone=us-central1-a --num-nodes=1 --machine-type=e2-medium --disk-size=20
gcloud container node-pools list --cluster=std-zonal --zone=us-central1-a
gcloud container node-pools create pool-2 --cluster=std-zonal --zone=us-central1-a --num-nodes=1 --machine-type=e2-medium --disk-size=20
gcloud container clusters resize std-zonal --node-pool=pool-2 --num-nodes=2 --zone=us-central1-a --quiet
gcloud container node-pools update pool-2 --cluster=std-zonal --zone=us-central1-a --enable-autoscaling --min-nodes=0 --max-nodes=2
gcloud compute instances list
gcloud container node-pools delete pool-2 --cluster=std-zonal --zone=us-central1-a --quiet
gcloud container clusters delete std-zonal --zone=us-central1-a --quiet
```
- In Standard, nodes are **ordinary Compute Engine VMs** (`gcloud compute instances list` shows `gke-std-zonal-...`), managed by a **managed instance group** per node pool.
- `clusters resize` changes a pool's node count. `--enable-autoscaling` hands that to the cluster autoscaler.
- Run `kubectl config delete-context gke_fn-fruits_us-central1-a_std-zonal` afterwards, and the same checks as in Step 12.

## Exam summary

| Question | Answer |
|---|---|
| Least ops, pay per pod | **Autopilot** |
| Need a specific machine type, GPUs per pool, node-level control | **Standard** (node pools) |
| Survive a zone outage | **Regional** cluster (Autopilot is always regional) |
| Nodes without public IPs | **Private cluster** + Cloud NAT |
| Get `kubectl` access | `gcloud container clusters get-credentials NAME --region/--zone` |
| HTTP(S) routing by path or host | **Ingress / Gateway** → Application LB |
| Pods use Google APIs without keys | **Workload Identity Federation for GKE** |
| Roll back a bad deploy | `kubectl rollout undo deployment/NAME` |
| More pods under load | **HPA**. More nodes: **cluster autoscaler**. Bigger pods: **VPA**. |

## Checkpoint (answer without notes)

1. Autopilot vs Standard: who manages the nodes, and what are you billed for in each?
2. What does `get-credentials` change on your PC? Why check `kubectl config current-context`?
3. Deployment, ReplicaSet, Pod: what does each one do?
4. Why did the failed rollout in Step 9 cause no downtime?
5. Which Google Cloud load balancer does a `LoadBalancer` Service create? Which one does an Ingress create?
6. Why must the Service be deleted before the cluster?
7. HPA, VPA, cluster autoscaler: what does each scale?
8. The pods show `ImagePullBackOff`. Name two possible causes.

## My log (fill in)

- Date / time spent:
- Cluster creation time:
- External IP worked? `/health` before and after the rollout:
- Did the HPA scale up? Max replicas seen:
- Optional Step 13 done?
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
