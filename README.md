# Kevin & Julia Wedding Site 2027

## GCP Project Setup

Creating a new GCP Project for this to live

```sh
# Authenticate and create new project
gcloud auth login
gcloud projects create <unique-project-id> --no-enable-cloud-apis --name "Project Name"
gcloud auth application-default login
gcloud auth application-default set-quota-project <unique-project-id>

# Link new project to billing account
gcloud billing accounts list
gcloud billing projects link <unique-project-id> --billing-account=<billing-account-id>
gcloud billing projects list --billing-account=<billing-account-id>

# Set project id
gcloud config set project <unique-project-id>
```

Create an `.env` file to store the GCP project id created above

```sh
# .env
TF_VAR_project_id=<unique-project-id>
```

## Monitor the status of the load balancer cert

```sh
gcloud compute ssl-certificates describe lb-managed-cert --global --format="get(name,managed.status)"
gcloud compute ssl-certificates describe lb-managed-cert --global --format="get(managed.domainStatus)"
```

## Build Minified JS Wrapper

```sh
npm ci
npx esbuild static-content/assets/js/dugan.js --bundle --minify --outfile=static-content/assets/js/dugan.min.js --platform=browser
```

# Upload content to website

The Firebase CLI is pinned to v13, the last major version supporting the dev container's Node 18.

```sh
# One time setup: authenticate, and point the "wedding" target in firebase.json at the terraform site
npx firebase-tools@13 login --no-localhost
npx firebase-tools@13 target:apply hosting wedding $(terraform -chdir=tf output -raw firebase_site_id) --project=$TF_VAR_project_id

# Upload (run `git lfs pull` first, otherwise image pointer files are uploaded)
npx firebase-tools@13 deploy --only hosting:wedding --project=$TF_VAR_project_id
```

Until the migration below is finished, also upload to the old bucket so that both copies match:

```sh
gcloud storage rsync --recursive static-content/ $(terraform -chdir=tf output --raw bucket_connection)/ --checksums-only --exclude=encrypt.mjs
```

# Migrate from the load balancer to Firebase Hosting

The load balancer keeps serving the site until the DNS address records change in step 5.

1. Accept the Firebase terms of service by signing in once at https://console.firebase.google.com
   with the account that runs terraform.
2. Run `terraform -chdir=tf init`, then `plan`. The plan should only *add* resources. Then `apply`.
3. Upload the content (see above) and check it at the address from
   `terraform -chdir=tf output firebase_default_url`.
4. Prove domain ownership and get a certificate, **without touching the existing A record**.
   In the Firebase console (Hosting > the `sandiegowedding-…` site > the custom domain), choose the
   advanced setup if offered, and add the TXT records it shows, including `_acme-challenge`. The same
   values are in `terraform -chdir=tf output firebase_dns_updates` and `firebase_cert`. Challenges
   expire after 7 days, so use the current values. The certificate can take a few hours.
5. Once the certificate is active, replace the A record for `sandiegowedding.gigispot.net` with the
   Firebase record, and remove any other A/AAAA records on that name. Keep the ownership TXT record.
6. When the console shows "Connected", the site loads over https, and the old DNS TTL has passed,
   remove the load balancer resources from `tf/main.tf`. Hourly billing only stops at this point.

```sh
# Check progress
terraform -chdir=tf apply -refresh-only
terraform -chdir=tf output firebase_domain_status
```

# Start local server

```sh
python3 -m http.server -d static-content --cgi
```

# Create secret in gcloud

```sh
# Create
gcloud secrets create WEBSITE_RSVP_PHRASE --data-file=secret_file.txt --project=<project_name>

# Update
gcloud secrets versions add WEBSITE_RSVP_PHRASE --data-file=secret_file.txt --project=<project_name>

# Get
gcloud secrets versions access latest --secret=WEBSITE_RSVP_PHRASE --project=<project_name>
```

Email alias is managed through https://app.simplelogin.io/ using Proton login