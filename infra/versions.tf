# Day 12: which Terraform and which provider this configuration needs.
terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12" # any 8.x from 8.12 up, never 9.0
    }
  }
}

# No credentials here. Terraform reads a short-lived token from the
# GOOGLE_OAUTH_ACCESS_TOKEN environment variable (Step 2 in notes/day12.md).
provider "google" {
  project = var.project_id
  region  = var.region

  # Added to every resource that supports labels
  default_labels = {
    course     = "ace"
    week       = "5"
    managed_by = "terraform"
  }
}
