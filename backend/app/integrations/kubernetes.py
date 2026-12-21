"""Kubernetes connector: read-only view of the workloads in one namespace, through the REST API.

Needs only `get`/`list` on pods, events, deployments, replicasets, statefulsets and (optional) pod metrics.
It never reads Secrets or ConfigMaps and never writes; environment values are only used to find which
other workload they point at, and are not stored.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app.integrations.connector import Connector

WAITING_PROBLEMS = {"CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "InvalidImageName", "CreateContainerConfigError",
                    "CreateContainerError", "RunContainerError"}
RECENT = timedelta(minutes=10)  # how long a past OOM kill still counts as a current problem
GRACE = timedelta(seconds=60)  # normal scheduling / start-up time before "not ready" is a problem
EVENT_LOOKBACK = timedelta(hours=1)
REVISION = "deployment.kubernetes.io/revision"
_SUFFIX = {"n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12,
           "Ki": 2 ** 10, "Mi": 2 ** 20, "Gi": 2 ** 30, "Ti": 2 ** 40}


def quantity(text: str) -> float:
    """Kubernetes resource quantity ('250m', '128Mi', '1e3') as a number."""
    m = re.fullmatch(r"([0-9.]+(?:[eE][+-]?\d+)?)([a-zA-Z]*)", str(text))
    if not m or m[2] not in _SUFFIX:
        raise ValueError(f"unknown quantity {text!r}")
    return float(m[1]) * _SUFFIX[m[2]]


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def image_version(image: str) -> str:
    """Tag of an image reference, or the start of its digest."""
    name, _, digest = image.partition("@")
    tag = name.rsplit("/", 1)[-1].partition(":")[2]
    return tag or (digest[:19] if digest else "latest")


def _pod_problems(pod: dict, now: datetime) -> list[dict]:
    out, st = [], pod.get("status") or {}
    name = pod["metadata"]["name"]
    for c in [*(st.get("initContainerStatuses") or []), *(st.get("containerStatuses") or [])]:
        obj = f"pod/{name} container {c['name']}"
        state = c.get("state") or {}
        waiting = state.get("waiting") or {}
        died = state.get("terminated") or (c.get("lastState") or {}).get("terminated") or {}
        finished = _time(died.get("finishedAt"))
        if died.get("reason") == "OOMKilled" and finished and now - finished <= RECENT:
            out.append({"reason": "OOMKilled", "object": obj, "since": finished.isoformat(),
                        "message": f"Killed for exceeding its memory limit (exit code {died.get('exitCode')}), "
                                   f"{c.get('restartCount', 0)} restarts"})
        elif waiting.get("reason") in WAITING_PROBLEMS:
            exited = f"Last exit code {died['exitCode']}, {c.get('restartCount', 0)} restarts. " if "exitCode" in died else ""
            out.append({"reason": waiting["reason"], "object": obj, "since": finished.isoformat() if finished else None,
                        "message": (exited + (waiting.get("message") or ""))[:400]})
    if out:
        return out
    for cond in st.get("conditions") or []:
        changed = _time(cond.get("lastTransitionTime"))
        if cond.get("status") != "False" or not changed or now - changed < GRACE:
            continue
        if cond["type"] == "PodScheduled":
            return [{"reason": "Unschedulable", "object": f"pod/{name}", "since": changed.isoformat(),
                     "message": (cond.get("message") or "")[:400]}]
        if cond["type"] == "Ready" and st.get("phase") == "Running":
            out.append({"reason": "NotReady", "object": f"pod/{name}", "since": changed.isoformat(),
                        "message": (cond.get("message") or "Readiness probe failing")[:400]})
    return out


def _usage_pct(pods: list[dict], usage: dict[tuple[str, str], dict], resource: str) -> float | None:
    """Usage of the containers that declare a limit, as a percentage of those limits."""
    used = limit = 0.0
    for pod in pods:
        for c in pod["spec"]["containers"]:
            cap = ((c.get("resources") or {}).get("limits") or {}).get(resource)
            now = usage.get((pod["metadata"]["name"], c["name"]), {}).get(resource)
            if cap and now:
                used, limit = used + quantity(now), limit + quantity(cap)
    return round(min(100.0, 100 * used / limit), 2) if limit else None


def _dependencies(name: str, template: dict, names: set[str]) -> list[str]:
    """Workloads this one is configured to call: their names appear as a host in its environment."""
    values = [e.get("value") or "" for c in template["spec"]["containers"] for e in c.get("env") or []]
    return sorted(n for n in names - {name} if any(re.search(rf"(?<![\w.-]){re.escape(n)}(?=[.:/]|$)", v) for v in values))


def check(c: Connector, config: dict) -> str:
    version = c.request("GET", "/version")["gitVersion"]
    n = len(c.request("GET", f"/apis/apps/v1/namespaces/{config['namespace']}/deployments")["items"])
    return f"Kubernetes {version} is reachable ({n} deployments in namespace {config['namespace']})"


def fetch(c: Connector, config: dict, state: dict) -> tuple[dict, dict]:
    """({"workloads": [...], "events": [...]}, new state). State remembers revisions and events already seen."""
    now, ns = datetime.now(timezone.utc), config["namespace"]

    def items(path: str, optional: bool = False, **params) -> list[dict]:
        return (c.request("GET", path, optional=optional, params=params) or {}).get("items") or []

    apps, core = f"/apis/apps/v1/namespaces/{ns}", f"/api/v1/namespaces/{ns}"
    workloads = [("Deployment", w) for w in items(f"{apps}/deployments")] + \
                [("StatefulSet", w) for w in items(f"{apps}/statefulsets")]
    replicasets, pods = items(f"{apps}/replicasets"), items(f"{core}/pods")
    usage = {(m["metadata"]["name"], ct["name"]): ct["usage"]
             for m in items(f"/apis/metrics.k8s.io/v1beta1/namespaces/{ns}/pods", optional=True) for ct in m["containers"]}

    def owner(obj: dict) -> tuple[str, str]:
        ref = next((r for r in obj["metadata"].get("ownerReferences") or [] if r.get("controller")), {})
        return ref.get("kind", ""), ref.get("name", "")

    rs_owner = {rs["metadata"]["name"]: owner(rs) for rs in replicasets}

    def workload_of(kind: str, name: str) -> tuple[str, str]:
        """Deployment/StatefulSet behind a pod, ReplicaSet or workload name; also for pods already deleted."""
        if kind == "Pod":
            parent = name.rsplit("-", 1)[0]
            kind, name = ("ReplicaSet", parent) if parent in rs_owner else ("StatefulSet", parent)
        return rs_owner.get(name, ("", "")) if kind == "ReplicaSet" else (kind, name)

    pods_of: dict[tuple[str, str], list[dict]] = {}
    for pod in pods:
        if pod["metadata"].get("deletionTimestamp"):
            continue  # being replaced: its past crashes and usage no longer describe the workload
        kind, name = owner(pod)
        pods_of.setdefault(rs_owner.get(name, ("", "")) if kind == "ReplicaSet" else (kind, name), []).append(pod)

    names = {w["metadata"]["name"] for _, w in workloads}
    seen_revisions, revisions, out = state.get("revisions") or {}, {}, []
    for kind, w in workloads:
        name, spec, st = w["metadata"]["name"], w["spec"], w.get("status") or {}
        mine, image = pods_of.get((kind, name), []), spec["template"]["spec"]["containers"][0]["image"]
        desired, ready = spec.get("replicas", 1), st.get("readyReplicas") or 0
        problems = [p for pod in mine for p in _pod_problems(pod, now)] if desired else []
        item = {"name": name, "kind": kind, "namespace": ns, "image": image, "version": image_version(image),
                "desired": desired, "ready": ready, "problems": problems[:10],
                "restarts": sum(cs.get("restartCount", 0) for pod in mine for cs in (pod.get("status") or {}).get("containerStatuses") or []),
                "cpu": _usage_pct(mine, usage, "cpu"), "memory": _usage_pct(mine, usage, "memory"),
                "dependencies": _dependencies(name, spec["template"], names), "observed_at": now.isoformat(), "release": None}
        revision = (w["metadata"].get("annotations") or {}).get(REVISION)
        if revision:
            revisions[name] = revision
            if seen_revisions.get(name) != revision:
                history = sorted((rs for rs in replicasets if rs_owner[rs["metadata"]["name"]] == (kind, name)),
                                 key=lambda rs: int((rs["metadata"].get("annotations") or {}).get(REVISION, 0)))
                previous = history[-2]["spec"]["template"]["spec"]["containers"][0]["image"] if len(history) > 1 else None
                before = f"{image_version(previous)} rev {history[-2]['metadata']['annotations'][REVISION]}" if previous else None
                cause = (w["metadata"].get("annotations") or {}).get("kubernetes.io/change-cause")
                changed = "First revision" if previous is None else f"Image {previous} -> {image}" if previous != image \
                    else "Pod template changed, same image"
                # A rollback reuses an old ReplicaSet, so its creation time is only right for a new revision.
                created = _time(history[-1]["metadata"]["creationTimestamp"]) if history else now
                item["release"] = {"version": f"{image_version(image)} rev {revision}", "previous_version": before,
                                   "at": now if name in seen_revisions and now - created > RECENT else created,
                                   "summary": f"Revision {revision}: {cause or changed}"}
        out.append(item)

    seen_events, events_now, events = state.get("events") or {}, {}, []
    for ev in items(f"{core}/events", fieldSelector="type=Warning"):
        series = ev.get("series") or {}
        at = _time(series.get("lastObservedTime") or ev.get("lastTimestamp") or ev.get("eventTime") or ev["metadata"].get("creationTimestamp"))
        uid, count = ev["metadata"]["uid"], series.get("count") or ev.get("count") or 1
        events_now[uid] = count
        obj = ev["involvedObject"]
        target = workload_of(obj.get("kind", ""), obj.get("name", ""))[1]
        if target not in names or seen_events.get(uid) == count or not at or now - at > EVENT_LOOKBACK:
            continue
        events.append({"service": target, "timestamp": at, "level": "WARN",
                       "message": f"{ev.get('reason')}: {ev.get('message') or ''}",
                       "attributes": {"source": "kubernetes_event", "object": f"{obj.get('kind', '').lower()}/{obj.get('name')}",
                                      "reason": ev.get("reason"), "count": count}})
    return {"workloads": out, "events": events}, {"revisions": revisions, "events": events_now}
