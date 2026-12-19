# Day 12: inputs. Override one with "-var=name=value".
variable "project_id" {
  description = "Project to create everything in"
  type        = string
  default     = "fn-fruits"
}

variable "region" {
  description = "Region for the subnet, the repository and Cloud Run"
  type        = string
  default     = "us-central1"
}

variable "subnet_cidr" {
  description = "Primary range of the subnet (can be expanded later, never shrunk)"
  type        = string
  default     = "10.30.0.0/24"
}

variable "image_tag" {
  description = "Tag of the fruit image to deploy"
  type        = string
  default     = "v1"
}

variable "app_version" {
  description = "Value of APP_VERSION, shown by GET /health"
  type        = string
  default     = "v1"
}

variable "deploy_run" {
  description = "Create the Cloud Run service? Keep false until the image has been pushed"
  type        = bool
  default     = false
}
