# Day 12: values printed after apply. Read one with: terraform output -raw service_url
output "repository" {
  description = "Where to push images"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.fruit.repository_id}"
}

output "subnet_range" {
  value = google_compute_subnetwork.fruit.ip_cidr_range
}

output "service_url" {
  description = "Empty until deploy_run is true"
  value       = var.deploy_run ? google_cloud_run_v2_service.fruit[0].uri : ""
}
