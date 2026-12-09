# upstream-access Specification

## Purpose

Governs how the app talks to Realtime Trains and TfL: keeping credentials on the server, staying
within rate limits however many pages are open, and serving the last good data when an upstream fails.

## Requirements

### Requirement: Credentials stay on the server
The RTT refresh token and the TfL app key SHALL be read from environment variables only. They SHALL
never be sent to the browser, written to logs, or committed to the repository. The app SHALL refuse to
start if the RTT refresh token is missing.

#### Scenario: Page source
- **WHEN** the page and every response the browser receives are inspected
- **THEN** neither credential, nor any RTT access token, appears in them

#### Scenario: Missing RTT token
- **WHEN** the app starts without an RTT refresh token
- **THEN** it exits with an error naming the missing variable, without printing any secret

#### Scenario: Missing TfL key
- **WHEN** the app starts without a TfL app key
- **THEN** it starts and calls TfL anonymously, and logs a warning

### Requirement: RTT access tokens are obtained from the refresh token
The system SHALL exchange the RTT refresh token for an access token, use it until shortly before it
expires, and obtain a new one before then. A rejected access token SHALL trigger one fresh exchange
and one retry.

#### Scenario: Token renewal
- **WHEN** the current access token is within 2 minutes of its expiry
- **THEN** the next RTT call first obtains a new access token

#### Scenario: Rejected token
- **WHEN** RTT rejects an access token with 401
- **THEN** the system obtains a new access token and retries the call once

### Requirement: Upstream calls do not depend on the number of open pages
Upstream calls SHALL be made from a shared server-side cache. Any number of open pages SHALL cause the
same upstream traffic as one. At most one call per upstream resource SHALL be in flight at a time.

#### Scenario: Three open tabs
- **WHEN** three browsers request departures within the same 30 seconds
- **THEN** RTT is called at most once for that direction in that period

### Requirement: RTT usage stays well under the free-tier limit
The system SHALL make no more than 6 RTT requests in any 60-second period, counting token exchanges,
departures and calling points. When that budget is spent, it SHALL serve cached data marked stale
instead of calling RTT.

#### Scenario: Budget spent
- **WHEN** 6 RTT requests have been made in the last 60 seconds and another is needed
- **THEN** no request is made and the cached data is returned marked stale

#### Scenario: Rate limited by RTT
- **WHEN** RTT returns 429 with Retry-After of 20 seconds
- **THEN** no RTT request is made for 20 seconds and cached data is served marked stale

### Requirement: Cache lifetimes
Departures SHALL be refreshed from RTT at most every 30 seconds, Tube status from TfL at most every 60
seconds, and calling points for a train at most every 2 minutes.

#### Scenario: Departures cache
- **WHEN** departures were fetched 10 seconds ago
- **THEN** a new request is answered from the cache without calling RTT

### Requirement: Upstreams are polled only while the page is in use
The system SHALL call upstreams only in response to page requests. With no page requests, it SHALL make
no upstream calls.

#### Scenario: Page closed
- **WHEN** no page has requested data for 5 minutes
- **THEN** no calls are made to RTT or TfL in that time

### Requirement: Last good data is kept when an upstream fails
When an upstream call fails (network error, timeout, 5xx, 429 or malformed response), the system SHALL
return the last good data with its original fetch time and a stale flag, plus a short error
description. If there is no last good data, it SHALL return an error state.

#### Scenario: TfL down
- **WHEN** TfL times out and status was fetched successfully 3 minutes ago
- **THEN** the 3-minute-old status is returned marked stale with its original fetch time

#### Scenario: First call fails
- **WHEN** RTT fails and nothing has been fetched yet
- **THEN** the departures response is an error state saying train times are unavailable

### Requirement: Every data response says how fresh it is
Every departures, calling-points and Tube status response to the browser SHALL include when its data
was fetched from the upstream and whether it is stale.

#### Scenario: Fresh response
- **WHEN** departures are returned straight after a successful RTT call
- **THEN** the response carries that call's time and is not marked stale

### Requirement: Health endpoint
The system SHALL expose `/healthz`, which answers without calling any upstream and reports the app as
up, plus the time of the last successful call to each upstream.

#### Scenario: Health check
- **WHEN** `/healthz` is requested
- **THEN** it returns 200 with the last success time for RTT and TfL (or none), and makes no upstream call

### Requirement: API versions are pinned
RTT requests SHALL send a fixed API version, so a new RTT release cannot change response shapes
unannounced.

#### Scenario: Version header
- **WHEN** any RTT request is made
- **THEN** it carries the pinned version
