# kyc-provider

Digio eKYC / Aadhaar verification

| What | Where |
|---|---|
| Config (app ids, hosts, steps, sanity rules) | `integration.yaml` |
| Run sanity (Windows) | `.\run.ps1` |
| Run sanity (macOS/Linux) | `./run.sh` |
| Recorded sessions | `../../sessions/kyc-provider/<timestamp>_<platform>_<device>/` |
| Last result | `../../sessions/kyc-provider/LATEST.txt` |

Each session folder contains `flows.jsonl`, `flows/*.json` (one per request/response),
`session.har`, `summary.md` and `sanity.json`.
