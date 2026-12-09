"""F2-06: administracao e paridade complementar (CP-10 a CP-14, RF-SRV-09).

Reproduz os contratos reais do Crafty Controller 4.9.0:
- Tarefas (CP-10): listagem de IDs via /panel/server_detail?subpage=schedules + GET/POST/PATCH/DELETE /tasks/{id}/;
- Usuarios/Papeis (CP-11): /api/v2/users/, /api/v2/roles/, /api/v2/servers/{id}/users/;
- Webhooks (CP-12): /api/v2/servers/{id}/webhook/ (singular!) + /{wid}/ (PATCH/DELETE/POST test);
- Host & logs (CP-13): /api/v2/crafty/stats/ e /api/v2/crafty/logs/audit/ (apenas audit implementado no Crafty 4.9.0);
- Perfil publico (CP-14): /api/v2/servers/{id}/public/.
"""
import json
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

import app.crafty_client as crafty_client_mod
from app.crafty_client import (
    CraftyClient,
    CraftyError,
    mask_webhook_url,
    validate_webhook_url,
)
from app.main import CSRF_HEADER_NAME, CSRF_HEADER_VALUE, create_app

SRV = "11111111-2222-4333-8444-555555555555"
SRV2 = "22222222-2222-4333-8444-555555555555"
NOPERM = "99999999-2222-4333-8444-555555555555"
TOKEN = "crafty-secret-jwt-admin"
SECRET_WH_URL = "https://discord.com/api/webhooks/123456789/super-secret-token-9f2a"
CSRF = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "http://localhost:5173"}


class FakeCraftyAdmin:
    def __init__(self) -> None:
        self.me_id = 1
        self.me_id_as_str = False
        self.can_admin = True
        self.tasks: dict[int, dict] = {
            10: {
                "schedule_id": 10,
                "server_id": SRV,
                "name": "Backup diario",
                "enabled": True,
                "action": "backup_server",
                "action_id": None,
                "command": None,
                "interval": 1,
                "interval_type": "days",
                "start_time": "04:00",
                "cron_string": "",
                "one_time": False,
                "parent": None,
                "delay": 0,
            },
            99: {
                "schedule_id": 99,
                "server_id": SRV2,
                "name": "Tarefa outro servidor",
                "enabled": True,
                "action": "restart_server",
                "action_id": None,
                "command": None,
                "interval": 1,
                "interval_type": "hours",
                "start_time": "00:00",
                "cron_string": "",
                "one_time": False,
                "parent": None,
                "delay": 0,
            },
        }
        self.next_task_id = 11
        self.webhooks: dict[int, dict] = {
            5: {
                "id": 5,
                "webhook_type": "Discord",
                "name": "Alertas",
                "url": SECRET_WH_URL,
                "bot_name": "Crafty",
                "trigger": "start_server,stop_server",
                "body": "ok",
                "color": "#005cd1",
                "enabled": True,
            }
        }
        self.next_wh_id = 6
        self.users: dict[int, dict] = {
            1: {
                "user_id": 1,
                "username": "admin",
                "email": "admin@example.test",
                "enabled": True,
                "superuser": True,
                "lang": "en_EN",
                "created": "2026-11-23",
                "last_login": "2026-11-24",
                "password": "$2b$12$secret_bcrypt_hash",
                "valid_tokens_from": "2026-11-23",
                "pfp": "/crafty/app/frontend/static/pfp.png",
                "roles": [],
            },
            2: {
                "user_id": 2,
                "username": "operador",
                "email": "op@example.test",
                "enabled": True,
                "superuser": False,
                "lang": "pt_BR",
                "created": "2026-11-23",
                "last_login": None,
                "password": "$2b$12$another_secret_hash",
                "roles": [1],
            },
        }
        self.next_user_id = 3
        self.roles: dict[int, dict] = {
            1: {
                "role_id": 1,
                "role_name": "Operadores",
                "mfa_required": False,
                "created": "2026-11-23",
                "last_update": "2026-11-23",
                "servers": [{"server_id": SRV, "permissions": "11100000"}],
                "user_ids": [2],
            }
        }
        self.next_role_id = 2
        self.swallow_delete_task = False
        self.swallow_delete_webhook = False
        self.swallow_delete_user = False
        self.swallow_delete_role = False
        self.webhook_test_error: httpx.Response | None = None
        self.audit_override: httpx.Response | None = None
        self.panel_override: httpx.Response | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.rstrip("/")
        method = request.method

        if path == "/api/v2/auth/login":
            return httpx.Response(200, json={"status": "ok", "data": {"token": TOKEN}})

        if path == "/panel/server_detail" and method == "GET":
            if request.headers.get("Cookie") != f"token={TOKEN}":
                return httpx.Response(302, headers={"location": "/login"})
            if self.panel_override is not None:
                return self.panel_override
            if request.url.params.get("id") == NOPERM:
                return httpx.Response(403, text="Forbidden")
            req_sid = request.url.params.get("id") or SRV
            buttons = "".join(f'<button data-schedule-id="{tid}"></button>' for tid, t in self.tasks.items() if t.get("server_id", SRV) == req_sid)
            return httpx.Response(200, text=f"<html><body>{buttons}</body></html>")

        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"status": "error", "error": "INVALID_TOKEN"})
        if path == "/api/v2/users/@me":
            me_data = dict(self.users[self.me_id])
            if self.me_id_as_str:
                me_data["user_id"] = str(me_data["user_id"])
            return httpx.Response(200, json={"status": "ok", "data": me_data})

        if path == f"/api/v2/servers/{NOPERM}" or path.startswith(f"/api/v2/servers/{NOPERM}/"):
            return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED", "error_data": "perm"})

        # --- CP-10 tasks ---
        t_prefix = f"/api/v2/servers/{SRV}/tasks"
        if path == t_prefix and method == "POST":
            body = json.loads(request.content)
            tid = self.next_task_id
            self.next_task_id += 1
            self.tasks[tid] = {"schedule_id": tid, "server_id": SRV, **body}
            return httpx.Response(200, json={"status": "ok", "data": {"schedule_id": tid}})
        if path.startswith(t_prefix + "/"):
            tid = int(path.rsplit("/", 1)[-1])
            if tid not in self.tasks:
                return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
            if method == "GET":
                return httpx.Response(200, json=self.tasks[tid])
            if method == "PATCH":
                self.tasks[tid].update(json.loads(request.content))
                return httpx.Response(200, json={"status": "ok"})
            if method == "DELETE":
                if not self.swallow_delete_task:
                    self.tasks.pop(tid, None)
                return httpx.Response(200, json={"status": "ok"})

        # --- CP-12 webhooks ---
        w_prefix = f"/api/v2/servers/{SRV}/webhook"
        if path == w_prefix and method == "GET":
            return httpx.Response(200, json={"status": "ok", "data": {str(k): v for k, v in self.webhooks.items()}})
        if path == w_prefix and method == "POST":
            body = json.loads(request.content)
            wid = self.next_wh_id
            self.next_wh_id += 1
            self.webhooks[wid] = {"id": wid, **body, "trigger": ",".join(body["trigger"])}
            return httpx.Response(200, json={"status": "ok", "data": {"webhook_id": wid}})
        if path.startswith(w_prefix + "/"):
            wid = int(path.rsplit("/", 1)[-1])
            if wid not in self.webhooks:
                return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
            if method == "PATCH":
                body = json.loads(request.content)
                if "trigger" in body and isinstance(body["trigger"], list):
                    body["trigger"] = ",".join(body["trigger"])
                self.webhooks[wid].update(body)
                return httpx.Response(200, json={"status": "ok"})
            if method == "POST":
                if self.webhook_test_error is not None:
                    return self.webhook_test_error
                return httpx.Response(200, json={"status": "ok"})
            if method == "DELETE":
                if not self.swallow_delete_webhook:
                    self.webhooks.pop(wid, None)
                return httpx.Response(200, json={"status": "ok"})

        # --- CP-11 server users & CP-14 public ---
        if path == f"/api/v2/servers/{SRV}/users" and method == "GET":
            if not self.can_admin:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            return httpx.Response(200, json={"status": "ok", "data": [1, 2]})
        if path == f"/api/v2/servers/{SRV}/public" and method == "GET":
            return httpx.Response(
                200,
                json={"status": "ok", "data": {"server_id": SRV, "server_name": "Survival", "type": "minecraft-java", "created": "2026-11-23"}},
            )

        # --- CP-11 users ---
        if path.startswith("/api/v2/users"):
            if not self.can_admin:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            if path == "/api/v2/users" and method == "GET":
                return httpx.Response(200, json={"status": "ok", "data": list(self.users.values())})
            if path == "/api/v2/users" and method == "POST":
                body = json.loads(request.content)
                if any(u["username"] == body["username"] for u in self.users.values()):
                    return httpx.Response(409, json={"status": "error", "error": "USER_EXISTS"})
                uid = self.next_user_id
                self.next_user_id += 1
                self.users[uid] = {"user_id": uid, **body}
                return httpx.Response(201, json={"status": "ok", "data": {"user_id": uid}})
            uid = int(path.rsplit("/", 1)[-1])
            if uid not in self.users:
                return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
            if method == "GET":
                return httpx.Response(200, json={"status": "ok", "data": self.users[uid]})
            if method == "PATCH":
                self.users[uid].update(json.loads(request.content))
                return httpx.Response(200, json={"status": "ok"})
            if method == "DELETE":
                if not self.swallow_delete_user:
                    self.users.pop(uid, None)
                return httpx.Response(200, json={"status": "ok"})

        # --- CP-11 roles ---
        if path.startswith("/api/v2/roles"):
            if not self.can_admin:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            if path == "/api/v2/roles" and method == "GET":
                return httpx.Response(200, json={"status": "ok", "data": list(self.roles.values())})
            if path == "/api/v2/roles" and method == "POST":
                body = json.loads(request.content)
                rid = self.next_role_id
                self.next_role_id += 1
                self.roles[rid] = {"role_id": rid, "role_name": body["name"], "mfa_required": body.get("mfa_required", False), "servers": body.get("servers", []), "user_ids": []}
                return httpx.Response(201, json={"status": "ok", "data": {"role_id": rid}})
            parts = path.split("/")
            rid = int(parts[4])
            if rid not in self.roles:
                return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})
            if len(parts) == 6 and parts[5] == "servers":
                return httpx.Response(200, json={"status": "ok", "data": self.roles[rid].get("servers", [])})
            if len(parts) == 6 and parts[5] == "users":
                return httpx.Response(200, json={"status": "ok", "data": self.roles[rid].get("user_ids", [])})
            if method == "GET":
                return httpx.Response(200, json={"status": "ok", "data": self.roles[rid]})
            if method == "PATCH":
                body = json.loads(request.content)
                if "name" in body:
                    self.roles[rid]["role_name"] = body["name"]
                if "servers" in body:
                    self.roles[rid]["servers"] = body["servers"]
                if "mfa_required" in body:
                    self.roles[rid]["mfa_required"] = body["mfa_required"]
                return httpx.Response(200, json={"status": "ok"})
            if method == "DELETE":
                if not self.swallow_delete_role:
                    self.roles.pop(rid, None)
                return httpx.Response(200, json={"status": "ok"})

        # --- CP-13 stats & audit logs ---
        if path == "/api/v2/crafty/stats" and method == "GET":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "time": "2026-11-24T10:30:00",
                        "boot_time": "2026-11-23T20:00:00",
                        "cpu_usage": 12.5,
                        "cpu_cores": 8,
                        "cpu_cur_freq": 3600.0,
                        "cpu_max_freq": 4200.0,
                        "mem_percent": 45.2,
                        "mem_usage": "3.6GB",
                        "mem_total": "8.0GB",
                        "disk_json": "[{\'device\': \'/dev/sda1\', \'mount\': \'/var/lib/secret\', \'fs\': \'ext4\', \'used\': \'10GB\', \'total\': \'100GB\', \'percent_used\': 10.0}]",
                    },
                },
            )
        if path == "/api/v2/crafty/logs/audit" and method == "GET":
            if not self.can_admin:
                return httpx.Response(400, json={"status": "error", "error": "NOT_AUTHORIZED"})
            if self.audit_override is not None:
                return self.audit_override
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {"level": "INFO", "time": "2026-11-24 10:00", "log_msg": "<b>login</b> ok", "user_name": "<img src=x>admin", "user_id": 1, "server_id": "<script>x</script>" + SRV},
                        {"level": "INFO", "time": "2026-11-24 09:00", "log_msg": "second line", "user_name": "admin", "user_id": 1, "server_id": SRV},
                        {"level": "INFO", "time": "2026-11-24 08:00", "log_msg": "third line", "user_name": "admin", "user_id": 1, "server_id": SRV},
                    ],
                },
            )

        return httpx.Response(404, json={"status": "error", "error": "NOT_FOUND"})


@pytest.fixture(autouse=True)
def _mock_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crafty_client_mod, "_resolve_webhook_host", lambda host, port: ["162.159.135.232"])


@pytest.fixture()
def env():
    fake = FakeCraftyAdmin()
    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))
    tc = TestClient(create_app(crafty_client=client))
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200
    return tc, fake


# ---------- CP-12 helpers: SSRF & mascaramento ----------

def test_webhook_url_ssrf_and_masking() -> None:
    assert validate_webhook_url(SECRET_WH_URL) == SECRET_WH_URL
    masked = mask_webhook_url(SECRET_WH_URL)
    assert masked == "discord.com/••••9f2a"
    assert "super-secret-token" not in masked

    # IP publico canonico aceito
    assert validate_webhook_url("https://1.1.1.1/hook") == "https://1.1.1.1/hook"

    for bad in (
        "http://discord.com/api/webhooks/1/2",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://100.64.0.1/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/hook",
        "https://[::ffff:127.0.0.1]/hook",
        "https://service.internal/hook",
        "https://user:pass@discord.com/hook",
        # M-F6-1: IPv4 decimal, hex, abreviado, octal e hostnames internos single-label
        "https://2130706433/hook",
        "https://0x7f000001/hook",
        "https://127.1/hook",
        "https://0177.0.0.1/hook",
        "https://crafty:8443/api/v2/servers",
        "https://redis/hook",
        "https://metadata/computeMetadata/v1",
    ):
        with pytest.raises(CraftyError) as ei:
            validate_webhook_url(bad)
        assert ei.value.status_code == 400

    # M-F6-1: DNS resolvendo para IP interno/privado ou falhando (fail-closed)
    for bad_ips in (["127.0.0.1"], ["10.0.0.1"], ["::ffff:127.0.0.1"], ["169.254.169.254"], []):
        with pytest.raises(CraftyError) as ei:
            validate_webhook_url("https://webhook.example.com/hook", resolver=lambda h, p, ips=bad_ips: ips)
        assert ei.value.status_code == 400

    def _dns_fail(host: str, port: int) -> list[str]:
        raise socket.gaierror("DNS failure")

    with pytest.raises(CraftyError) as ei:
        validate_webhook_url("https://webhook.example.com/hook", resolver=_dns_fail)
    assert ei.value.status_code == 400


# ---------- CP-10: tarefas agendadas ----------

def test_tasks_crud_validation_and_anti_false_success(env) -> None:
    tc, fake = env
    lst = tc.get(f"/api/servers/{SRV}/tasks")
    assert lst.status_code == 200 and len(lst.json()["tasks"]) == 1

    # validacao
    assert tc.post(f"/api/servers/{SRV}/tasks", json={"name": "Sem cmd", "action": "command", "interval_type": "hours", "interval": 1}, headers=CSRF).status_code == 422
    assert tc.post(f"/api/servers/{SRV}/tasks", json={"name": "Sem cron", "action": "restart_server", "interval_type": ""}, headers=CSRF).status_code == 422
    assert tc.post(f"/api/servers/{SRV}/tasks", json={"name": "Sem pai", "action": "restart_server", "interval_type": "reaction"}, headers=CSRF).status_code == 422
    assert tc.post(f"/api/servers/{SRV}/tasks", json={"name": "Extra", "action": "restart_server", "interval_type": "hours", "interval": 1, "evil": 1}, headers=CSRF).status_code == 422

    # criar + editar + excluir
    cr = tc.post(
        f"/api/servers/{SRV}/tasks",
        json={"name": "Aviso", "action": "command", "command": "say reiniciando", "interval_type": "", "cron_string": "0 4 * * *"},
        headers=CSRF,
    )
    assert cr.status_code == 201
    tid = cr.json()["task_id"]
    assert cr.json()["task"]["cron_string"] == "0 4 * * *"

    assert tc.patch(f"/api/servers/{SRV}/tasks/{tid}", json={}, headers=CSRF).status_code == 400
    # Regressão: PATCH revalida coerencia cruzada no estado mesclado
    assert tc.patch(f"/api/servers/{SRV}/tasks/10", json={"action": "command"}, headers=CSRF).status_code == 422
    assert tc.patch(f"/api/servers/{SRV}/tasks/10", json={"interval_type": "reaction"}, headers=CSRF).status_code == 422
    assert tc.patch(f"/api/servers/{SRV}/tasks/10", json={"interval_type": ""}, headers=CSRF).status_code == 422
    assert tc.patch(f"/api/servers/{SRV}/tasks/10", json={"interval_type": "reaction", "parent": 10}, headers=CSRF).status_code == 422

    # B-F6-2: IDOR em tarefa de outro servidor (task 99 pertence a SRV2)
    assert tc.patch(f"/api/servers/{SRV}/tasks/99", json={"enabled": False}, headers=CSRF).status_code == 404
    assert tc.delete(f"/api/servers/{SRV}/tasks/99", headers=CSRF).status_code == 404
    assert tc.post(
        f"/api/servers/{SRV}/tasks",
        json={"name": "Chain IDOR", "action": "restart_server", "interval_type": "reaction", "parent": 99},
        headers=CSRF,
    ).status_code == 404
    assert tc.patch(
        f"/api/servers/{SRV}/tasks/10",
        json={"interval_type": "reaction", "parent": 99},
        headers=CSRF,
    ).status_code == 404
    # parent valido do mesmo servidor funciona
    chain = tc.post(
        f"/api/servers/{SRV}/tasks",
        json={"name": "Chain OK", "action": "restart_server", "interval_type": "reaction", "parent": 10},
        headers=CSRF,
    )
    assert chain.status_code == 201

    up = tc.patch(f"/api/servers/{SRV}/tasks/{tid}", json={"enabled": False}, headers=CSRF)
    assert up.status_code == 200 and up.json()["task"]["enabled"] is False

    # falso sucesso no delete -> 502
    fake.swallow_delete_task = True
    assert tc.delete(f"/api/servers/{SRV}/tasks/{tid}", headers=CSRF).status_code == 502
    fake.swallow_delete_task = False

    assert tc.delete(f"/api/servers/{SRV}/tasks/{tid}", headers=CSRF).status_code == 200
    assert tc.delete(f"/api/servers/{SRV}/tasks/{tid}", headers=CSRF).status_code == 404


# ---------- CP-12: webhooks ----------

def test_webhooks_crud_masking_ssrf_and_test_action(env) -> None:
    tc, fake = env
    lst = tc.get(f"/api/servers/{SRV}/webhooks")
    assert lst.status_code == 200
    assert SECRET_WH_URL not in lst.text and "super-secret-token" not in lst.text
    wh = lst.json()["webhooks"][0]
    assert wh["has_url"] is True and wh["url_masked"] == "discord.com/••••9f2a"

    # SSRF bloqueado
    assert tc.post(
        f"/api/servers/{SRV}/webhooks",
        json={"webhook_type": "Discord", "name": "SSRF", "url": "https://127.0.0.1/x", "trigger": ["start_server"]},
        headers=CSRF,
    ).status_code == 400

    # criar + nunca vazar URL na resposta
    cr = tc.post(
        f"/api/servers/{SRV}/webhooks",
        json={"webhook_type": "Slack", "name": "Ops", "url": "https://hooks.slack.com/services/T0/B0/xyz9876", "trigger": ["backup_server"]},
        headers=CSRF,
    )
    assert cr.status_code == 201 and "xyz9876" not in cr.text
    wid = cr.json()["webhook_id"]
    assert cr.json()["webhook"]["url_masked"] == "hooks.slack.com/••••9876"

    # editar sem url mantem url atual; editar com url vazia tambem mantem
    assert tc.patch(f"/api/servers/{SRV}/webhooks/{wid}", json={"name": "   "}, headers=CSRF).status_code == 422
    up = tc.patch(f"/api/servers/{SRV}/webhooks/{wid}", json={"name": "Ops 2", "url": ""}, headers=CSRF)
    assert up.status_code == 200 and fake.webhooks[wid]["url"] == "https://hooks.slack.com/services/T0/B0/xyz9876"

    # testar webhook (sucesso e falha upstream)
    assert tc.post(f"/api/servers/{SRV}/webhooks/{wid}/test", headers=CSRF).status_code == 200
    fake.webhook_test_error = httpx.Response(500, text="connection refused")
    assert tc.post(f"/api/servers/{SRV}/webhooks/{wid}/test", headers=CSRF).status_code == 502
    fake.webhook_test_error = None

    # delete + anti-falso-sucesso
    fake.swallow_delete_webhook = True
    assert tc.delete(f"/api/servers/{SRV}/webhooks/{wid}", headers=CSRF).status_code == 502
    fake.swallow_delete_webhook = False
    assert tc.delete(f"/api/servers/{SRV}/webhooks/{wid}", headers=CSRF).status_code == 200


# ---------- CP-11: usuarios, papeis e acesso por servidor ----------

def test_users_crud_self_delete_block_and_sanitization(env) -> None:
    tc, fake = env
    lst = tc.get("/api/admin/users")
    assert lst.status_code == 200
    assert "secret_bcrypt_hash" not in lst.text and "valid_tokens_from" not in lst.text and "/crafty/" not in lst.text

    # criar usuario + duplicado 409
    cr = tc.post(
        "/api/admin/users",
        json={"username": "novo_op", "password": "Password123!", "roles": [1], "permissions": ["SERVER_CREATION"]},
        headers=CSRF,
    )
    assert cr.status_code == 201
    uid = cr.json()["user_id"]
    assert tc.post("/api/admin/users", json={"username": "novo_op", "password": "Password123!"}, headers=CSRF).status_code == 409

    # Regressão: PATCH com password="" normaliza para None e mantem senha atual; senha curta segue 422
    assert tc.patch("/api/admin/users/2", json={"password": "short"}, headers=CSRF).status_code == 422
    up_user = tc.patch("/api/admin/users/2", json={"password": "", "enabled": False}, headers=CSRF)
    assert up_user.status_code == 200 and up_user.json()["user"]["enabled"] is False
    assert fake.users[2]["password"] == "$2b$12$another_secret_hash"

    # auto-exclusao bloqueada (user_id int e tambem string B-F6-1)
    assert tc.request("DELETE", "/api/admin/users/1", json={"confirm": True, "confirm_username": "admin"}, headers=CSRF).status_code == 400
    fake.me_id_as_str = True
    assert tc.request("DELETE", "/api/admin/users/1", json={"confirm": True, "confirm_username": "admin"}, headers=CSRF).status_code == 400
    fake.me_id_as_str = False

    # exclusao exige confirm=true + confirm_username exato
    assert tc.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": False, "confirm_username": "novo_op"}, headers=CSRF).status_code == 400
    assert tc.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": True, "confirm_username": "errado"}, headers=CSRF).status_code == 400

    # falso sucesso -> 502
    fake.swallow_delete_user = True
    assert tc.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": True, "confirm_username": "novo_op"}, headers=CSRF).status_code == 502
    fake.swallow_delete_user = False

    assert tc.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": True, "confirm_username": "novo_op"}, headers=CSRF).status_code == 200
    assert tc.get(f"/api/admin/users/{uid}").status_code == 404


def test_roles_crud_and_server_users(env) -> None:
    tc, fake = env
    lst = tc.get("/api/admin/roles")
    assert lst.status_code == 200 and len(lst.json()["server_permissions"]) == 8

    det = tc.get("/api/admin/roles/1")
    assert det.status_code == 200 and det.json()["role"]["user_ids"] == [2]

    cr = tc.post(
        "/api/admin/roles",
        json={"name": "Suporte", "servers": [{"server_id": SRV, "permissions": "00100000"}], "mfa_required": True},
        headers=CSRF,
    )
    assert cr.status_code == 201
    rid = cr.json()["role_id"]
    assert tc.post("/api/admin/roles", json={"name": "Bad", "servers": [{"server_id": SRV, "permissions": "123"}]}, headers=CSRF).status_code == 422

    up = tc.patch(f"/api/admin/roles/{rid}", json={"name": "Suporte N2"}, headers=CSRF)
    assert up.status_code == 200 and up.json()["role"]["role_name"] == "Suporte N2"

    fake.swallow_delete_role = True
    assert tc.delete(f"/api/admin/roles/{rid}", headers=CSRF).status_code == 502
    fake.swallow_delete_role = False
    assert tc.delete(f"/api/admin/roles/{rid}", headers=CSRF).status_code == 200

    su = tc.get(f"/api/servers/{SRV}/users")
    assert su.status_code == 200 and su.json()["user_ids"] == [1, 2]


# ---------- CP-13 (host stats + audit logs) e CP-14 (public) ----------

def test_host_stats_audit_logs_and_public_profile(env) -> None:
    tc, fake = env
    st = tc.get("/api/admin/host/stats")
    assert st.status_code == 200
    assert "/dev/sda1" not in st.text and "/var/lib/secret" not in st.text
    assert st.json()["stats"]["disks"][0]["volume"] == "volume-1"

    lg = tc.get("/api/admin/logs/audit", params={"limit": 2})
    assert lg.status_code == 200
    entries = lg.json()["entries"]
    assert len(entries) == 2 and entries[0]["message"] == "login ok" and "<b>" not in lg.text
    assert entries[0]["user_name"] == "admin" and "<img" not in lg.text
    assert entries[0]["server_id"] == f"x{SRV}" and "<script>" not in lg.text

    # fontes nao implementadas no Crafty 4.9.0 -> 400
    assert tc.get("/api/admin/logs/session").status_code == 400
    assert tc.get("/api/admin/logs/schedule").status_code == 400

    # limite de bytes em logs (anti-DoS)
    fake.audit_override = httpx.Response(200, content=b"x" * (4 * 1024 * 1024 + 10), headers={"content-type": "application/json"})
    assert tc.get("/api/admin/logs/audit").status_code == 413

    pub = tc.get(f"/api/servers/{SRV}/public")
    assert pub.status_code == 200 and pub.json()["server"]["server_name"] == "Survival"


# ---------- seguranca: 401, CSRF, 403 sem derrubar sessao ----------

def test_admin_auth_csrf_and_403_preserves_session(env) -> None:
    tc, fake = env
    fake.can_admin = False
    assert tc.get("/api/admin/users").status_code == 403
    assert tc.get("/api/admin/roles").status_code == 403
    assert tc.get("/api/admin/logs/audit").status_code == 403
    assert tc.get(f"/api/servers/{SRV}/users").status_code == 403
    assert tc.get(f"/api/servers/{NOPERM}/webhooks").status_code == 403
    assert tc.get("/api/auth/me").status_code == 200
    fake.can_admin = True

    bad_origin = {CSRF_HEADER_NAME: CSRF_HEADER_VALUE, "Origin": "https://evil.example"}
    for method, url, kwargs in (
        ("POST", f"/api/servers/{SRV}/tasks", {"json": {"name": "x", "action": "restart_server", "interval_type": "hours", "interval": 1}}),
        ("DELETE", f"/api/servers/{SRV}/tasks/10", {}),
        ("POST", f"/api/servers/{SRV}/webhooks", {"json": {"webhook_type": "Discord", "name": "x", "url": SECRET_WH_URL, "trigger": ["start_server"]}}),
        ("POST", f"/api/servers/{SRV}/webhooks/5/test", {}),
        ("DELETE", f"/api/servers/{SRV}/webhooks/5", {}),
        ("POST", "/api/admin/users", {"json": {"username": "x1", "password": "Password123!"}}),
        ("DELETE", "/api/admin/users/2", {"json": {"confirm": True, "confirm_username": "operador"}}),
        ("POST", "/api/admin/roles", {"json": {"name": "x"}}),
        ("DELETE", "/api/admin/roles/1", {}),
    ):
        assert tc.request(method, url, **kwargs).status_code == 403
        assert tc.request(method, url, headers=bad_origin, **kwargs).status_code == 403

    anon = TestClient(create_app(crafty_client=CraftyClient("https://crafty.local", transport=httpx.MockTransport(fake.handler))))
    for url in (
        f"/api/servers/{SRV}/tasks",
        f"/api/servers/{SRV}/webhooks",
        f"/api/servers/{SRV}/users",
        f"/api/servers/{SRV}/public",
        "/api/admin/users",
        "/api/admin/roles",
        "/api/admin/host/stats",
        "/api/admin/logs/audit",
    ):
        assert anon.get(url).status_code == 401


def test_create_user_sends_enabled_in_permissions_and_surfaces_crafty_400() -> None:
    fake = FakeCraftyAdmin()
    sent: list[dict] = []

    def spy(request: httpx.Request) -> httpx.Response:
        if request.method in ("POST", "PATCH") and request.url.path.rstrip("/").startswith("/api/v2/users"):
            sent.append(json.loads(request.content))
        if request.method == "POST" and request.url.path.rstrip("/") == "/api/v2/users" and json.loads(request.content)["username"] == "bad_name":
            return httpx.Response(400, json={"status": "error", "error": "INVALID_JSON_SCHEMA", "error_data": "username userName"})
        return fake.handler(request)

    client = CraftyClient("https://crafty.local", transport=httpx.MockTransport(spy))
    tc = TestClient(create_app(crafty_client=client))
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200

    cr = tc.post(
        "/api/admin/users",
        json={"username": "mcp_bot", "password": "Password123!", "roles": [1], "permissions": ["SERVER_CREATION"]},
        headers=CSRF,
    )
    assert cr.status_code == 201
    assert sent[-1]["permissions"] == [{"name": "SERVER_CREATION", "quantity": 0, "enabled": True}]

    up = tc.patch(f"/api/admin/users/{cr.json()['user_id']}", json={"permissions": ["USER_CONFIG"]}, headers=CSRF)
    assert up.status_code == 200
    assert sent[-1]["permissions"] == [{"name": "USER_CONFIG", "quantity": 0, "enabled": True}]

    bad = tc.post("/api/admin/users", json={"username": "bad_name", "password": "Password123!"}, headers=CSRF)
    assert bad.status_code == 400
    assert "Crafty: username userName" in bad.json()["detail"]


def test_username_must_match_crafty_rules(env) -> None:
    tc, _ = env if isinstance(env, tuple) else (env, None)
    assert tc.post("/api/auth/login", json={"username": "admin", "password": "s"}, headers=CSRF).status_code == 200
    for bad in ("Mcp_Bot", "mcp-bot", "mcp.bot", "ab", "a" * 21):
        r = tc.post("/api/admin/users", json={"username": bad, "password": "Password123!"}, headers=CSRF)
        assert r.status_code == 422, bad
        assert "minúsculas" in r.text or "at most 20" in r.text
