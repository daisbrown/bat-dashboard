"""Optional HTTPS gateway with Keychain-backed HTTP Basic authentication.

Run alongside the local dashboard. The HTTP port remains separate; restrict it
before treating this gateway as the only access path.
"""
import base64
import hmac
import http.client
import os
import ssl
import threading
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import keyring

TLS_DIR = Path.home() / "Library" / "Application Support" / "BillsDashboard" / "tls"
SERVICE = "Bat Dashboard HTTPS"
USER = os.environ.get("BAT_DASHBOARD_USER", "dashboard")
KEYCHAIN_ACCOUNT = "dashboard"
MAX_BODY = 2 * 1024 * 1024
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
               "te", "trailer", "transfer-encoding", "upgrade"}
PASSWORD = keyring.get_password(SERVICE, KEYCHAIN_ACCOUNT)
CHANGE_REQUIRED = TLS_DIR / "password-change-required"
CHANGE_LOCK = threading.Lock()
if not PASSWORD:
    raise SystemExit("HTTPS password missing from macOS Keychain.")

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return  # URLs and authorization headers are private.

    def authenticated(self):
        value = self.headers.get("Authorization", "")
        if not value.startswith("Basic "):
            return False
        try:
            raw = base64.b64decode(value[6:], validate=True).decode("utf-8")
            username, password = raw.split(":", 1)
            return hmac.compare_digest(username, USER) and hmac.compare_digest(password.encode("utf-8"), PASSWORD.encode("utf-8"))
        except (ValueError, UnicodeError):
            return False

    def first_password_page(self, error=""):
        message = ("<p role='alert'>" + error + "</p>") if error else ""
        body = ("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Choose your password</title>
<style>body{font:18px system-ui;background:#11121c;color:#f4f0fb;max-width:36rem;margin:8vh auto;padding:20px}
form{display:grid;gap:14px}input,button{font:inherit;padding:12px;border-radius:8px}button{background:#b55fe9;color:white;border:0}p{line-height:1.5}</style>
</head><body><h1>Choose your password</h1><p>Choose a new password for Bat Dashboard. Use at least 12 characters.</p>""" + message +
"""<form method="post" action="/__change_password"><label>New password
<input name="password" type="password" minlength="12" maxlength="200" autocomplete="new-password" required></label>
<label>Confirm password <input name="confirmation" type="password" minlength="12" maxlength="200" autocomplete="new-password" required></label>
<button type="submit">Save password</button></form></body></html>""").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def change_first_password(self):
        global PASSWORD
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin", "")
        try:
            parsed = urlsplit(origin)
            if parsed.scheme != "https" or parsed.netloc.lower() != host:
                self.send_error(403)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 2048 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self.send_error(400)
                return
            fields = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True, strict_parsing=True)
            values, confirmation = fields.get("password", []), fields.get("confirmation", [])
            if len(values) != 1 or len(confirmation) != 1 or values[0] != confirmation[0] or not 12 <= len(values[0]) <= 200 or values[0] == PASSWORD:
                self.first_password_page("Passwords must match, be at least 12 characters, and differ from the temporary password.")
                return
            with CHANGE_LOCK:
                if not CHANGE_REQUIRED.exists():
                    self.send_error(409)
                    return
                keyring.set_password(SERVICE, KEYCHAIN_ACCOUNT, values[0])
                PASSWORD = values[0]
                CHANGE_REQUIRED.unlink()
            message = b"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Password saved</title><style>body{font:18px system-ui;background:#11121c;color:#f4f0fb;max-width:36rem;margin:8vh auto;padding:20px}a{color:#e3a3ff}</style></head><body><h1>Password saved</h1><p>Your new password is active. Open the dashboard and sign in with it.</p><p><a href="/">Open dashboard</a></p></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(message)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(message)
            self.close_connection = True
        except Exception:
            self.send_error(500, "Could not save the password")

    def handle_request(self):
        if not self.authenticated():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Bat Dashboard", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            return
        if self.headers.get("Transfer-Encoding"):
            self.send_error(400)
            return
        if CHANGE_REQUIRED.exists():
            if self.command == "POST" and self.path == "/__change_password":
                self.change_first_password()
            elif self.command in ("GET", "HEAD"):
                self.first_password_page()
            else:
                self.send_error(403, "Change your password first")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= length <= MAX_BODY:
            self.send_error(413)
            return
        body = self.rfile.read(length) if length else None
        headers = {k:v for k,v in self.headers.items()
                   if k.lower() not in HOP_HEADERS | {"authorization", "content-length"}}
        headers["Connection"] = "close"
        if body is not None:
            headers["Content-Length"] = str(len(body))
        connection = http.client.HTTPConnection("127.0.0.1", 8767, timeout=120)
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read()
            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() not in HOP_HEADERS | {"content-length"}:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except (OSError, http.client.HTTPException):
            self.send_error(502, "Dashboard unavailable")
        finally:
            connection.close()

    do_GET = do_POST = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = handle_request

def main():
    server = ThreadingHTTPServer(("0.0.0.0", 8768), Handler)
    server.daemon_threads = True
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(TLS_DIR / "server.crt", TLS_DIR / "server.key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()

if __name__ == "__main__":
    main()
