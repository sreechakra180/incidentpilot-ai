"""Connectors against recorded API shapes: what is stored, what opens an incident, and what must never leak."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import Anomaly, Deployment, Incident, Integration, LogRecord, MetricSample, Service
from app.database.session import session_scope
from app.services import connector_service, recovery_service
from app.services.analysis_service import run_investigation
from app.services.monitoring_engine import monitoring_engine
from tests.conftest import register_org

URL = "https://93.184.215.14"  # a public address literal: passes the SSRF policy without DNS; never contacted
SECRET = "s3cr3t-connector-token"


def iso(seconds_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")


@pytest.fixture(autouse=True)
def no_background(monkeypatch):
    monkeypatch.setattr(monitoring_engine, "dispatch_investigation", lambda _id: None)


@pytest.fixture(scope="module")
def headers(client):
    return {"Authorization": f"Bearer {register_org(client, 'connectors')['access_token']}"}


@pytest.fixture
def project(client, headers, request):
    res = client.post("/api/projects", headers=headers, json={"name": request.node.name[:100]})
    assert res.status_code == 201, res.text
    return res.json()["id"], headers


def add(client, project, kind, secret=SECRET, **config):
    pid, headers = project
    res = client.post(f"/api/projects/{pid}/integrations", headers=headers,
                      json={"kind": kind, "name": f"my-{kind}", "config": {"url": URL, **config}, "secret": secret})
    assert res.status_code == 201, res.text
    return res.json()


def server(routes: dict, seen: list | None = None) -> httpx.MockTransport:
    def handle(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        body = routes.get(req.url.path)
        body = body(req) if callable(body) else body
        return httpx.Response(404, json={}) if body is None else httpx.Response(200, json=body)
    return httpx.MockTransport(handle)


# ---------------- Kubernetes ----------------
def cluster(ready=1, pod_state=None, last_state=None, revision=1, image="shop/cart:1.0", restarts=0, usage="100Mi", events=()):
    def template(img):
        return {"spec": {"containers": [{"name": "cart", "image": img, "env": [{"name": "REDIS", "value": "redis-cart:6379"},
                                                                               {"name": "DB_PASSWORD", "value": "hunter2"}],
                                         "resources": {"limits": {"cpu": "200m", "memory": "200Mi"}}}]}}

    def rs(rev, img):
        return {"metadata": {"name": f"cart-{rev}", "creationTimestamp": iso(60 if rev == revision else 5000),
                             "annotations": {"deployment.kubernetes.io/revision": str(rev)},
                             "ownerReferences": [{"kind": "Deployment", "name": "cart", "controller": True}]},
                "spec": {"template": template(img)}}

    apps, core = "/apis/apps/v1/namespaces/shop", "/api/v1/namespaces/shop"
    return {
        "/version": {"gitVersion": "v1.34.1"},
        f"{apps}/deployments": {"items": [
            {"metadata": {"name": "cart", "annotations": {"deployment.kubernetes.io/revision": str(revision)}},
             "spec": {"replicas": 1, "template": template(image)}, "status": {"readyReplicas": ready}}]},
        f"{apps}/statefulsets": {"items": [
            {"metadata": {"name": "redis-cart"}, "spec": {"replicas": 1, "template": {"spec": {"containers": [
                {"name": "redis", "image": "redis:7"}]}}}, "status": {"readyReplicas": 1}}]},
        f"{apps}/replicasets": {"items": [rs(r, image if r == revision else "shop/cart:1.0") for r in range(1, revision + 1)]},
        f"{core}/pods": {"items": [{
            "metadata": {"name": f"cart-{revision}-abc", "ownerReferences": [{"kind": "ReplicaSet", "name": f"cart-{revision}", "controller": True}]},
            "spec": template(image)["spec"],
            "status": {"phase": "Running", "containerStatuses": [
                {"name": "cart", "restartCount": restarts, "state": pod_state or {"running": {}}, "lastState": last_state or {}}]}}]},
        "/apis/metrics.k8s.io/v1beta1/namespaces/shop/pods": {"items": [
            {"metadata": {"name": f"cart-{revision}-abc"}, "containers": [{"name": "cart", "usage": {"cpu": "50000000n", "memory": usage}}]}]},
        f"{core}/events": {"items": list(events)},
    }


OOM = {"terminated": {"reason": "OOMKilled", "exitCode": 137, "finishedAt": iso(20)}}


def test_kubernetes_oom_after_release_opens_incident_and_is_diagnosed(client, project, monkeypatch):
    item = add(client, project, "kubernetes", namespace="shop")
    pid, _ = project
    seen: list[httpx.Request] = []
    assert connector_service.poll(item["id"], server(cluster(), seen))["ok"]
    assert all(r.method == "GET" and r.headers["authorization"] == f"Bearer {SECRET}" for r in seen)
    with session_scope() as db:
        cart = db.scalar(select(Service).where(Service.project_id == pid, Service.name == "cart"))
        assert (cart.status, cart.is_simulated, cart.dependencies, cart.version) == ("healthy", False, ["redis-cart"], "1.0")
        assert "hunter2" not in json.dumps(cart.config)  # environment values are never stored
        sample = db.scalar(select(MetricSample).where(MetricSample.service_id == cart.id))
        assert (sample.cpu, sample.memory, sample.latency_ms) == (25.0, 50.0, None)
        assert not db.scalar(select(Incident.id).where(Incident.project_id == pid))

    event = {"metadata": {"uid": "e1"}, "involvedObject": {"kind": "Pod", "name": "cart-2-abc"}, "reason": "BackOff",
             "message": "Back-off restarting failed container", "lastTimestamp": iso(5), "count": 3}
    broken = cluster(ready=0, revision=2, image="shop/cart:2.0", restarts=4, last_state=OOM, events=[event],
                     pod_state={"waiting": {"reason": "CrashLoopBackOff", "message": "back-off 1m20s"}})
    opened = connector_service.poll(item["id"], server(broken))["opened"]
    assert len(opened) == 1
    # The same state again neither repeats the event nor opens a second incident
    assert connector_service.poll(item["id"], server(broken))["opened"] == []
    with session_scope() as db:
        cart = db.scalar(select(Service).where(Service.project_id == pid, Service.name == "cart"))
        assert cart.status == "down"
        assert len(list(db.scalars(select(LogRecord).where(LogRecord.service_id == cart.id)))) == 1
        releases = list(db.scalars(select(Deployment).where(Deployment.service_id == cart.id).order_by(Deployment.id)))
        assert [(d.version, d.previous_version, d.status) for d in releases] == [
            ("1.0 rev 1", None, "superseded"), ("2.0 rev 2", "1.0 rev 1", "active")]

    run_investigation(opened[0])
    with session_scope() as db:
        inc = db.get(Incident, opened[0])
        assert inc.title == "OOMKilled on cart"
        top = inc.reports[-1].hypotheses[0]
        assert top["target_service"] == "cart" and top["category"] == "memory", top
        assert any("1.0" in f and "2.0" in f for f in [top["description"], json.dumps(top)]), top  # the release is part of it
        assert not any(a.action_type != "config_recommendation" for a in inc.actions)  # a real workload is never changed

    # Verification asks the cluster again: a failing workload does not pass, a repaired one does
    real_poll, state = connector_service.poll, broken
    monkeypatch.setattr(connector_service, "poll", lambda i: real_poll(i, server(state)))
    assert not recovery_service.verify(opened[0])["recovered"]
    state = cluster(revision=3, image="shop/cart:2.1")
    pods = state["/api/v1/namespaces/shop/pods"]["items"]
    old = broken["/api/v1/namespaces/shop/pods"]["items"][0]
    pods.append({**old, "metadata": {**old["metadata"], "deletionTimestamp": iso()}})  # the crashed pod is still terminating
    assert recovery_service.verify(opened[0])["recovered"]


@pytest.mark.parametrize("waiting", ["ImagePullBackOff", "CreateContainerConfigError"])
def test_kubernetes_waiting_reason_is_reported(client, project, waiting):
    item = add(client, project, "kubernetes", namespace="shop")
    res = connector_service.poll(item["id"], server(cluster(ready=0, pod_state={"waiting": {"reason": waiting, "message": "x"}})))
    assert len(res["opened"]) == 1
    with session_scope() as db:
        inc = db.get(Incident, res["opened"][0])
        assert inc.category == "kubernetes_workload" and not inc.is_simulated


def test_kubernetes_without_metrics_server_or_after_workload_removal(client, project):
    item, routes = add(client, project, "kubernetes", namespace="shop"), cluster()
    routes.pop("/apis/metrics.k8s.io/v1beta1/namespaces/shop/pods")
    assert connector_service.poll(item["id"], server(routes))["ok"]
    routes["/apis/apps/v1/namespaces/shop/deployments"] = {"items": []}
    assert connector_service.poll(item["id"], server(routes))["ok"]
    with session_scope() as db:
        cart = db.scalar(select(Service).where(Service.project_id == project[0], Service.name == "cart"))
        assert "kubernetes" not in cart.config
        assert not db.scalar(select(MetricSample.id).where(MetricSample.service_id == cart.id))


# ---------------- log stores ----------------
def test_loki_stores_new_lines_once_and_advances_its_cursor(client, project):
    item, seen = add(client, project, "loki", tenant_id="team-a"), []
    t = int(datetime.now(timezone.utc).timestamp() * 1e9) - 10 ** 9
    result = [{"stream": {"service_name": "checkout"}, "values": [[str(t), "ERROR payment refused"], [str(t + 5), "WARN slow call"]]},
              {"stream": {"filename": "/x"}, "values": [[str(t + 9), "ERROR no service label"]]}]
    routes = {"/loki/api/v1/labels": {"data": ["app"]}, "/loki/api/v1/query_range": lambda _r: {"data": {"result": result}}}
    assert connector_service.poll(item["id"], server(routes, seen))["ok"]
    result = []
    assert connector_service.poll(item["id"], server(routes, seen))["ok"]
    assert seen[-1].url.params["start"] == str(t + 10)
    assert seen[-1].headers["x-scope-orgid"] == "team-a"
    with session_scope() as db:
        svc = db.scalar(select(Service).where(Service.project_id == project[0], Service.name == "checkout"))
        logs = list(db.scalars(select(LogRecord).where(LogRecord.service_id == svc.id).order_by(LogRecord.timestamp)))
        assert [(x.level, x.attributes["source"], x.is_simulated) for x in logs] == [("ERROR", "loki", False), ("WARN", "loki", False)]


def test_elasticsearch_reads_nested_and_flat_documents_without_repeats(client, project):
    item, ts, seen = add(client, project, "elasticsearch", auth="api_key", index="app-*"), iso(5), []
    hits = [{"_id": "1", "_index": "app-1", "_source": {"@timestamp": ts, "message": "db refused", "service": {"name": "orders"}, "log": {"level": "error"}}},
            {"_id": "2", "_index": "app-1", "_source": {"@timestamp": ts, "message": "slow", "service.name": "orders", "log.level": "warning"}}]
    routes = {"/app-*/_count": {"count": 2}, "/app-*/_search": lambda _r: {"hits": {"hits": hits}}}
    for _ in range(3):  # `gte` returns the documents at the cursor again
        assert connector_service.poll(item["id"], server(routes, seen))["ok"]
    assert seen[0].headers["authorization"] == f"ApiKey {SECRET}"
    with session_scope() as db:
        svc = db.scalar(select(Service).where(Service.project_id == project[0], Service.name == "orders"))
        assert sorted(db.scalars(select(LogRecord.level).where(LogRecord.service_id == svc.id))) == ["ERROR", "WARN"]


def test_prometheus_samples_feed_the_detector(client, project):
    item = add(client, project, "prometheus", service="web", queries={"cpu": "my_cpu"})
    cpu = 20.0

    def query(req):
        value = {"my_cpu": cpu, "count(up)": 3}.get(req.url.params["query"])
        return {"data": {"result": [] if value is None else [{"value": [0, str(value)]}]}}
    for i in range(31):
        cpu = 20.0 + i % 3
        assert connector_service.poll(item["id"], server({"/api/v1/query": query}))["opened"] == []
    cpu, opened = 97.0, []
    for _ in range(3):
        opened += connector_service.poll(item["id"], server({"/api/v1/query": query}))["opened"]
    assert len(opened) == 1
    with session_scope() as db:
        inc = db.get(Incident, opened[0])
        first = db.scalar(select(Anomaly.timestamp).where(Anomaly.incident_id == inc.id).order_by(Anomaly.timestamp))
        assert inc.category == "cpu_saturation" and inc.detected_at == first


# ---------------- safety ----------------
def test_credentials_are_encrypted_and_never_returned(client, project):
    pid, headers = project
    item = add(client, project, "loki")
    listing = client.get(f"/api/projects/{pid}/integrations", headers=headers).text
    assert item["has_secret"] and SECRET not in json.dumps(item) + listing and "secret_encrypted" not in listing
    with session_scope() as db:
        assert SECRET not in db.get(Integration, item["id"]).secret_encrypted
    denied = httpx.MockTransport(lambda _r: httpx.Response(401, text=f"bad token {SECRET}"))
    res = connector_service.poll(item["id"], denied)
    assert not res["ok"] and SECRET not in res["message"]


@pytest.mark.parametrize("config", [
    {"url": "http://169.254.169.254/latest"}, {"url": "https://127.0.0.1:6443"}, {"url": "https://10.0.0.5"},
    {"url": "https://user:pass@93.184.215.14"}, {"url": "http://93.184.215.14"}, {"url": "file:///etc/passwd"},
    {"url": URL, "namespace": "../secrets"}, {"url": URL, "unknown": 1}, {}])
def test_unsafe_connector_configuration_is_rejected(client, project, config):
    pid, headers = project
    res = client.post(f"/api/projects/{pid}/integrations", headers=headers,
                      json={"kind": "kubernetes", "name": "bad", "config": config, "secret": SECRET})
    assert res.status_code == 422, res.text


def test_metadata_address_stays_blocked_when_private_networks_are_allowed(client, project, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_private_integration_urls", True)
    pid, headers = project
    post = lambda url: client.post(f"/api/projects/{pid}/integrations", headers=headers,  # noqa: E731
                                   json={"kind": "loki", "name": "lab", "config": {"url": url}}).status_code
    assert post("http://127.0.0.1:3100") == 201
    assert post("http://169.254.169.254") == 422


def test_redirects_are_not_followed(client, project):
    item, seen = add(client, project, "loki"), []

    def redirect(req):
        seen.append(req.url.host)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})
    assert not connector_service.poll(item["id"], httpx.MockTransport(redirect))["ok"]
    assert seen == ["93.184.215.14"]


def test_other_organisations_cannot_use_or_see_an_integration(client, project):
    pid, headers = project
    item = add(client, project, "kubernetes", namespace="shop")
    res = connector_service.poll(item["id"], server(cluster(ready=0, last_state=OOM)))
    other = {"Authorization": f"Bearer {register_org(client, 'conn_other')['access_token']}"}
    base = f"/api/projects/{pid}/integrations"
    assert client.get(base, headers=other).status_code == 404
    assert client.post(f"{base}/{item['id']}/test", headers=other).status_code == 404
    assert client.delete(f"{base}/{item['id']}", headers=other).status_code == 404
    assert client.get(f"/api/incidents/{res['opened'][0]}", headers=other).status_code == 404
    assert client.get("/api/ml/anomalies", headers=other).json() == []
    assert client.get("/api/ml/anomalies", headers=headers).json()
    assert client.delete(f"{base}/{item['id']}", headers=headers).status_code == 204
    assert client.get(base, headers=headers).json() == []


def test_simulated_service_never_receives_real_data(client, project):
    item = add(client, project, "loki")
    with session_scope() as db:
        db.add(Service(project_id=project[0], name="sim-api", display_name="sim", kind="api", is_simulated=True))
    t = str(int(datetime.now(timezone.utc).timestamp() * 1e9))
    routes = {"/loki/api/v1/labels": {}, "/loki/api/v1/query_range": {"data": {"result": [
        {"stream": {"app": "sim-api"}, "values": [[t, "ERROR real"]]}]}}}
    assert connector_service.poll(item["id"], server(routes))["ok"]
    with session_scope() as db:
        assert "sim-api" in db.get(Integration, item["id"]).last_error
        svc = db.scalar(select(Service).where(Service.name == "sim-api"))
        assert not db.scalar(select(LogRecord.id).where(LogRecord.service_id == svc.id))
