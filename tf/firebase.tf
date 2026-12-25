# Firebase Hosting: replaces the load balancer + bucket in main.tf, whose forwarding rule is billed
# hourly regardless of traffic. Both run side by side until DNS has moved over (see README).

resource "google_project_service" "firebase" {
  for_each = toset([
    "cloudresourcemanager.googleapis.com",
    "firebase.googleapis.com",
    "firebasehosting.googleapis.com",
    "serviceusage.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_firebase_project" "default" {
  provider = google-beta
  project  = var.project_id

  depends_on = [google_project_service.firebase]
}

# Site ids are globally unique, and become <site_id>.web.app
resource "random_id" "site_suffix" {
  byte_length = 3
}

resource "google_firebase_hosting_site" "wedding" {
  provider = google-beta
  project  = google_firebase_project.default.project
  site_id  = "sandiegowedding-${random_id.site_suffix.hex}"
}

resource "google_firebase_hosting_custom_domain" "wedding" {
  provider      = google-beta
  project       = google_firebase_project.default.project
  site_id       = google_firebase_hosting_site.wedding.site_id
  custom_domain = "sandiegowedding.gigispot.net"

  # DNS still points at the load balancer when this is created, so don't block on it
  wait_dns_verification = false
}

output "firebase_site_id" {
  value = google_firebase_hosting_site.wedding.site_id
}

output "firebase_default_url" {
  value = google_firebase_hosting_site.wedding.default_url
}

# DNS records to create. These change as setup progresses; refresh with `terraform apply -refresh-only`
output "firebase_dns_updates" {
  value = google_firebase_hosting_custom_domain.wedding.required_dns_updates
}

output "firebase_cert" {
  value = google_firebase_hosting_custom_domain.wedding.cert
}

output "firebase_domain_status" {
  value = {
    host      = google_firebase_hosting_custom_domain.wedding.host_state
    ownership = google_firebase_hosting_custom_domain.wedding.ownership_state
    issues    = google_firebase_hosting_custom_domain.wedding.issues
  }
}
