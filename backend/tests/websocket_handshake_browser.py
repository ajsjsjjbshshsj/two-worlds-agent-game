"""Real Chromium handshake against the real API and cookie.

Fake WebSocket clients are not a substitute. From backend:

    uv run --locked python -m tests.websocket_handshake_browser
"""

from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from tests.contracts.support import Platform
from tests.identity_support import unique_email
from tests.lighthouse_signal_browser import serve
from tests.restart_support import register
from twoworlds.domain.persistence import AccountRecord
from twoworlds.storage.sqlite import SQLiteRepository


def main():
    serve(play, "1.0.0")
    print(
        "Chromium handshake: valid snapshot, rejected cookies stay empty, "
        "bad origin is refused, 401 stops private access, and three "
        "network recoveries do not submit a command"
    )


def play(root, api, ui):
    import httpx

    with httpx.Client(base_url=api, trust_env=False) as http:
        game = Platform(http, lambda: None)
        partner = register(http, root, unique_email(), "伙伴")
        sessions = {}
        for purpose in ("network", "hung", "expired", "revoked", "origin"):
            actor = register(http, root, unique_email(), "守灯人")
            _, _, pair = game.pair(a=actor, b=partner)
            sessions[purpose] = (actor, game.save(actor, pair)["id"])
    executable = os.environ.get("CHROMIUM_PATH")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        try:
            actor, save_id = sessions["network"]
            recover_three_times(browser, ui, api, save_id, actor)
            assert_refused(
                "forged cookie",
                handshake(
                    browser, ui, api, socket_url(api, save_id), "tw_session_" + "Z" * 43
                ),
            )
            actor, save_id = sessions["expired"]
            assert_authorized(browser, ui, api, save_id, actor)
            expire_session(root, actor.account_id)
            assert_refused(
                "expired cookie",
                handshake(browser, ui, api, socket_url(api, save_id), actor.token),
            )
            actor, save_id = sessions["origin"]
            assert_authorized(browser, ui, api, save_id, actor)
            assert_refused(
                "bad origin",
                foreign_origin(browser, api, socket_url(api, save_id), actor.token),
            )
            assert_authorized(browser, ui, api, save_id, actor)
            actor, save_id = sessions["revoked"]
            revoke_during_recovery(browser, ui, api, save_id, actor)
            actor, save_id = sessions["hung"]
            recover_after_hung_verification(browser, ui, api, save_id, actor)
        finally:
            browser.close()


def socket_url(api, save_id):
    return api.replace("http://", "ws://") + f"/api/ws/saves/{save_id}"


def assert_refused(label, result):
    assert result == {"opened": False, "messages": [], "code": 1006}, label
    print(f"Chromium {label}: no open, no snapshot, close 1006", flush=True)


def assert_authorized(browser, ui, api, save_id, actor):
    result = handshake(browser, ui, api, socket_url(api, save_id), actor.token)
    assert result["opened"] and result["messages"], "expected a permitted save snapshot"
    payload = json.loads(result["messages"][0])
    assert payload["type"] == "snapshot" and payload["save"]["id"] == save_id
    assert "token" not in result["messages"][0]


def handshake(browser, ui, api, ws_url, token):
    context = browser.new_context()
    context.add_cookies([session_cookie(api, token)])
    page = context.new_page()
    page.goto(ui)
    try:
        return probe(page, ws_url)
    finally:
        context.close()


def foreign_origin(browser, api, ws_url, token):
    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietPage)
    port = server.server_address[1]
    Thread(target=server.serve_forever, daemon=True).start()
    context = browser.new_context()
    context.add_cookies([session_cookie(api, token)])
    page = context.new_page()
    try:
        page.goto(f"http://127.0.0.1:{port}/")
        return probe(page, ws_url)
    finally:
        context.close()
        server.shutdown()
        server.server_close()


@contextmanager
def running_game(browser, ui, api, save_id, actor):
    context = browser.new_context()
    context.add_cookies([session_cookie(api, actor.token)])
    page = context.new_page()
    requests = []
    page.on("request", lambda request: requests.append((request.method, request.url)))
    page.add_init_script(
        """(() => {
            window.saveConnections = [];
            const Native = WebSocket;
            window.WebSocket = new Proxy(Native, {
                construct(target, args) {
                    const url = new URL(args[0]);
                    if (!url.pathname.startsWith('/api/ws/saves/'))
                        return new target(...args);
                    // The server rejects upgrade requests with a query string.
                    if (window.refuseUpgrade) url.searchParams.set('test', 'refuse');
                    const socket = new target(url, ...args.slice(1));
                    const entry = {socket, opened: false, snapshots: [], code: null};
                    window.saveConnections.push(entry);
                    socket.addEventListener('open', () => entry.opened = true);
                    socket.addEventListener('close', event => entry.code = event.code);
                    socket.addEventListener('message', event => {
                        const message = JSON.parse(event.data);
                        if (message.type === 'snapshot') entry.snapshots.push(message.save.id);
                    });
                    return socket;
                }
            });
        })()"""
    )
    try:
        page.goto(f"{ui}/saves/{save_id}")
        wait_snapshot(page, save_id, 0)
        yield page, requests
        assert not any(
            method == "POST" and url.endswith("/commands") for method, url in requests
        )
    finally:
        context.close()


def wait_snapshot(page, save_id, first):
    page.wait_for_function(
        """([id, first]) => window.saveConnections.slice(first).some(
            e => e.socket.readyState === WebSocket.OPEN && e.snapshots.includes(id))""",
        arg=[save_id, first],
        polling=100,
        timeout=30000,
    )


def network(page, offline):
    page.context.set_offline(offline)
    page.wait_for_function(
        "online => navigator.onLine === online", arg=not offline, polling=100
    )
    page.evaluate(
        "event => window.dispatchEvent(new Event(event))",
        "offline" if offline else "online",
    )


def recover_three_times(browser, ui, api, save_id, actor):
    with running_game(browser, ui, api, save_id, actor) as (page, _):
        for _ in range(3):
            before = page.evaluate("window.saveConnections.length")
            network(page, True)
            network(page, False)
            wait_snapshot(page, save_id, before)
        print("Chromium ordinary network recovery: 3 fresh snapshots", flush=True)


def rejected_connections(page, first, total):
    page.wait_for_function(
        "([first, total]) => saveConnections.slice(first).filter(e => e.code === 1006).length >= total",
        arg=[first, total],
        polling=100,
        timeout=25000,
    )
    results = page.evaluate(
        "first => saveConnections.slice(first).map(({opened, snapshots, code}) => ({opened, snapshots, code}))",
        first,
    )
    assert results == [{"opened": False, "snapshots": [], "code": 1006}] * total, (
        results
    )


def assert_quiet(page, requests, save_id):
    def counts():
        return (
            page.evaluate("window.saveConnections.length"),
            sum(
                method == "GET" and url.endswith(f"/api/saves/{save_id}")
                for method, url in requests
            ),
        )

    prior = counts()
    # Observe longer than the application's 15 second HTTP polling period.
    page.wait_for_timeout(16000)
    assert counts() == prior


@contextmanager
def hold_identity_requests(page):
    cdp = page.context.new_cdp_session(page)
    held = []
    cdp.on("Fetch.requestPaused", lambda event: held.append(event["requestId"]))
    cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*/api/me"}]})
    try:
        yield held
    finally:
        cdp.send("Fetch.disable")
        cdp.detach()


def recover_after_hung_verification(browser, ui, api, save_id, actor):
    with running_game(browser, ui, api, save_id, actor) as (page, requests):
        with page.expect_response(
            lambda res: res.url.endswith("/api/me") and res.status == 200, timeout=55000
        ):
            with hold_identity_requests(page) as held:
                page.evaluate("window.refuseUpgrade = true")
                first = page.evaluate("saveConnections.length")
                network(page, True)
                network(page, False)
                rejected_connections(page, first, 2)
                assert held, (
                    "HTTP identity verification must be pending before fallback"
                )
                # Cover another verification deadline and backoff while the request is held.
                page.wait_for_timeout(6100)
                rejected_connections(page, first, 2)
                page.evaluate("window.refuseUpgrade = false")
        wait_snapshot(page, save_id, first + 2)
        assert page.evaluate("saveConnections.length") == first + 3
        print(
            "Chromium hung /api/me: 2 fallback attempts (1006), then HTTP 200 and 1 fresh snapshot",
            flush=True,
        )

        # Close an established socket without a network event. The application
        # must react to the next pre-open 1006 by requesting real HTTP identity.
        page.evaluate(
            "window.refuseUpgrade = true; saveConnections.at(-1).socket.close()"
        )
        with page.expect_response(
            lambda res: res.url.endswith("/api/me") and res.status == 200
        ):
            rejected_connections(page, first + 3, 1)
            page.evaluate("window.refuseUpgrade = false")
        wait_snapshot(page, save_id, first + 4)
        print(
            "Chromium pre-open 1006: real HTTP identity check 200, then fresh snapshot",
            flush=True,
        )

        page.get_by_role("link", name="返回书架", exact=False).click()
        page.wait_for_url("**/library")
        page.wait_for_function(
            "saveConnections.every(e => e.socket.readyState === WebSocket.CLOSED)",
            polling=100,
        )
        assert_quiet(page, requests, save_id)
        print(
            "Chromium route leave: 0 new connections and 0 save polls in 16 s",
            flush=True,
        )


def revoke_during_recovery(browser, ui, api, save_id, actor):
    import httpx

    with running_game(browser, ui, api, save_id, actor) as (page, requests):
        held = []
        page.route("**/api/me", lambda route: held.append(route))
        # Isolate the identity verdict from the parallel save fallback read.
        page.route(f"**/api/saves/{save_id}", lambda route: route.abort())
        first = page.evaluate("saveConnections.length")
        network(page, True)
        with httpx.Client(base_url=api, trust_env=False) as http:
            revoked = http.delete("/api/sessions/current", headers=actor.headers)
            assert revoked.status_code == 204 and not revoked.content
        network(page, False)
        rejected_connections(page, first, 1)
        assert held
        page.unroute("**/api/me")
        with page.expect_response(
            lambda res: res.url.endswith("/api/me") and res.status == 401
        ):
            held[0].continue_()
        expect(page.get_by_text("会话已失效", exact=False)).to_be_visible()
        expect(page.locator('[data-test="save-entry"]')).to_have_count(0)
        assert_quiet(page, requests, save_id)
        rejected_connections(page, first, 1)
        print(
            "Chromium revoked authorized cookie: DELETE 204, 1 attempt (1006), HTTP 401, no private save or retry",
            flush=True,
        )


def probe(page, ws_url):
    return page.evaluate(
        """(url) => new Promise((resolve) => {
            const messages = [];
            let opened = false;
            let settled = false;
            const socket = new WebSocket(url);
            const finish = (code) => {
                if (settled) return;
                settled = true;
                resolve({opened, code, messages});
            };
            const timer = setTimeout(() => finish(null), 4000);
            socket.addEventListener('open', () => { opened = true; });
            socket.addEventListener('message', (event) => {
                messages.push(String(event.data));
                clearTimeout(timer);
                socket.close();
            });
            socket.addEventListener('close', (event) => {
                clearTimeout(timer);
                finish(event.code);
            });
        })""",
        ws_url,
    )


def session_cookie(api, token):
    return {
        "name": "tw_session",
        "value": token,
        "url": api if api.startswith("http") else "http://" + api,
        "httpOnly": True,
        "sameSite": "Lax",
    }


def expire_session(root, account_id):
    repo = SQLiteRepository(root / "recovery.sqlite")
    try:
        account = repo.get_account(account_id)
        assert account is not None and account.sessions
        now = datetime.now(timezone.utc)
        session = account.sessions[0].model_copy(
            update={
                "created_at": now - timedelta(days=2),
                "expires_at": now - timedelta(days=1),
            }
        )
        candidate = account.model_copy(
            update={"sessions": (session,), "version": account.version + 1}
        )
        assert isinstance(candidate, AccountRecord)
        assert repo.compare_and_swap_account(account.id, account.version, candidate)
    finally:
        repo.close()


class QuietPage(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<!doctype html><title>foreign</title>"
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    main()
