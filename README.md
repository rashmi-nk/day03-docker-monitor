# Day 03 — Docker Container Monitor

A CLI tool that connects to Docker, inspects all running containers,
flags unhealthy or stopped ones with colour-coded severity levels,
optionally auto-restarts critical containers, and saves a CSV report.

## Install

```bash
pip install docker rich
```

## Usage

```bash
# Monitor running containers
python docker_monitor.py

# Include stopped containers
python docker_monitor.py --all

# Auto-restart any CRITICAL containers
python docker_monitor.py --restart

# Custom report filename
python docker_monitor.py --output my_report.csv

# Full run — all containers + auto-restart
python docker_monitor.py --all --restart
```

## Sample output

```
╭─────────────────────────────────────────────────────────────────────╮
│         Docker Container Status — 2026-06-26 09:15:42              │
├──────────────────────┬──────────────────────┬──────────┬──────────┤
│ Container            │ Image                │ Status   │ Severity │
├──────────────────────┼──────────────────────┼──────────┼──────────┤
│ postgres             │ postgres:15          │ running  │ ✔ OK     │
│ redis                │ redis:alpine         │ running  │ ✔ OK     │
│ api-server ↺         │ myapp:latest         │ exited   │ ✘ CRIT.  │
╰──────────────────────┴──────────────────────┴──────────┴──────────╯
  2 OK  0 WARNING  1 CRITICAL — 3 containers total
```

## Severity levels

| Severity | Condition |
|----------|-----------|
| OK | Running + healthy (or no healthcheck) |
| WARNING | Running + starting / paused / restarting |
| CRITICAL | Running + unhealthy / exited / dead |

## Skills learned

- `docker` Python SDK — `from_env()`, `containers.list()`, `container.reload()`
- `container.attrs` — accessing raw Docker inspect data
- `rich` library — `Table`, `Text`, colour markup in terminal
- Health state vs run state — two separate Docker concepts
- `--restart` pattern — inspect → act → re-inspect

## Files

| File | Purpose |
|------|---------|
| `docker_monitor.py` | Main script |
| `container_report.csv` | Auto-generated status report |
