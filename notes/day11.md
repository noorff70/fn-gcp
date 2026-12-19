# Day 11 – VPC networking: custom VPC, firewall, IAP, Cloud NAT, static IPs, private DNS, peering (Week 5, exam §2.3, §3.5)

**Goal:**
- Build a **custom-mode VPC** `fruit-vpc` with one subnet, then **expand** the subnet.
- Write **firewall rules** by **service account** and by **network tag**, and see how **priority** decides between allow and deny.
- Run a VM with **no external IP**: reach it with **IAP TCP forwarding**, watch it fail to reach the internet, then fix that with **Cloud NAT**. **Private Google Access** lets it reach Google APIs even without NAT.
- **Static IPs** (promote an internal one, reserve an external one), a **private Cloud DNS zone** `fruit.internal`, and **VPC peering** to a second VPC.
- **Delete everything** at the end.

**What it costs (rough):**
- 2 × e2-micro VMs for about 3 hours: about US$0.05. One e2-micro a month in us-central1 is in the free tier anyway.
- Cloud NAT: about US$0.0014 per VM-hour plus about US$0.005/hour per NAT IP. Data processed: a few hundred MB for `apt` and `pip`, about US$0.02.
- Static external IP while **unused**: about US$0.01/hour. That's why Step 6 deletes it straight away.
- Private DNS zone: US$0.20/month, prorated (a few cents at most).
- Expect **under US$0.20**. **Everything is deleted in Step 11.**

> Public repo: no password, token or signed URL here. Nothing today needs a secret.
> PowerShell from `D:\dev\gcp`. Variables only exist in their own window. Lines inside a VM (after `gcloud compute ssh`) are **bash**.
> Write the ledger rows **before** each create.

## Starting point (checked 2026-12-14)

| Item | State |
|---|---|
| Git | `master` at `f151a46` (`Day 10-GCP-GKE`), pushed. Tag **`v-09` is on GitHub** (points at `f151a46`). **`v-10` doesn't exist yet**: Step 0. |
| Ledger | Day 10 rows all ticked. Still open from earlier: the Day 3 Cloud Shell clone row and the 9 Day 9 rows (verified deleted on 2026-12-07, so tick them). |
| `fn-fruits` | Clean: only the `default` VPC (auto mode) and its 4 `default-allow-*` rules. No VMs, IPs, routers, NAT or DNS zones. |
| APIs | `compute`, `dns`, `oslogin` enabled. **`iap.googleapis.com` is not**: Step 1 enables it. |
| OS Login | Not set project-wide. Today's VMs set `enable-oslogin=TRUE` themselves, as on Day 3. |
| SSH key | `%USERPROFILE%\.ssh\google_compute_engine` exists. Your OS Login profile has **no keys** (removed on Day 3), so the first `gcloud compute ssh` adds one: it has a ledger row. |

## How the pieces connect

```
                         Internet
                            ▲  (outbound only)
                            │
                Cloud NAT fruit-nat ◄── Cloud Router fruit-router (us-central1)
                            │
 ┌──────────── fruit-vpc (custom mode) ───────────────┐         ┌──────── other-vpc ─────────┐
 │ fruit-subnet 10.10.0.0/24 → expanded to /23        │ peering │ other-subnet 10.20.0.0/24  │
 │ Private Google Access ON ──► Google APIs           │◄───────►│                            │
 │                                                    │ a-to-b  │  other-vm (no external IP) │
 │  fruit-priv (no external IP, tag fruit-web,        │ b-to-a  │     curl fruit-priv:8080   │
 │   SA fruit-vm-sa, app on :8080)                    │         │                            │
 │   static internal IP fruit-priv-ip                 │         │                            │
 │   DNS: api.fruit.internal  (private zone)          │         │                            │
 └────────────────────────────────────────────────────┘         └────────────────────────────┘
          ▲ SSH tcp:22 only from IAP 35.235.240.0/20 (both VPCs)
 you ──── gcloud compute ssh --tunnel-through-iap
```

---

## Step 0 – Tag Day 10

`v-09` is already on GitHub, so leave it. Create and push `v-10` on the Day 10 commit:
```powershell
git tag -a v-10 -m "Day 10" f151a46
git push fn-fruit v-10
git ls-remote --tags fn-fruit
```
You should see `refs/tags/v-10` and `refs/tags/v-10^{}`. The `^{}` line appears for annotated (`-a`) tags.

## Step 1 – Variables, IAP API, the VPC and subnet

```powershell
$R    = "us-central1"
$Z    = "us-central1-a"
$VMSA = "fruit-vm-sa@fn-fruits.iam.gserviceaccount.com"
gcloud services enable iap.googleapis.com
```
Write the ledger rows (VPC + subnet), then:
```powershell
gcloud compute networks create fruit-vpc --subnet-mode=custom --bgp-routing-mode=regional
gcloud compute networks subnets create fruit-subnet --network=fruit-vpc --region=$R --range=10.10.0.0/24 --enable-private-ip-google-access
gcloud compute networks subnets list --network=fruit-vpc
gcloud compute firewall-rules list --filter="network~fruit-vpc"
```
- The firewall list is **empty**. A new custom VPC has only the two **implied rules**, which never show up in the list: **deny all ingress** and **allow all egress**, both at the lowest priority (65535). The `default` VPC's `default-allow-*` rules were added on top when that VPC was created.

Now expand the subnet:
```powershell
gcloud compute networks subnets expand-ip-range fruit-subnet --region=$R --prefix-length=23 --quiet
gcloud compute networks subnets describe fruit-subnet --region=$R --format="value(ipCidrRange,privateIpGoogleAccess)"
```
Expect `10.10.0.0/23  True`.

Exam facts:
- A **VPC is global**, a **subnet is regional**. VMs in different regions of one VPC talk over internal IPs with no extra setup.
- **Auto mode** creates one /20 subnet per region from `10.128.0.0/9`. Good for tests, bad for planning, because every auto-mode VPC uses the same ranges and so they can't be peered with each other. **Custom mode** means you choose each range. You can convert auto → custom, never back.
- A subnet's primary range can be **expanded** (smaller prefix number) without downtime, but **never shrunk**, and it can't overlap another subnet. GCP reserves **4 addresses** in every primary range (network, gateway, second-to-last and broadcast).
- **Secondary ranges** (`--secondary-range`) give alias IPs, for example GKE pod and Service ranges.

## Step 2 – Service account and firewall rules

Write the ledger rows (SA, 3 rules), then:
```powershell
gcloud iam service-accounts create fruit-vm-sa --display-name="Fruit VM SA (Day 11, no roles)"
gcloud compute firewall-rules create fruit-allow-iap-ssh --network=fruit-vpc --direction=INGRESS --action=ALLOW --rules=tcp:22 --source-ranges=35.235.240.0/20 --target-service-accounts=$VMSA
gcloud compute firewall-rules create fruit-allow-8080 --network=fruit-vpc --direction=INGRESS --action=ALLOW --rules=tcp:8080 "--source-ranges=10.10.0.0/23,10.20.0.0/24" --target-tags=fruit-web
gcloud compute firewall-rules create fruit-allow-icmp --network=fruit-vpc --direction=INGRESS --action=ALLOW --rules=icmp "--source-ranges=10.10.0.0/23,10.20.0.0/24"
gcloud compute firewall-rules list --filter="network~fruit-vpc" --format="table(name,direction,priority,sourceRanges.list(),allowed[].map().firewall_rule().list(),targetTags.list(),targetServiceAccounts.list())"
```
- `35.235.240.0/20` is the range **IAP** connects from. SSH is open only to IAP, not to the internet. IAP checks your IAM permission **before** any packet reaches the VM.
- `10.20.0.0/24` is the other VPC you'll peer with in Step 8.
- **Quote any flag whose value has a comma** (`"--source-ranges=a,b"`). Unquoted, PowerShell reads `a,b` as a list and gcloud gets `a b` ("Must be a CIDR address range"). Same reason as the quoted `"--labels=..."`.
- The service account has **no roles**. It's only an identity for the VMs and for the firewall rule's target.

Exam facts, targets and sources:

| Target by | Flag | Who can change it |
|---|---|---|
| **Network tag** | `--target-tags` | Anyone who can edit the VM (`compute.instances.setTags`). Easy, but weak as a security boundary. |
| **Service account** | `--target-service-accounts` | Only someone allowed to attach that SA (`iam.serviceAccountUser`). **Stronger**, so it's preferred for security. |
| All instances | (neither) | Applies to every VM in the VPC. |

- One rule can't mix tags and service accounts for its target.
- **Priority**: 0 (highest) to 65535. The highest-priority matching rule wins. At equal priority, **deny beats allow**.
- Rules are **stateful**: allowing a request in lets its reply out.
- **Hierarchical firewall policies** (organisation or folder level) are checked **before** VPC rules, so an organisation can enforce rules that projects can't override.

## Step 3 – A VM with no external IP

Write the ledger row (VM `fruit-priv`), then:
```powershell
gcloud compute instances create fruit-priv --zone=$Z --machine-type=e2-micro --subnet=fruit-subnet --no-address --image-family=debian-12 --image-project=debian-cloud --boot-disk-type=pd-standard --boot-disk-size=10GB --service-account=$VMSA --scopes=cloud-platform --tags=fruit-web --metadata=enable-oslogin=TRUE --metadata-from-file=startup-script=scripts\startup-fruit.sh "--labels=course=ace,week=5"
gcloud compute instances list --format="table(name,zone.basename(),networkInterfaces[0].networkIP,networkInterfaces[0].accessConfigs[0].natIP,status)"
$IP = gcloud compute instances describe fruit-priv --zone=$Z --format="value(networkInterfaces[0].networkIP)"
$IP
```
- The external IP column is **empty**: `--no-address`.
- The startup script (Day 3's) will **fail** on this first boot: `apt-get` and `git clone` need the internet, and there's no route out yet. You'll see this in Step 4.
- `--scopes=cloud-platform` with an SA that has no roles: access scopes are an old second limit on top of IAM. Today the usual practice is the `cloud-platform` scope plus least-privilege IAM roles.

## Step 4 – SSH through IAP, and what works without NAT

```powershell
gcloud compute ssh fruit-priv --zone=$Z --tunnel-through-iap
```
Accept the prompts. Your public key is added to your **OS Login profile**: ledger row. Inside the VM (**bash**):
```bash
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" https://deb.debian.org          # times out: no route to the internet
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" https://storage.googleapis.com  # prints a code (e.g. 400): reachable!
sudo journalctl -u google-startup-scripts --no-pager | tail -n 5                # the startup script failed
exit
```
- **Private Google Access** (set on the subnet in Step 1) lets a VM **without an external IP** reach **Google APIs** (Cloud Storage, BigQuery, Artifact Registry…). It doesn't give access to the rest of the internet.
- **IAP TCP forwarding**: your `gcloud` opens a tunnel to IAP over HTTPS. IAP checks IAM (`roles/iap.tunnelResourceAccessor`, which Owner includes), then connects to port 22 from `35.235.240.0/20`. The VM needs **no public IP** and port 22 is **not** open to the internet. This is Google's recommended way to SSH in.

## Step 5 – Cloud Router + Cloud NAT

Write the ledger rows (router, NAT), then:
```powershell
gcloud compute routers create fruit-router --network=fruit-vpc --region=$R
gcloud compute routers nats create fruit-nat --router=fruit-router --region=$R --auto-allocate-nat-external-ips --nat-all-subnet-ip-ranges
gcloud compute routers nats describe fruit-nat --router=fruit-router --region=$R --format="yaml(name,natIpAllocateOption,sourceSubnetworkIpRangesToNat)"
```
Wait about a minute, then go back in and rerun the startup script:
```powershell
gcloud compute ssh fruit-priv --zone=$Z --tunnel-through-iap
```
```bash
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" https://deb.debian.org          # now 200
sudo google_metadata_script_runner startup                                       # 3-5 minutes on an e2-micro
curl -s localhost:8080/healthz
curl -s localhost:8080/fruits
exit
```
Expect `{"status":"ok"}` and the fruit list.

Exam facts:
- **Cloud NAT** gives VMs without external IPs **outbound** internet access only. Nothing on the internet can start a connection **to** them. It's regional, and it's configured on a **Cloud Router**.
- Cloud NAT is **software-defined**: there's no NAT VM or gateway to scale or patch, and it's no single point of failure.
- NAT IPs: `--auto-allocate-nat-external-ips` (Google picks them) or `--nat-external-ip-pool` (your reserved static IPs, so partners can allow-list them).
- The **Cloud Router** also does BGP for **Cloud VPN** and **Interconnect** (dynamic routes).

## Step 6 – Static IPs

**Promote** the VM's current internal IP to static. It's kept even if the VM is stopped or recreated:
```powershell
gcloud compute addresses create fruit-priv-ip --region=$R --subnet=fruit-subnet --addresses=$IP
```
**Reserve** a regional external IP on the Standard tier, look at it, then **release it straight away** (unused static IPs are billed):
```powershell
gcloud compute addresses create fruit-ext-ip --region=$R --network-tier=STANDARD
gcloud compute addresses list --format="table(name,address,addressType,networkTier,status)"
gcloud compute addresses delete fruit-ext-ip --region=$R --quiet
```
`fruit-priv-ip` shows `INTERNAL` / `IN_USE`. `fruit-ext-ip` showed `EXTERNAL` / `STANDARD` / `RESERVED` (reserved but attached to nothing).

Exam facts:
- **Ephemeral** external IP: changes when the VM stops. **Static**: yours until you release it. You can promote an ephemeral IP to static without changing it.
- **Unused** static external IPs cost **more** than ones in use: Google charges you for hoarding addresses.
- **Network Service Tiers:** **Premium** (default) carries traffic on Google's global network and is required for **global** IPs and the global external Application Load Balancer. **Standard** uses the public internet for most of the path: cheaper and **regional only**.

## Step 7 – Private Cloud DNS zone

Write the ledger row (zone + record), then:
```powershell
gcloud dns managed-zones create fruit-internal --dns-name=fruit.internal. --visibility=private --networks=fruit-vpc --description="Day 11 lab"
gcloud dns record-sets create api.fruit.internal. --zone=fruit-internal --type=A --ttl=300 --rrdatas=$IP
gcloud dns record-sets list --zone=fruit-internal
```
Test from the VM:
```powershell
gcloud compute ssh fruit-priv --zone=$Z --tunnel-through-iap
```
```bash
getent hosts api.fruit.internal
curl -s http://api.fruit.internal:8080/fruits
exit
```
- A **private zone** answers only for the VPCs listed in `--networks`. Nothing on the internet can resolve `fruit.internal`.
- Each VM also gets an automatic internal name: `fruit-priv.us-central1-a.c.fn-fruits.internal` (zonal DNS).
- The trailing dot in `fruit.internal.` and `api.fruit.internal.` means "fully qualified". Cloud DNS requires it.
- Other zone types: **public** (internet-facing, your own domain), **forwarding** (send queries to on-premises DNS), **peering** (use another VPC's DNS view).

## Step 8 – A second VPC and VPC peering

Write the ledger rows (other-vpc, other-subnet, rule, VM `other-vm`, two peerings), then:
```powershell
gcloud compute networks create other-vpc --subnet-mode=custom
gcloud compute networks subnets create other-subnet --network=other-vpc --region=$R --range=10.20.0.0/24 --enable-private-ip-google-access
gcloud compute firewall-rules create other-allow-iap-ssh --network=other-vpc --direction=INGRESS --action=ALLOW --rules=tcp:22 --source-ranges=35.235.240.0/20 --target-service-accounts=$VMSA
gcloud compute instances create other-vm --zone=$Z --machine-type=e2-micro --subnet=other-subnet --no-address --image-family=debian-12 --image-project=debian-cloud --boot-disk-type=pd-standard --boot-disk-size=10GB --service-account=$VMSA --scopes=cloud-platform --metadata=enable-oslogin=TRUE "--labels=course=ace,week=5"
```
**Before peering**, try to reach `fruit-priv` from `other-vm`:
```powershell
$IP     # note it, you'll type it inside the VM
gcloud compute ssh other-vm --zone=$Z --tunnel-through-iap
```
```bash
curl -sS -m 5 http://10.10.0.X:8080/healthz      # replace X; times out: no route between the VPCs
exit
```
Now peer. Peering needs a connection created **from both sides**:
```powershell
gcloud compute networks peerings create a-to-b --network=fruit-vpc --peer-network=other-vpc
gcloud compute networks peerings create b-to-a --network=other-vpc --peer-network=fruit-vpc
gcloud compute networks peerings list
```
Both show `ACTIVE` once the second one exists. (After only the first, the state is `INACTIVE`.) Then test again:
```powershell
gcloud compute ssh other-vm --zone=$Z --tunnel-through-iap
```
```bash
ping -c 2 10.10.0.X
curl -s http://10.10.0.X:8080/healthz             # works now
getent hosts api.fruit.internal || echo "no DNS answer"   # fails: the zone is only visible to fruit-vpc
exit
```
Make the zone visible to the second VPC too, then try again:
```powershell
gcloud dns managed-zones update fruit-internal "--networks=fruit-vpc,other-vpc"
gcloud compute ssh other-vm --zone=$Z --tunnel-through-iap
```
```bash
curl -s http://api.fruit.internal:8080/fruits
exit
```

## Step 9 – Firewall priority: a deny that wins

Write the ledger row, then add a **deny** with a **higher priority** (lower number) than `fruit-allow-8080` (1000):
```powershell
gcloud compute firewall-rules create fruit-deny-8080-peer --network=fruit-vpc --direction=INGRESS --action=DENY --rules=tcp:8080 --source-ranges=10.20.0.0/24 --priority=500
gcloud compute ssh other-vm --zone=$Z --tunnel-through-iap
```
```bash
curl -sS -m 5 http://10.10.0.X:8080/healthz      # times out: the deny at 500 wins over the allow at 1000
ping -c 2 10.10.0.X                              # still works: the deny is for tcp:8080 only
exit
```
Remove it:
```powershell
gcloud compute firewall-rules delete fruit-deny-8080-peer --quiet
```

## Step 10 – (Read only) Connecting networks: which one?

| Need | Pick | Key facts |
|---|---|---|
| Two VPCs talk privately (any projects or organisations) | **VPC Network Peering** | Not **transitive** (A↔B and B↔C does **not** give A↔C). Ranges must not overlap. Each side keeps its own firewall rules. No bandwidth cost beyond normal egress. |
| One central network team, many projects using its subnets | **Shared VPC** | A **host project** owns the VPC; **service projects** create VMs in its subnets. Needs an organisation. Roles: Shared VPC Admin, `compute.networkUser`. |
| On-premises ↔ GCP over the internet, encrypted | **Cloud VPN** (HA VPN: 99.99% SLA with 2 tunnels) | IPsec, about 3 Gbps per tunnel, BGP through a Cloud Router. |
| On-premises ↔ GCP, high bandwidth, private | **Dedicated Interconnect** (10/100 Gbps) or **Partner Interconnect** (50 Mbps–50 Gbps through a provider) | Not encrypted by default. |
| Reach Google APIs without external IPs | **Private Google Access** (per subnet) | Or **Private Service Connect** for a private endpoint IP. |
| Reach a Google-managed service's private IP (Cloud SQL private IP, Memorystore) | **Private services access** | A peering to Google's service-producer VPC. |

---

## Step 11 – Teardown (in this order)

VMs first (everything else is in use until they're gone):
```powershell
gcloud compute instances delete fruit-priv other-vm --zone=$Z --quiet
gcloud compute addresses delete fruit-priv-ip --region=$R --quiet
```
DNS (records other than SOA and NS must go before the zone):
```powershell
gcloud dns record-sets delete api.fruit.internal. --zone=fruit-internal --type=A
gcloud dns managed-zones delete fruit-internal
```
Peering, NAT and router:
```powershell
gcloud compute networks peerings delete a-to-b --network=fruit-vpc
gcloud compute networks peerings delete b-to-a --network=other-vpc
gcloud compute roters nats delete fruit-nat --router=fruit-router --region=$R --quiet
gcloud compute routers delete fruit-router --region=$R --quiet
```
Firewall rules, subnets, VPCs (a VPC can only be deleted once it's empty):
```powershell
gcloud compute firewall-rules delete fruit-allow-iap-ssh fruit-allow-8080 fruit-allow-icmp other-allow-iap-ssh --quiet
gcloud compute networks subnets delete fruit-subnet other-subnet --region=$R --quiet
gcloud compute networks delete fruit-vpc other-vpc --quiet
```
Service account and your OS Login key:
```powershell
gcloud iam service-accounts delete $VMSA --quiet
gcloud compute os-login ssh-keys remove --key-file="$HOME\.ssh\google_compute_engine.pub"
```
Check that nothing is left:
```powershell
gcloud compute instances list
gcloud compute disks list
gcloud compute addresses list
gcloud compute routers list
gcloud dns managed-zones list
gcloud compute networks list                                   # only default
gcloud compute firewall-rules list --format="value(name)"      # only the 4 default-allow-*
gcloud iam service-accounts list --format="value(email)"       # only the compute and appspot defaults
gcloud compute os-login ssh-keys list                          # empty
```
- If `fruit-deny-8080-peer` or `fruit-ext-ip` are still listed, they weren't deleted in Steps 9 and 6: delete them by name.
- **Kept on purpose:** the `iap` API (free), this note. Commit and tag `v-11`.
- Then run `bash scripts/ace-leftovers.sh fn-fruits` (Git Bash or Cloud Shell). It must print `CLEAN`.

## Exam summary

| Question | Answer |
|---|---|
| VPC scope / subnet scope | Global / regional |
| Make a subnet bigger without downtime | `subnets expand-ip-range` (never shrink) |
| SSH to a VM with no public IP, no bastion | **IAP TCP forwarding** + firewall from `35.235.240.0/20` |
| VM without external IP needs `apt` / internet | **Cloud NAT** (on a Cloud Router) |
| VM without external IP needs Cloud Storage / BigQuery only | **Private Google Access** on the subnet |
| Most secure firewall target | **Service account**, not network tag |
| Allow at 1000 and deny at 500 both match | **Deny** wins (lower number = higher priority) |
| A↔B and B↔C peered: can A reach C? | **No**: peering isn't transitive |
| Internal names only your VPCs can resolve | **Private Cloud DNS zone** |
| Cheaper, regional external IP | **Standard** network tier |

## Checkpoint (answer without notes)

1. Which firewall rules does a new custom-mode VPC have, and why don't you see them in the list?
2. What's the difference between Private Google Access and Cloud NAT? Which one did `apt-get` need?
3. Why is targeting a firewall rule by service account safer than by network tag?
4. What does IAP check before your SSH session reaches the VM? Which source range must the firewall allow?
5. A subnet is `/24` and full. What can you do, and what can't you do?
6. VPC peering is ACTIVE, but `curl` from `other-vm` still times out. Name two possible causes.
7. When would you choose Shared VPC instead of peering?
8. Why release a static external IP you aren't using?

## My log (fill in)

- Date / time spent:
- `$IP` of `fruit-priv`:
- Step 4 results (debian / googleapis):
- Did the startup script work after NAT?
- Peering test before / after, DNS before / after the zone update:
- Gotchas:
- Teardown checks + `ace-leftovers.sh` result:
