# Day 12: image repository, runtime identity and the Cloud Run service.
resource "google_artifact_registry_repository" "fruit" {
  location      = var.region
  repository_id = "fruit-repo"
  format        = "DOCKER"
  description   = "Fruit images (managed by Terraform)"
}

resource "google_service_account" "run" {
  account_id   = "fruit-run-sa"
  display_name = "Fruit Cloud Run SA (Terraform)"
}

resource "google_cloud_run_v2_service" "fruit" {
  count = var.deploy_run ? 1 : 0 # 0 = not created

  name                = "fruit"
  location            = var.region
  deletion_protection = false # the default (true) would block terraform destroy

  template {
    service_account = google_service_account.run.email

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.fruit.repository_id}/fruit:${var.image_tag}"

      ports {
        container_port = 8080
      }

      env {
        name  = "APP_VERSION"
        value = var.app_version
      }
    }
  }
}

# Same as --allow-unauthenticated
resource "google_cloud_run_v2_service_iam_member" "public" {
  count = var.deploy_run ? 1 : 0

  name     = google_cloud_run_v2_service.fruit[0].name
  location = google_cloud_run_v2_service.fruit[0].location
  role     = "roles/run.invoker"
  member   = "allUsers"
}
