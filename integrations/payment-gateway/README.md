# payment-gateway

Razorpay checkout from the app

| What | Where |
|---|---|
| Config (app ids, hosts, steps, sanity rules) | `integration.yaml` |
| Run sanity (Windows) | `.\run.ps1` |
| Run sanity (macOS/Linux) | `./run.sh` |
| Recorded sessions | `../../sessions/payment-gateway/<timestamp>_<platform>_<device>/` |
| Last result | `../../sessions/payment-gateway/LATEST.txt` |

Each session folder contains `flows.jsonl`, `flows/*.json` (one per request/response),
`session.har`, `summary.md` and `sanity.json`.
