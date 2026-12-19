# Day 12: the same kind of network you built by hand on Day 11.
resource "google_compute_network" "fruit" {
  name                    = "fruit-tf-vpc"
  auto_create_subnetworks = false # custom mode
}

resource "google_compute_subnetwork" "fruit" {
  name                     = "fruit-tf-subnet"
  region                   = var.region
  network                  = google_compute_network.fruit.id # this reference makes Terraform create the VPC first
  ip_cidr_range            = var.subnet_cidr
  private_ip_google_access = true
}

resource "google_compute_firewall" "iap_ssh" {
  name          = "fruit-tf-allow-iap-ssh"
  network       = google_compute_network.fruit.id
  direction     = "INGRESS"
  source_ranges = ["35.235.240.0/20"] # IAP TCP forwarding
  target_tags   = ["fruit-ssh"]
  disabled      = false

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
