# eil-mission-control

Claude Code plugin: a client for the Mission Control orchestrator HTTP API.
Start missions, trains and sweeps, poll runs, read findings and the reasoning
behind them, and record the human decision. The orchestrator server runs
separately; this plugin only talks to it over HTTP.

German version: [README.de.md](README.de.md).

## Install

```
/plugin install eil-mission-control --marketplace EmergentInteractionLab/eil-mission-control-plugin
```

Older Claude Code versions (before 2.1.275):

```
/plugin marketplace add EmergentInteractionLab/eil-mission-control-plugin
/plugin install eil-mission-control@eil-mission-control-marketplace
```

## Configure

The plugin asks for two values when you enable it.

- api_url: base URL of the server, default `http://127.0.0.1:8080`. Only
  http and https URLs are accepted.
- api_key: sent as `Authorization: Bearer <key>`. Marked sensitive, so it is
  kept in the system keychain. Leave it empty if your server needs no key.

The MCP server reads them from the `CLAUDE_PLUGIN_OPTION_API_URL` and
`CLAUDE_PLUGIN_OPTION_API_KEY` environment variables that Claude Code sets
from these options. As a fallback it also reads `MISSION_CONTROL_URL` and
`MISSION_CONTROL_KEY`. The key never appears in tool output or error text.

## Tools

| Tool | Endpoint |
| --- | --- |
| mission_run | POST /mission/run |
| train_run | POST /mission/train/{name} |
| sweep_run | POST /mission/sweep |
| run_status | GET /mission/runs/{id} |
| runs_list | GET /mission/runs |
| trains_list | GET /mission/trains |
| run_findings | GET /mission/findings |
| run_why | GET /mission/runs/{id}/why |
| run_review | POST /mission/runs/{id}/review |
| run_decision | POST /mission/runs/{id}/decision |
| run_export | GET /mission/runs/{id}/export/{fmt} |

Runs are asynchronous: a start call returns a run id, then poll run_status
with pauses. run_decision records approve or reject and must only be called
after the human explicitly confirmed it; the call
then carries `confirmed_by_user: true`, and the server-side tool refuses it
without that flag.

## CLI

```
scripts/mission-control list-trains
scripts/mission-control run "text to review" [--train NAME]
scripts/mission-control status RUN_ID
```

## Privacy

The plugin sends requests only to the Mission Control URL you configure (by
default a server on the same machine, `127.0.0.1:8080`). Those requests carry
the task texts, review objects and decisions you start from Claude Code. The
plugin stores nothing, collects no telemetry and contacts no other host. It
refuses HTTP redirects, and it refuses to send the API key over plain http to
a host that is not local. The key is kept in the system keychain and never
appears in tool output or error text. What the orchestrator does with a task,
for example which model endpoint it uses, is configured on that server.

## Tests

```
cd eil-mission-control && python3 -m pytest tests -q
```

The tests run against a local fake HTTP server. Python 3, standard library
only.

License: MIT.
