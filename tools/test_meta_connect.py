"""Offline simulated Graph, callback and Compose inputs. No running Docker required."""
import copy
import json
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from tools import meta_connect as mc


APP, PAGE = "101", "202"
CALLBACK = "https://crm.example.org/api/leads/facebook"
DUMMY = {mc.API: "a" * 32, mc.WORKER: "example-page-token-only"}
VERIFY = "example-verification"


@pytest.fixture
def setup(monkeypatch, tmp_path):
    args = SimpleNamespace(app_id=APP, page_id=PAGE, secrets_dir=tmp_path,
                           callback=CALLBACK, apply=True)
    api = {"META_APP_ID": APP, "META_PAGE_ID": PAGE, "META_VERIFY_TOKEN": VERIFY}
    worker = {"META_PAGE_ID": PAGE, "META_FORM_BRANCHES": '{"123":2}'}
    state = SimpleNamespace(args=args, apps=[], pages=[], posts=[], calls=[], live={},
                            page=PAGE, code=403, deny=False, signature=True, confirm=True)
    for service, env in [(mc.API, api), (mc.WORKER, worker)]:
        path = tmp_path / mc.FILES[service]
        path.write_text("".join(f"{k}={v}\n" for k, v in env.items()) + mc.KEYS[service] + "=\n")
        path.chmod(0o600)
        state.live[service] = dict(env)

    def snapshot():
        services = {}
        for name, filename in mc.FILES.items():
            env = dict(s.split("=", 1) for s in (tmp_path / filename).read_text().splitlines())
            services[name] = {"environment": env, "image": "test:latest"}
        return {"services": services}

    def run(cmd, **kwargs):
        operation = cmd[4] if cmd[1] == "compose" else cmd[1]
        name = cmd[-1]
        if operation == "ps":
            return b"0" * 64 if name == mc.API else b"1" * 64
        if operation == "inspect":
            env = state.live[mc.API if name.startswith("0") else mc.WORKER]
            return json.dumps([{"Config": {"Image": "test:latest", "Env": [
                f"{k}={v}" for k, v in env.items()]}, "State": {"Running": True}, "Image": "ok"}]).encode()
        if operation == "image":
            return b"ok"
        if operation == "up":
            assert cmd[5:-1] == ["-d", "--no-deps", "--no-build", "--pull", "never"]
            state.calls.append(name)
            state.live[name] = snapshot()["services"][name]["environment"]
            return b""
        if operation == "exec":
            compile(name, "<docker-exec>", "exec")
            if "SELECT branch" in name:
                return b"[[2,1,1]]"
            assert kwargs["input_bytes"] == DUMMY[mc.WORKER].encode()
            assert DUMMY[mc.WORKER] not in str(cmd)
            return b"OK"
        pytest.fail("unexpected command")

    def request(host, path, headers=None, body=None):
        assert all(v not in path for v in [VERIFY, *DUMMY.values()])
        if host == "crm.example.org":
            assert path == "/api/leads/facebook"
            if body is None:
                return state.code, {"detail": "Verification failed"}
            assert json.loads(body) == {"object": "page", "entry": []}
            if headers["X-Hub-Signature-256"] == "sha256=" + mc.digest(DUMMY[mc.API], body):
                return (200, {"status": "ok"}) if state.signature else (503, {})
            return 403, {}
        assert host == "graph.facebook.com"
        node = path.split("?")[0]
        token = APP + "|" + DUMMY[mc.API] if node.endswith("/subscriptions") else DUMMY[mc.WORKER]
        assert headers["Authorization"] == "Bearer " + token
        if body is not None:
            state.posts.append(node)
            form = parse_qs(body.decode())
            if node == f"/v27.0/{APP}/subscriptions":
                assert form == {"object": ["page"], "fields": ["leadgen"], "include_values": ["true"],
                                "callback_url": [CALLBACK], "verify_token": [VERIFY]}
                if state.confirm:
                    state.apps.append({"object": "page", "callback_url": CALLBACK,
                                       "active": True, "fields": [{"name": "leadgen"}]})
            else:
                assert node == f"/v27.0/{PAGE}/subscribed_apps"
                assert form["appsecret_proof"] == [mc.digest(DUMMY[mc.API], DUMMY[mc.WORKER].encode())]
                state.pages = [{"id": APP, "subscribed_fields": form["subscribed_fields"][0].split(",")}]
            return 200, {"success": True}
        if node == "/v27.0/me":
            return 200, {"id": state.page}
        if node == f"/v27.0/{APP}/subscriptions":
            return 200, {"data": state.apps}
        assert node == f"/v27.0/{PAGE}/subscribed_apps"
        if state.deny:
            return 400, {"error": {"code": 200, "message": DUMMY[mc.WORKER]}}
        return 200, {"data": state.pages}

    monkeypatch.setattr(mc, "snapshot", snapshot)
    monkeypatch.setattr(mc, "request", request)
    monkeypatch.setattr(mc, "run", run)
    monkeypatch.setattr(mc.time, "sleep", lambda *_: None)
    monkeypatch.setattr(mc, "hidden", lambda k: DUMMY[mc.API if k == mc.SECRET else mc.WORKER])
    return state


def test_setup_is_scoped_and_repeatable(setup, capsys):
    setup.pages = [{"id": APP, "subscribed_fields": ["messages"]}]
    assert mc.connect(setup.args) == 0
    assert mc.connect(setup.args) == 0
    assert setup.calls == [mc.API, mc.WORKER]
    assert setup.posts == [f"/v27.0/{APP}/subscriptions", f"/v27.0/{PAGE}/subscribed_apps"]
    assert setup.pages[0]["subscribed_fields"] == ["leadgen", "messages"]
    for service, other in [(mc.API, mc.WORKER), (mc.WORKER, mc.API)]:
        assert setup.live[service][mc.KEYS[service]] == DUMMY[service]
        assert mc.KEYS[other] not in setup.live[service]
        assert (setup.args.secrets_dir / mc.FILES[service]).stat().st_mode & 0o777 == 0o600
    mc.counts()
    text = capsys.readouterr().out
    assert "processed 1" in text
    assert all(v not in text for v in [VERIFY, *DUMMY.values()])


@pytest.mark.parametrize("condition", ["page", "callback", "app", "multi", "env", "url", "check"])
def test_no_writes(setup, condition):
    before = mc.snapshot()
    if condition == "page":
        setup.page = "303"
    elif condition == "app":
        setup.args.app_id = "999"
    elif condition == "url":
        setup.args.callback = "http://crm.example.org/api/leads/facebook"
    elif condition == "callback":
        setup.apps.append({"object": "page", "callback_url": "https://other.invalid"})
    elif condition == "multi":
        setup.apps.append({"object": "page", "callback_url": CALLBACK,
                           "fields": ["messages"], "active": True})
    elif condition == "env":
        setup.live[mc.API]["META_APP_ID"] = "999"
    else:
        setup.args.apply = False
    if condition == "check":
        assert mc.connect(setup.args) == 2
    else:
        with pytest.raises(mc.Stop):
            mc.connect(setup.args)
    assert before == mc.snapshot()
    assert not setup.calls and not setup.posts


@pytest.mark.parametrize("status", [301, 405, 500, 200])
def test_wrong_get_handler(setup, status):
    setup.code = status
    with pytest.raises(mc.Stop, match="callback GET"):
        mc.connect(setup.args)
    assert not setup.calls and not setup.posts


def test_invalid_signature_or_page_permissions(setup, capsys):
    setup.signature = False
    with pytest.raises(mc.Stop, match="signature"):
        mc.connect(setup.args)
    setup.signature = True
    setup.deny = True
    with pytest.raises(mc.Stop, match="Graph 200") as exc:
        mc.connect(setup.args)
    assert DUMMY[mc.WORKER] not in str(exc.value) + capsys.readouterr().out
    assert not setup.posts


def test_meta_must_confirm_before_page_write(setup):
    setup.confirm = False
    with pytest.raises(mc.Stop, match="verification pending"):
        mc.connect(setup.args)
    assert setup.posts == [f"/v27.0/{APP}/subscriptions"]


def test_env_rollback_on_unexpected_compose_result(setup):
    original = mc.snapshot()
    unexpected = copy.deepcopy(original)
    unexpected["services"][mc.API]["environment"]["other"] = "change"
    with pytest.raises(mc.Stop, match="mapping"):
        mc.install(unexpected, setup.args.secrets_dir, DUMMY)
    assert mc.snapshot() == original


@pytest.mark.parametrize("prior", [b"META_APP_SECRET=x\n", b"META_APP_SECRET=\nMETA_APP_SECRET=\n"])
def test_no_overwrite(prior):
    with pytest.raises(mc.Stop):
        mc.replace_empty(prior, mc.SECRET, DUMMY[mc.API])
