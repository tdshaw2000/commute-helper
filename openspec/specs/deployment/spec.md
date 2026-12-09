# deployment Specification

## Purpose

Gets the app from this repository onto the owner's shared OCI server and keeps it there: automatic,
health-checked deploys from `main`, served over HTTPS at its own address behind a password.

## Requirements

### Requirement: Merges to main deploy automatically
A merge to `main` whose checks pass SHALL publish a new container image for both arm64 and amd64 and
then deploy it to the OCI server, with no manual step. Pull requests SHALL NOT publish or deploy.

#### Scenario: Merge
- **WHEN** a pull request is merged to `main` and its checks pass
- **THEN** a new image is published and the server is running it within the same workflow run

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** checks run but nothing is published or deployed

#### Scenario: Failing checks
- **WHEN** a check fails on `main`
- **THEN** nothing is published or deployed

### Requirement: Deploys never run code from the repo's CI on the server
The server SHALL only ever be reached by CI through an SSH key that the server restricts to one fixed
deploy command. No CI runner SHALL be installed on the server, because the repository is public.

#### Scenario: Deploy key misuse
- **WHEN** someone holding the deploy key asks the server to run any other command
- **THEN** the server runs only the fixed deploy command

### Requirement: Unhealthy releases roll back
A deploy SHALL keep a new image only if the app reports healthy within 2 minutes. Otherwise it SHALL
restore the previous image, record the failed image so it is not retried, and report the deploy as
failed.

#### Scenario: Broken release
- **WHEN** a new image never becomes healthy
- **THEN** the previous image is running again, the deploy run fails, and the failed image is listed as bad

#### Scenario: Nothing new
- **WHEN** a deploy runs and the published image is the one already running
- **THEN** nothing is restarted and the deploy succeeds

### Requirement: Served at its own HTTPS address
The app SHALL be reachable at `https://commute.tds-hub.duckdns.org` through the server's shared Caddy,
with a certificate Caddy obtains and renews. The app container SHALL expose no port on the host.

#### Scenario: Visit
- **WHEN** the owner opens `https://commute.tds-hub.duckdns.org`
- **THEN** the page loads over HTTPS with a valid certificate

#### Scenario: No direct port
- **WHEN** the server's open ports are listed
- **THEN** the app has no port of its own; only Caddy's 80 and 443 are public

### Requirement: Password protected
Every path except `/healthz` SHALL require HTTP basic authentication with the owner's username and
password. The password SHALL be stored only as a bcrypt hash on the server, never in a repository.

#### Scenario: No credentials
- **WHEN** someone requests the page without credentials
- **THEN** they get 401 and no app content

#### Scenario: Correct credentials
- **WHEN** the owner signs in with the right username and password
- **THEN** the page loads and its data requests succeed without asking again

#### Scenario: Health check
- **WHEN** an uptime monitor requests `/healthz` without credentials
- **THEN** it gets the health response, which contains no commute data

### Requirement: Repeated failed logins are banned
An IP address that fails basic authentication 5 times within 10 minutes SHALL be blocked from the
server's web ports for 1 hour. The ban SHALL take effect for traffic to the Docker-hosted Caddy, and
SHALL not affect SSH access rules or other IPs.

#### Scenario: Password guessing
- **WHEN** one IP gets 5 failed logins within 10 minutes
- **THEN** its further requests to ports 80 and 443 are dropped for 1 hour

#### Scenario: Owner mistypes once
- **WHEN** the owner gets the password wrong twice and then right
- **THEN** they are signed in and not banned

#### Scenario: Ban expires
- **WHEN** an hour has passed since a ban
- **THEN** that IP can reach the site again

### Requirement: Secrets live only on the server
The RTT refresh token, the TfL app key and the basic-auth hash SHALL be stored only in files on the
server readable by the owner's account alone. GitHub SHALL hold only the deploy host and deploy key.

#### Scenario: Repository and CI
- **WHEN** the repository, its CI configuration, CI logs and the published image are inspected
- **THEN** none of the RTT token, TfL key or password hash appear

### Requirement: Shares the server without disturbing other apps
Deploying this app SHALL NOT restart or change any of the other apps on the server. The container
SHALL run as a non-root user with a read-only filesystem and a memory limit.

#### Scenario: Deploy alongside others
- **WHEN** this app is deployed
- **THEN** the other apps' containers keep running, and only this app's container is replaced

### Requirement: Verified against the real APIs after deploy
After the first deploy, the app on the server SHALL be checked against the real Realtime Trains and
TfL APIs, and real responses recorded there SHALL be added to the test fixtures.

#### Scenario: First live check
- **WHEN** the first deploy succeeds
- **THEN** the owner sees live trains and Tube status on the page, and `/healthz` reports a recent successful call to each API
