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

## Monitor the status of the domain and cert

DNS for `sandiegowedding.gigispot.net` needs the Firebase A record, and the `hosting-site=…` TXT record
must stay in place permanently.

```sh
terraform -chdir=tf apply -refresh-only
terraform -chdir=tf output firebase_domain_status
terraform -chdir=tf output firebase_cert
terraform -chdir=tf output firebase_dns_updates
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