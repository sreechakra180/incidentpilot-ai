"""CLI entry point: `incidentpilot init`, `incidentpilot connect`, `incidentpilot monitor`, `incidentpilot status`."""
from __future__ import annotations

import argparse
import platform
import socket
import sys

from incidentpilot import __version__
from incidentpilot.collector import AgentRunner
from incidentpilot.config import DEFAULT_CONFIG_PATH, AgentConfig
from incidentpilot.uploader import TelemetryUploader


def cmd_init(args) -> int:
    non_interactive = bool(args.app)
    default_url = args.server or "http://localhost:8000"
    api_url = args.server or (default_url if non_interactive else (input(f"IncidentPilot Server URL [{default_url}]: ").strip() or default_url))
    app_name = args.app or input("Application name [my-local-app]: ").strip() or "my-local-app"
    env = args.env or ("local" if non_interactive else (input("Environment [local]: ").strip() or "local"))
    runtime = args.runtime or ("python" if non_interactive else (input("Runtime (python/node/go/java) [python]: ").strip() or "python"))
    procs_raw = args.processes if args.processes is not None else ("" if non_interactive else input("Process names to monitor (comma-separated, optional): ").strip())
    logs_raw = args.logs if args.logs is not None else ("" if non_interactive else input("Log file paths to tail (comma-separated, optional): ").strip())

    cfg = AgentConfig(
        api_url=api_url.rstrip("/"),
        ingestion_token=args.token or "",
        application_name=app_name,
        environment=env,
        runtime=runtime,
        interval_seconds=args.interval,
        process_names=[p.strip() for p in procs_raw.split(",") if p.strip()],
        log_paths=[p.strip() for p in logs_raw.split(",") if p.strip()],
    )
    path = cfg.save()
    print(f"Saved configuration to {path} (agent_id={cfg.agent_id})")
    print("Next: run `incidentpilot connect` with your one-time enrollment token, then `incidentpilot monitor`.")
    return 0


def cmd_connect(args) -> int:
    if not DEFAULT_CONFIG_PATH.exists():
        print("Agent not initialized. Run `incidentpilot init` first.", file=sys.stderr)
        return 1
    cfg = AgentConfig.load()
    if args.server:
        cfg.api_url = args.server.rstrip("/")
    enroll_tok = args.enrollment_token or input("One-time Enrollment Token (ipe_...): ").strip()
    if not enroll_tok:
        print("Enrollment token is required.", file=sys.stderr)
        return 1

    up = TelemetryUploader(cfg.api_url)
    res = up.post("/api/agent/enroll", {
        "enrollment_token": enroll_tok,
        "agent_id": cfg.agent_id,
        "application_name": cfg.application_name,
        "hostname": socket.gethostname(),
        "os_platform": f"{platform.system()} {platform.release()}",
        "agent_version": __version__,
        "environment": cfg.environment,
        "runtime": cfg.runtime,
        "monitored_processes": cfg.process_names,
        "monitored_log_paths": cfg.log_paths,
    }, auth_required=False)

    if not res or res.get("error"):
        print(f"Enrollment failed: {res}", file=sys.stderr)
        return 1

    cfg.access_token = res["access_token"]
    cfg.refresh_token = res["refresh_token"]
    cfg.agent_id = res["agent_id"]
    cfg.save()
    print(f"Enrolled agent {cfg.agent_id} for application '{cfg.application_name}' (project #{res['project_id']}).")
    print("Run `incidentpilot monitor` to start streaming telemetry.")
    return 0


def cmd_monitor(_args) -> int:
    if not DEFAULT_CONFIG_PATH.exists():
        print("Agent not configured. Run `incidentpilot init` first.", file=sys.stderr)
        return 1
    cfg = AgentConfig.load()
    if not cfg.access_token and not cfg.ingestion_token:
        print("Agent not enrolled. Run `incidentpilot connect` first.", file=sys.stderr)
        return 1
    AgentRunner(cfg).run_forever()
    return 0


def cmd_status(_args) -> int:
    if not DEFAULT_CONFIG_PATH.exists():
        print("Not initialized.")
        return 0
    cfg = AgentConfig.load()
    auth_mode = "enrolled (JWT)" if cfg.access_token else ("ingestion token" if cfg.ingestion_token else "not enrolled")
    print(f"Agent ID:  {cfg.agent_id}\nServer:    {cfg.api_url}\nApp:       {cfg.application_name} ({cfg.environment})")
    print(f"Auth:      {auth_mode}\nInterval:  {cfg.interval_seconds}s\nProcs:     {cfg.process_names}\nLogs:      {cfg.log_paths}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="incidentpilot", description="IncidentPilot AI local monitoring agent")
    p.add_argument("--version", action="version", version=f"incidentpilot-agent {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Configure local application monitoring")
    p_init.add_argument("--server", default=None, help="IncidentPilot API URL (e.g. https://api.incidentpilot.ai)")
    p_init.add_argument("--token", default=None, help="Optional static ingestion token (ip_...)")
    p_init.add_argument("--app", default=None)
    p_init.add_argument("--env", default=None)
    p_init.add_argument("--runtime", default=None)
    p_init.add_argument("--processes", default=None)
    p_init.add_argument("--logs", default=None)
    p_init.add_argument("--interval", type=int, default=15)
    p_init.set_defaults(func=cmd_init)

    p_conn = sub.add_parser("connect", help="Enroll this agent using a one-time enrollment token")
    p_conn.add_argument("--server", default=None)
    p_conn.add_argument("--enrollment-token", default=None)
    p_conn.set_defaults(func=cmd_connect)

    p_mon = sub.add_parser("monitor", help="Start collecting and uploading telemetry")
    p_mon.set_defaults(func=cmd_monitor)

    p_stat = sub.add_parser("status", help="Show local agent configuration")
    p_stat.set_defaults(func=cmd_status)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
