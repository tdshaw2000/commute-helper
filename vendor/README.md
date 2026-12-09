# Vendored API descriptions

Used only by the contract tests (`tests/test_contracts.py`), which validate every fixture against
the schema of the endpoint it records. Neither file is loaded at runtime.

| File | Source | Taken |
|---|---|---|
| `rtt-openapi.yml` | <https://raw.githubusercontent.com/realtimetrains/api-specification/main/specification/main.yml> (OpenAPI 3.1, unmodified) | 2026-12-09 |
| `tfl-swagger.json` | <https://api.tfl.gov.uk/swagger/docs/v1> (Swagger 2.0), **subset** | 2026-12-09 |

The TfL file keeps only the two paths the app uses (`/Line/Mode/{modes}/Status`,
`/Line/Meta/Severity`) and the definitions they reference, copied verbatim, except that
`DisruptedRoute` and `StopPoint` are reduced to plain objects: they are only reachable through
`Disruption.affectedRoutes` / `affectedStops`, which the app never reads, and they make up most of
the full document's size.

Known gaps between the RTT description and real responses (from recorded samples): service times
come without a UTC offset (London local time), and `platform.forecast` is populated although the
description says it is unused. The contract tests check structure only; the offset case has its
own unit test.
