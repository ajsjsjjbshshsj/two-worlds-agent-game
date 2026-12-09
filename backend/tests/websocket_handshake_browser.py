"""Real Chromium handshake against the real API and cookie.

Fake WebSocket clients are not a substitute. From backend:

    uv run --locked python -m tests.websocket_handshake_browser
"""

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from tests.contracts.support import Platform
from tests.identity_support import ORIGIN, unique_email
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
        actor = register(http, root, unique_email(), "守灯人")
        partner = register(http, root, unique_email(), "伙伴")
        _, _, pair = game.pair(a=actor, b=partner)
        save = game.save(actor, pair)
        revoked_actor = register(http, root, unique_email(), "另一人")
        http.delete(
            "/api/sessions/current",
            headers={"Cookie": f"tw_session={revoked_actor.token}", "Origin": ORIGIN},
        )
    ws_url = api.replace("http://", "ws://") + f"/api/ws/saves/{save['id']}"
    executable = os.environ.get("CHROMIUM_PATH")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        try:
            valid = handshake(browser, ui, api, ws_url, actor.token)
            assert valid["opened"] is True
            assert valid["messages"], "authenticated socket sent no snapshot"
            payload = json.loads(valid["messages"][0])
            assert payload["type"] == "snapshot"
            assert payload["save"]["id"] == save["id"]
            assert "token" not in valid["messages"][0]
            print(
                f"Chromium valid cookie: opened, close {valid['code']}, snapshot received"
            )

            recover_three_times(browser, ui, api, save["id"], actor)

            forged = handshake(browser, ui, api, ws_url, "tw_session_" + "Z" * 43)
            assert forged["opened"] is False
            assert forged["messages"] == []
            assert forged["code"] == 1006
            print(
                f"Chromium forged cookie: no snapshot, CloseEvent.code {forged['code']}"
            )

            expire_session(root, actor.account_id)
            expired = handshake(browser, ui, api, ws_url, actor.token)
            assert expired["opened"] is False
            assert expired["messages"] == []
            assert expired["code"] == 1006
            print(
                f"Chromium expired cookie: no snapshot, CloseEvent.code {expired['code']}"
            )

            revoked = handshake(browser, ui, api, ws_url, revoked_actor.token)
            assert revoked["opened"] is False
            assert revoked["messages"] == []
            assert revoked["code"] == 1006
            print(
                f"Chromium revoked cookie: no snapshot, CloseEvent.code {revoked['code']}"
            )

            foreign = foreign_origin(browser, api, ws_url, actor.token)
            assert foreign["opened"] is False
            assert foreign["messages"] == []
            assert foreign["code"] == 1006
            print(
                f"Chromium bad origin: no snapshot, CloseEvent.code {foreign['code']}"
            )
        finally:
            browser.close()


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


def recover_three_times(browser, ui, api, save_id, actor):
    context = browser.new_context()
    context.add_cookies([session_cookie(api, actor.token)])
    page = context.new_page()
    commands = []
    page.on(
        "request",
        lambda request: (
            commands.append(request.url)
            if request.method == "POST" and request.url.endswith("/commands")
            else None
        ),
    )
    page.add_init_script(
        """(() => {
            window.__saveSockets = [];
            const Native = WebSocket;
            window.WebSocket = function(url, protocols) {
                const socket = new Native(url, protocols);
                if (String(url).includes('/api/ws/saves/')) window.__saveSockets.push(socket);
                return socket;
            };
            window.WebSocket.prototype = Native.prototype;
            window.WebSocket.OPEN = Native.OPEN;
            window.WebSocket.CONNECTING = Native.CONNECTING;
            window.WebSocket.CLOSING = Native.CLOSING;
            window.WebSocket.CLOSED = Native.CLOSED;
        })()"""
    )
    page.goto(f"{ui}/saves/{save_id}")
    page.wait_for_function(
        "() => window.__saveSockets.some(socket => socket.readyState === WebSocket.OPEN)",
        timeout=20000,
    )
    for _ in range(3):
        before = page.evaluate("window.__saveSockets.length")
        page.context.set_offline(True)
        page.wait_for_function("navigator.onLine === false")
        page.evaluate("window.dispatchEvent(new Event('offline'))")
        page.context.set_offline(False)
        page.wait_for_function("navigator.onLine === true")
        page.evaluate("window.dispatchEvent(new Event('online'))")
        page.wait_for_function(
            "(before) => window.__saveSockets.slice(before).some(socket => socket.readyState === WebSocket.OPEN)",
            arg=before,
            timeout=20000,
        )
    page.route(
        "**/api/me",
        lambda route: route.fulfill(
            status=401,
            content_type="application/json",
            body='{"error":{"code":"UNAUTHENTICATED","message":"no"}}',
        ),
    )
    marked = page.evaluate("window.__saveSockets.length")
    page.context.set_offline(True)
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    page.context.set_offline(False)
    page.evaluate("window.dispatchEvent(new Event('online'))")
    page.wait_for_timeout(3000)
    added = page.evaluate(
        "(marked) => window.__saveSockets.length - marked", arg=marked
    )
    expect(page.get_by_text("会话已失效", exact=False)).to_be_visible()
    assert added <= 2
    assert commands == []

    page.unroute("**/api/me")
    page.route("**/api/me", lambda route: None)
    marked = page.evaluate("window.__saveSockets.length")
    page.wait_for_timeout(6000)
    hung = page.evaluate("(marked) => window.__saveSockets.length - marked", arg=marked)
    assert hung <= 2
    page.evaluate("() => { window.__stopped = true }")
    context.close()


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
