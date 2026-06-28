#!/usr/bin/env python3
"""
Day 03: Docker Container Monitor
==================================
Connects to Docker on your local machine, inspects all containers,
flags unhealthy/stopped ones, optionally auto-restarts them,
and saves a timestamped status report to CSV.

Usage:
    python docker_monitor.py
    python docker_monitor.py --all          # include stopped containers
    python docker_monitor.py --restart      # auto-restart unhealthy containers
    python docker_monitor.py --output my_report.csv
"""

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

try:
    import docker
    from docker.errors import DockerException
    DOCKER_AVAILABLE = True
except ImportError:
    DOCKER_AVAILABLE = False

try:
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text
    from rich import box
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False


# ── status helpers ──────────────────────────────────────────────────────────

def get_health_status(container) -> str:
    """
    Extract health status from container inspect data.
    Docker containers can have: healthy, unhealthy, starting, none.
    The 'Status' field covers: running, exited, paused, restarting, dead.
    """
    try:
        health = container.attrs.get("State", {}).get("Health", {})
        if health:
            return health.get("Status", "none")
    except Exception:
        pass
    return "none"


def get_uptime(container) -> str:
    """Parse container start time and return a human-readable uptime string."""
    try:
        started = container.attrs["State"].get("StartedAt", "")
        if not started or started.startswith("0001"):
            return "—"
        # Docker gives ISO8601 with nanoseconds — trim to microseconds
        started = started[:26] + "Z"
        started_dt = datetime.strptime(started, "%Y-%m-%dT%H:%M:%S.%fZ")
        delta = datetime.utcnow() - started_dt
        total_seconds = int(delta.total_seconds())
        if total_seconds < 0:
            return "—"
        days    = total_seconds // 86400
        hours   = (total_seconds % 86400) // 3600
        minutes = (total_seconds % 3600) // 60
        if days > 0:
            return f"{days}d {hours}h"
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"
    except Exception:
        return "—"


def get_ports(container) -> str:
    """Return a compact string of exposed port mappings."""
    try:
        ports = container.ports
        if not ports:
            return "—"
        mappings = []
        for container_port, host_bindings in ports.items():
            if host_bindings:
                for binding in host_bindings:
                    mappings.append(f"{binding['HostPort']}→{container_port}")
            else:
                mappings.append(container_port)
        return ", ".join(mappings[:3])   # cap at 3 to keep table readable
    except Exception:
        return "—"


def classify_status(status: str, health: str) -> str:
    """
    Combine Docker status + health into a single severity classification.
    Returns: OK | WARNING | CRITICAL
    """
    if status == "running" and health in ("healthy", "none"):
        return "OK"
    if status == "running" and health == "starting":
        return "WARNING"
    if status == "running" and health == "unhealthy":
        return "CRITICAL"
    if status in ("exited", "dead"):
        return "CRITICAL"
    if status in ("paused", "restarting"):
        return "WARNING"
    return "WARNING"


# ── core inspection ─────────────────────────────────────────────────────────

def inspect_containers(client, include_all: bool = False) -> list[dict]:
    """
    Fetch all containers from Docker and return a list of status dicts.
    include_all=True shows stopped containers too (like docker ps -a).
    """
    containers = client.containers.list(all=include_all)
    results = []

    for c in containers:
        c.reload()   # refresh attrs to get latest health state
        status  = c.status          # running / exited / paused / restarting
        health  = get_health_status(c)
        severity = classify_status(status, health)

        results.append({
            "name":      c.name,
            "image":     c.image.tags[0] if c.image.tags else c.image.short_id,
            "status":    status,
            "health":    health,
            "severity":  severity,
            "uptime":    get_uptime(c),
            "ports":     get_ports(c),
            "id":        c.short_id,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "_container": c,         # keep ref for restart; stripped before CSV
        })

    # Sort: CRITICAL first, then WARNING, then OK
    order = {"CRITICAL": 0, "WARNING": 1, "OK": 2}
    results.sort(key=lambda r: order.get(r["severity"], 3))
    return results


# ── auto-restart ────────────────────────────────────────────────────────────

def restart_unhealthy(results: list[dict]) -> list[str]:
    """
    Restart any container classified as CRITICAL.
    Returns list of container names that were restarted.
    """
    restarted = []
    for r in results:
        if r["severity"] == "CRITICAL":
            try:
                c = r["_container"]
                print(f"  Restarting {r['name']}…", end=" ", flush=True)
                c.restart(timeout=10)
                print("done.")
                restarted.append(r["name"])
            except Exception as e:
                print(f"failed — {e}")
    return restarted


# ── display ─────────────────────────────────────────────────────────────────

def print_rich_table(results: list[dict], restarted: list[str]) -> None:
    """Render a colour-coded table using the Rich library."""
    console = Console()

    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold white",
        title=f"Docker Container Status — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        title_style="bold white",
    )

    table.add_column("Container",  style="white",  min_width=20)
    table.add_column("Image",      style="cyan",   min_width=20)
    table.add_column("Status",     min_width=10)
    table.add_column("Health",     min_width=10)
    table.add_column("Uptime",     min_width=8)
    table.add_column("Ports",      min_width=16)
    table.add_column("Severity",   min_width=9)

    severity_style = {
        "OK":       ("✔", "green"),
        "WARNING":  ("⚠", "yellow"),
        "CRITICAL": ("✘", "red"),
    }

    for r in results:
        icon, color = severity_style.get(r["severity"], ("?", "white"))
        was_restarted = " ↺" if r["name"] in restarted else ""

        table.add_row(
            f"{r['name']}{was_restarted}",
            r["image"],
            Text(r["status"],   style=color),
            Text(r["health"],   style=color),
            r["uptime"],
            r["ports"],
            Text(f"{icon} {r['severity']}", style=f"bold {color}"),
        )

    console.print(table)

    # Summary line
    ok       = sum(1 for r in results if r["severity"] == "OK")
    warn     = sum(1 for r in results if r["severity"] == "WARNING")
    critical = sum(1 for r in results if r["severity"] == "CRITICAL")
    console.print(
        f"  [green]{ok} OK[/green]  "
        f"[yellow]{warn} WARNING[/yellow]  "
        f"[red]{critical} CRITICAL[/red]  "
        f"— {len(results)} containers total"
    )
    if restarted:
        console.print(f"  [cyan]Restarted: {', '.join(restarted)}[/cyan]")
    console.print()


def print_plain_table(results: list[dict], restarted: list[str]) -> None:
    """Fallback plain-text table when Rich is not installed."""
    col = {"name": 22, "image": 22, "status": 12, "health": 10, "uptime": 8, "sev": 10}
    header = (
        f"{'CONTAINER':<{col['name']}} {'IMAGE':<{col['image']}} "
        f"{'STATUS':<{col['status']}} {'HEALTH':<{col['health']}} "
        f"{'UPTIME':<{col['uptime']}} {'SEVERITY':<{col['sev']}}"
    )
    sep = "─" * len(header)

    print(f"\n  Docker Container Status — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(sep)
    print(header)
    print(sep)

    icons = {"OK": "✔", "WARNING": "⚠", "CRITICAL": "✘"}
    for r in results:
        tag = " ↺" if r["name"] in restarted else ""
        print(
            f"{(r['name']+tag):<{col['name']}} {r['image']:<{col['image']}} "
            f"{r['status']:<{col['status']}} {r['health']:<{col['health']}} "
            f"{r['uptime']:<{col['uptime']}} "
            f"{icons.get(r['severity'],'')} {r['severity']:<{col['sev']-2}}"
        )

    print(sep)
    ok       = sum(1 for r in results if r["severity"] == "OK")
    critical = sum(1 for r in results if r["severity"] == "CRITICAL")
    print(f"  {ok}/{len(results)} containers healthy  ·  {critical} critical\n")


# ── CSV report ──────────────────────────────────────────────────────────────

def save_csv(results: list[dict], path: str) -> None:
    fieldnames = [
        "timestamp", "name", "id", "image", "status",
        "health", "severity", "uptime", "ports",
    ]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)
    print(f"  Report saved → {path}\n")


# ── main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Monitor Docker containers and flag unhealthy ones."
    )
    parser.add_argument("--all",     action="store_true",
                        help="Include stopped containers (like docker ps -a)")
    parser.add_argument("--restart", action="store_true",
                        help="Auto-restart CRITICAL containers")
    parser.add_argument("--output",  default="container_report.csv",
                        help="CSV output file (default: container_report.csv)")
    args = parser.parse_args()

    # Dependency check
    if not DOCKER_AVAILABLE:
        print("\n[ERROR] docker SDK not installed.")
        print("  Run: pip install docker")
        sys.exit(1)

    # Connect to Docker
    try:
        client = docker.from_env()
        client.ping()   # fails fast if Docker Desktop isn't running
    except DockerException as e:
        print(f"\n[ERROR] Cannot connect to Docker: {e}")
        print("  Make sure Docker Desktop is running, then try again.")
        sys.exit(1)

    print(f"\nConnected to Docker. Inspecting containers…\n")

    results = inspect_containers(client, include_all=args.all)

    if not results:
        print("  No containers found.")
        print("  Tip: use --all to include stopped containers.\n")
        return

    restarted = []
    if args.restart:
        critical = [r for r in results if r["severity"] == "CRITICAL"]
        if critical:
            print(f"  Auto-restarting {len(critical)} CRITICAL container(s)…")
            restarted = restart_unhealthy(results)
            print()
            # Re-inspect after restart so table shows updated state
            results = inspect_containers(client, include_all=args.all)
        else:
            print("  No CRITICAL containers — nothing to restart.\n")

    # Display
    if RICH_AVAILABLE:
        print_rich_table(results, restarted)
    else:
        print_plain_table(results, restarted)

    # Save report
    save_csv(results, args.output)


if __name__ == "__main__":
    main()
