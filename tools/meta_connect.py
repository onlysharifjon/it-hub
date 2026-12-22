"""One-shot setup for the separate crm-api and worker Compose services.

Run on the Docker host, in the Compose directory. No credentials in arguments.
See docs/meta-leads.md for prerequisites, permissions and restart behaviour.
"""
import argparse
import getpass
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit
import warnings

API, WORKER = "crm-api", "worker"
SECRET, TOKEN = "META_APP_SECRET", "META_PAGE_ACCESS_TOKEN"
KEYS = {API: SECRET, WORKER: TOKEN}
FILES = {API: "meta-api.env", WORKER: "meta-worker.env"}
EMPTY = b'{"object":"page","entry":[]}'


class Stop(Exception):
    """Only static labels, service names and numeric codes are safe to report."""


def require(test, label):
    if not test:
        raise Stop(label)


def request(host, path, headers=None, body=None):
    # Direct HTTPS only. Do not follow redirects or log URLs, body or headers.
    conn = http.client.HTTPSConnection(host, timeout=25)
    try:
        conn.request("POST" if body is not None else "GET", path, body, headers or {})
        response = conn.getresponse()
        try:
            result = json.loads(response.read(1024 * 1024))
        except ValueError:
            result = None
        return response.status, result
    finally:
        conn.close()


def digest(key, message):
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def fields(row, key):
    values = row.get(key)
    require(isinstance(values, list), "Cannot read existing subscription fields")
    names = set()
    for item in values:
        name = item.get("name") if isinstance(item, dict) else item
        require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_]+", name),
                "Unexpected subscription field")
        names.add(name)
    return names


class Meta:
    def __init__(self, args, api, worker):
        self.url = args.callback
        require(re.fullmatch(r"https://[A-Za-z0-9.-]+/api/leads/facebook", self.url),
                "Check public HTTPS callback")
        self.target = urlsplit(self.url)
        self.app, self.page = args.app_id, args.page_id
        self.secret, self.page_token = api[SECRET], worker[TOKEN]
        self.verify = api["META_VERIFY_TOKEN"]
        self.version = worker.get("META_GRAPH_VERSION", "v27.0")
        require(re.fullmatch(r"v[0-9]{1,2}\.[0-9]", self.version), "Check Graph version")
        require(re.fullmatch("[0-9]{1,32}", self.app) and re.fullmatch("[0-9]{1,32}", self.page)
                and api.get("META_APP_ID") == self.app
                and api.get("META_PAGE_ID") == worker.get("META_PAGE_ID") == self.page
                and self.verify, "Check app, Page and verification settings")
        require(re.fullmatch("[a-fA-F0-9]{32}", self.secret), "Invalid App Secret format")
        require(re.fullmatch("[A-Za-z0-9._~-]{20,4096}", self.page_token), "Invalid Page token format")

    def callback(self, signed=False):
        host, path = self.target.hostname, self.target.path
        if not signed:
            code, data = request(host, path)
            require(code == 403 and data == {"detail": "Verification failed"},
                    f"Check callback GET (HTTP {code})")
            return
        # No lead IDs, no database writes. Broken signature verification must fail closed.
        for signature, expected in [("0" * 64, 403), (digest(self.secret, EMPTY), 200)]:
            code, data = request(host, path, {"X-Hub-Signature-256": "sha256=" + signature,
                                            "Content-Type": "application/json"}, EMPTY)
            require(code == expected and (expected != 200 or data == {"status": "ok"}),
                    f"Check callback signature (HTTP {code}, expected {expected})")

    def graph(self, path, label, *, app=False, query=None, form=None):
        token = f"{self.app}|{self.secret}" if app else self.page_token
        params = dict(query or {})
        headers = {"Authorization": "Bearer " + token}
        body = None
        if not app:
            params["appsecret_proof"] = digest(self.secret, token.encode())
        if form is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urlencode({**params, **form}).encode()
            params = {}
        suffix = "?" + urlencode(params) if params else ""
        code, data = request("graph.facebook.com", f"/{self.version}/{path}{suffix}", headers, body)
        if code != 200 or not isinstance(data, dict) or "error" in data:
            error = data.get("error") if isinstance(data, dict) else None
            number = error.get("code") if isinstance(error, dict) else None
            detail = f", Graph {number}" if type(number) is int else ""
            raise Stop(f"Check {label} (HTTP {code}{detail})")
        if form is not None:
            require(data.get("success") is True, f"Check {label} confirmation")
        return data

    def identity(self):
        data = self.graph("me", "Page token / App Secret", query={"fields": "id"})
        require(data.get("id") == self.page, "Wrong Page token, check the selected Page")

    def subscription(self, app):
        if app:
            path, label, key, wanted = f"{self.app}/subscriptions", "app subscriptions", "object", "page"
        else:
            path, label, key, wanted = f"{self.page}/subscribed_apps", "Page permissions", "id", self.app
        data = self.graph(path, label, app=app)
        rows = data.get("data")
        require(isinstance(rows, list) and not (data.get("paging") or {}).get("next")
                and all(isinstance(r, dict) and isinstance(r.get(key), str) for r in rows),
                "Incomplete subscription list, no changes to this list")
        matches = [r for r in rows if r[key] == wanted]
        require(len(matches) <= 1, "Ambiguous subscription")
        if not matches:
            return False, set()
        row = matches[0]
        if app:
            require(row.get("callback_url") == self.url, "Existing Page callback differs, stopped")
            names = fields(row, "fields")
            ready = row.get("active") is True and "leadgen" in names
            require(ready or not (names - {"leadgen"}), "Review existing multi-field app callback")
            return ready, names
        names = fields(row, "subscribed_fields")
        return "leadgen" in names, names

    def subscriptions(self, apply):
        # Read both before modifying either. Recheck each write before proceeding.
        app_ready, _ = self.subscription(True)
        page_ready, existing = self.subscription(False)
        print("App leadgen", "OK" if app_ready else "pending",
              "| Page leadgen", "OK" if page_ready else "pending", flush=True)
        if not apply:
            return app_ready and page_ready
        if not app_ready:
            self.graph(f"{self.app}/subscriptions", "app callback verification", app=True, form={
                "object": "page", "callback_url": self.url, "verify_token": self.verify,
                "fields": "leadgen", "include_values": "true"})
            require(self.subscription(True)[0], "App verification pending, retry check")
            print("OK app callback verified by Meta", flush=True)
        if not page_ready:
            ready, current = self.subscription(False)
            require(existing <= current, "Page fields changed, check again")
            if not ready:
                self.graph(f"{self.page}/subscribed_apps", "Page subscription", form={
                    "subscribed_fields": ",".join(sorted(current | {"leadgen"}))})
                ready, confirmed = self.subscription(False)
                require(ready and current <= confirmed, "Check Page subscription after update")
        print("OK app and Page leadgen subscriptions", flush=True)
        return True


def run(cmd, input_bytes=None, timeout=60):
    p = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout, check=False)
    # Both outputs may contain secrets, contact data or a rendered environment.
    require(p.returncode == 0, "Check Docker Compose, service state and selected release")
    return p.stdout


def compose(*args, **kw):
    return run(["docker", "compose", "-f", "docker-compose.yml", *args], **kw)


def snapshot():
    return json.loads(compose("config", "--format", "json"))


def check_running(config):
    needs_restart = []
    for service, key in KEYS.items():
        spec = config["services"][service]
        cid = compose("ps", "-q", service).decode().strip()
        require(re.fullmatch("[0-9a-f]{12,64}", cid), f"Check running {service} instance count")
        info, = json.loads(run(["docker", "inspect", cid]))
        image = run(["docker", "image", "inspect", "--format", "{{.Id}}", spec["image"]])
        require(info["State"]["Running"] and info["Image"] == image.decode().strip()
                and info["Config"]["Image"] == spec["image"], f"Check {service} image before restart")
        env = dict(item.split("=", 1) for item in info["Config"]["Env"] if "=" in item)
        desired = spec["environment"]
        require(all(env.get(k) == v for k, v in desired.items() if k != key and v is not None),
                f"Resolve pending environment changes in {service}")
        require(not env.get(key) or env.get(key) == desired.get(key),
                f"Existing {key} differs, stopped")
        require(not env.get(TOKEN if key == SECRET else SECRET), "Check credential separation")
        if not env.get(key):
            needs_restart.append(service)
    return needs_restart


def hidden(key):
    # Never fall back to echoed input.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(f"{key} (hidden): ").strip()


def worker_check(token):
    # This one process inherits the worker's real DB and routing, without
    # restarting it or persisting the candidate token in docker exec arguments.
    script = """
import os,sys,contextlib,io
os.environ['META_PAGE_ACCESS_TOKEN'] = sys.stdin.read()
with contextlib.redirect_stdout(io.StringIO()) as messages:
    from backend import meta_check
    code = meta_check.main()
    if code == 0:
        try:
            for form in meta_check.meta._routes():
                meta_check.meta._graph(form + '/leads', {'fields':'id,form_id,ad_id','limit':1})
        except Exception:
            print('CHECK ad_id access')
            code = 1
print('OK' if code == 0 else messages.getvalue().strip().splitlines()[-1])
"""
    result = compose("exec", "-T", WORKER, "python", "-c", script,
                     input_bytes=token.encode(), timeout=180).decode().strip().splitlines()[-1]
    if result != "OK":
        for phrase in ("CHECK ad_id access", "CHECK Graph access", "CHECK active branch",
                       "CHECK CRM users", "CHECK META_PAGE_ID", "CHECK database",
                       "MISSING meta_lead_events", "CHECK Page token"):
            if result.startswith(phrase):
                raise Stop(phrase)
        raise Stop("Check worker database, forms, lead access and branch mapping")
    print("OK worker database, routes and Graph reads", flush=True)


def replace_empty(raw, key, value):
    # Accept only a simple, empty assignment or an absent key. Never rotate
    # existing secrets, change another line, or interpolate arbitrary text.
    pattern = rb"(?m)^[ \t]*(?:export[ \t]+)?" + key.encode() + rb"[ \t]*=[^\r\n]*"
    matches = list(re.finditer(pattern, raw))
    line = (key + "=" + value).encode()
    require(len(matches) <= 1, f"Duplicate {key}")
    if not matches:
        return raw + (b"" if raw.endswith(b"\n") else b"\n") + line + b"\n"
    match = matches[0]
    require(match.group().split(b"=", 1)[1].strip() in (b"", b'""', b"''"),
            f"Refusing to replace {key}")
    return raw[:match.start()] + line + raw[match.end():]


def atomic(path, data, owner):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        name = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.fchown(out.fileno(), owner.st_uid, owner.st_gid)
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def install(config, directory, values):
    require(directory.is_absolute() and directory.resolve() == directory
            and not directory.stat().st_mode & 0o022, "Check protected secrets directory")
    files = []
    for service, value in values.items():
        path = directory / FILES[service]
        owner = path.lstat()
        require(stat.S_ISREG(owner.st_mode) and owner.st_nlink == 1
                and not owner.st_mode & 0o022, "Check service env file permissions")
        before = path.read_bytes()
        key = KEYS[service]
        files.append((path, before, replace_empty(before, key, value), owner))
        config["services"][service]["environment"][key] = value
    # Do not restart anything unless only the requested values changed and
    # Compose resolves them into the right services, with no cross-service leaks.
    applied = []
    try:
        for path, before, after, owner in files:
            require(path.read_bytes() == before, "Concurrent env change")
            atomic(path, after, owner)
            applied.append((path, before, after, owner))
        require(snapshot() == config, "Check Compose env_file mapping or concurrent changes")
    except BaseException:
        for path, before, after, owner in reversed(applied):
            if path.read_bytes() == after:
                atomic(path, before, owner)
        raise


def counts():
    script = """
from backend.database import SessionLocal
from sqlalchemy import text
import json,os
with SessionLocal() as s:
    rows = s.execute(text('SELECT branch_id, count(*), count(processed_at) FROM meta_lead_events WHERE page_id=:p GROUP BY branch_id'), {'p':os.environ['META_PAGE_ID']})
    print(json.dumps([list(r) for r in rows]))
"""
    rows = json.loads(compose("exec", "-T", WORKER, "python", "-c", script).splitlines()[-1])
    if not rows:
        print("Inbox empty at this check")
    for branch, received, done in rows:
        require(all(type(i) is int for i in (received, done))
                and (type(branch) is int or branch is None), "Check counters")
        print("Branch", branch, "| received", received, "| processed", done)


def connect(args):
    config = snapshot()
    pending = check_running(config)
    env = {s: config["services"][s]["environment"].copy() for s in KEYS}
    require(env[WORKER].get("META_FORM_SYNC", "true").lower() == "true",
            "Enable META_FORM_SYNC on worker")
    require(env[API].get("META_APP_ID") == args.app_id and
            all(e.get("META_PAGE_ID") == args.page_id for e in env.values()),
            "Check deployed app and Page IDs")
    values = {}
    for service, key in KEYS.items():
        if not env[service].get(key):
            values[service] = env[service][key] = hidden(key)
    meta = Meta(args, env[API], env[WORKER])
    meta.callback()
    meta.identity()
    meta.subscription(True)
    worker_check(meta.page_token)
    if not args.apply:
        ready = meta.subscriptions(False)
        if not pending:
            meta.callback(signed=True)
            counts()
        if pending or not ready:
            print("Setup pending. No changes applied.")
            return 2
        return 0
    if values:
        require(config == snapshot(), "Compose changed during checks, retry")
        install(config, args.secrets_dir, values)
        print("OK service env files verified", flush=True)
    # Never run migrations, pull/build images or recreate unrelated services.
    for service in pending:
        print("Applying configuration to", service, flush=True)
        compose("up", "-d", "--no-deps", "--no-build", "--pull", "never", service, timeout=180)
    require(not check_running(config), "Check services after restart")
    if pending:
        worker_check(meta.page_token)
    print("OK automatic sync configured. Checking webhook separately.", flush=True)
    for attempt in range(12):
        try:
            meta.callback(signed=True)
            break
        except (OSError, Stop, http.client.HTTPException):
            if attempt == 11:
                raise
            time.sleep(2)
    print("OK callback signature checks", flush=True)
    meta.subscriptions(True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--callback", required=True)
    parser.add_argument("--page-id", required=True)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--project", help="Compose project name used by the running services")
    parser.add_argument("--secrets-dir", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="install missing keys and enable subscriptions")
    args = parser.parse_args()
    if args.project:
        os.environ["COMPOSE_PROJECT_NAME"] = args.project
    try:
        status = connect(args)
    except Stop as error:
        print("STOP", error)
        status = 1
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        print("Stopped. Use an interactive terminal with hidden input.")
        return 1
    except Exception as error:
        print("STOP check Compose, network and service configuration", type(error).__name__)
        status = 1
    if args.apply:
        try:
            counts()
        except Exception:
            print("Counters unavailable")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
