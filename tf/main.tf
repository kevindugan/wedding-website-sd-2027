
terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "7.45.0"
    }
    # Firebase resources are only available in the beta provider
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "7.45.0"
    }
  }
  backend "gcs" {
    bucket = "tf-statefiles-8c9as5"
    prefix = "wedding-sd-state"
  }
}

variable "project_id" {
  type = string
}

variable "project_region" {
  type    = string
  default = "us-central1"
}

provider "google" {
  project = var.project_id
  region  = var.project_region
}

# Firebase APIs need a quota project when using user credentials
provider "google-beta" {
  project               = var.project_id
  region                = var.project_region
  billing_project       = var.project_id
  user_project_override = true
}

resource "google_project_service" "compute" {
  project                    = var.project_id
  service                    = "compute.googleapis.com"
  disable_dependent_services = true
}

resource "google_project_service" "secrets" {
  project                    = var.project_id
  service                    = "secretmanager.googleapis.com"
  disable_dependent_services = true
}

resource "google_project_service" "sheets" {
  project                    = var.project_id
  service                    = "sheets.googleapis.com"
  disable_dependent_services = true
}

resource "google_project_service" "drive" {
  project                    = var.project_id
  service                    = "drive.googleapis.com"
  disable_dependent_services = true
}

resource "google_project_service" "docs" {
  project                    = var.project_id
  service                    = "docs.googleapis.com"
  disable_dependent_services = true
}

resource "google_service_account" "wedding-sheets-svc" {
  account_id = "wedding-sheets-svc"
  display_name = "WeddingSD Sheets Service Account"
  description = "Accesses RSVP Data in Sheets"
  project = var.project_id
}

resource "google_service_account_key" "sheets-svc-key" {
  service_account_id = google_service_account.wedding-sheets-svc.name
}

resource "local_sensitive_file" "svc-key-file" {
  content = base64decode(google_service_account_key.sheets-svc-key.private_key)
  filename = "${path.module}/credentials.json"
}
