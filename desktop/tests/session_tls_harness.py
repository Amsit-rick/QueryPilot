"""Opt-in loopback harness for native session isolation and scoped HTTPS QA.

Starts a separately owned packaged backend with the existing local config.
No OS trust-store changes, certificate bypass, credential recording or public
listener. A private TLS key lives only in a temporary directory until cleanup.
The HTTP endpoint observes cookie/header *presence*, never their values.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from dotenv import dotenv_values
import httpx

from scripts.verify_desktop_backend import write_report
from scripts.verify_desktop_live import loopback_url


def certificates(directory: Path) -> tuple[Path, Path]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'QueryPilot loopback QA only')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
                   .sign(key, hashes.SHA256()))
    cert, secret = directory / 'loopback-cert.pem', directory / 'loopback-key.pem'
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return cert, secret


def proxy(target: str, observe):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_args):
            pass

        def forward(self):
            if not self.path.startswith('/') or self.path.startswith('//'):
                self.send_error(400)
                return
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 <= size <= 4 * 1024 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(size) if size else b''
            hop = {'host', 'connection', 'transfer-encoding', 'content-length', 'accept-encoding'}
            headers = {k: v for k, v in self.headers.items() if k.lower() not in hop}
            try:
                with httpx.Client(trust_env=False, follow_redirects=False, timeout=30) as client:
                    response = client.request(self.command, target + self.path, headers=headers, content=body)
                if len(response.content) > 32 * 1024 * 1024:
                    self.send_error(502)
                    return
                if self.path.startswith('/api/v1/auth/refresh') and self.headers.get('User-Agent') != 'QueryPilot-HTTPS-QA':
                    observe({'path': '/api/v1/auth/refresh', 'refresh_cookie_present': 'query_pilot_refresh=' in self.headers.get('Cookie', ''),
                             'csrf_cookie_present': 'query_pilot_csrf=' in self.headers.get('Cookie', ''),
                             'authorization_present': bool(self.headers.get('Authorization')), 'http': response.status_code})
                self.send_response(response.status_code)
                for key, value in response.headers.multi_items():
                    if key.lower() not in hop | {'content-encoding'}:
                        self.send_header(key, value)
                self.send_header('Content-Length', str(len(response.content)))
                self.end_headers()
                self.wfile.write(response.content)
            except (httpx.HTTPError, OSError):
                self.close_connection = True

        do_GET = forward
        do_POST = forward
        do_OPTIONS = forward

    return Handler


def verification_code(error):
    """Retain SSL evidence even when HTTP wrappers suppress their cause."""
    pending, seen = [error], set()
    while pending and len(seen) < 16:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return current.verify_code
        pending.extend(item for item in (getattr(current, '__cause__', None), getattr(current, '__context__', None)) if item is not None)
    return None


def tls_checks(base: str, cert: Path, env_file: Path):
    checks = []

    def check(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})


    try:
        httpx.get(base + '/api/v1/desktop/manifest', trust_env=False, timeout=10)
    except httpx.ConnectError as error:
        check('default_trust_rejects_untrusted_certificate', verification_code(error) in {18, 19})
    else:
        check('default_trust_rejects_untrusted_certificate', False)
    context = ssl.create_default_context(cafile=str(cert))
    try:
        with httpx.Client(verify=context, trust_env=False, timeout=10) as client:
            client.get(base.replace('127.0.0.1', 'localhost') + '/api/v1/desktop/manifest')
    except httpx.ConnectError as error:
        check('trusted_certificate_still_checks_hostname', verification_code(error) in {62, 64})
    else:
        check('trusted_certificate_still_checks_hostname', False)
    values = dotenv_values(env_file)
    with httpx.Client(base_url=base, verify=context, trust_env=False, timeout=30,
                      headers={'User-Agent': 'QueryPilot-HTTPS-QA'}) as client:
        manifest = client.get('/api/v1/desktop/manifest')
        check('https_manifest', manifest.status_code == 200 and manifest.json().get('desktop_protocol') == 1)
        check('https_workspace', client.get('/workspace').status_code == 200)
        check('https_unauthenticated_denied', client.get('/api/v1/auth/me').status_code == 401)
        response = client.post('/api/v1/auth/login', json={'username': values.get('LOCAL_ADMIN_USERNAME') or 'admin', 'password': values.get('LOCAL_ADMIN_PASSWORD') or ''})
        check('https_existing_account_login', response.status_code == 200)
        if response.status_code != 200:
            return checks
        tokens = response.json()
        try:
            cookies = {cookie.name: cookie for cookie in client.cookies.jar}
            check('https_refresh_cookie_secure_and_httponly', cookies['query_pilot_refresh'].secure and cookies['query_pilot_refresh'].has_nonstandard_attr('HttpOnly'))
            denied = client.post('/api/v1/tasks', json={'question': 'HTTPS CSRF negative case'})
            check('https_cookie_only_csrf_denied', denied.status_code == 403)
            headers = {'Authorization': 'Bearer ' + tokens['access_token']}
            result = client.post('/api/v1/query', headers=headers, json={'question': 'HTTPS只读参数验收', 'datasource': 'mysql-main',
                                 'sql': 'SELECT region, SUM(amount) AS total_amount FROM sales WHERE region = :region GROUP BY region', 'params': {'region': '华东'}})
            value = result.json()
            check('https_parameterized_query_exact_result', result.status_code == 200 and not value.get('error') and len(value.get('rows', [])) == 1
                  and value['rows'][0][0] == '华东' and float(value['rows'][0][1]) == 45388.3)
        finally:
            logout = client.post('/api/v1/auth/logout', json={'refresh_token': tokens['refresh_token']})
            check('https_qa_session_logout', logout.status_code == 200)
    return checks


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    ready, backend_ready = args.output / 'harness-ready.json', args.output / 'backend-ready.json'
    stop = args.output / 'stop-harness'
    if ready.exists() or backend_ready.exists() or stop.exists():
        raise ValueError('E_QA_OUTPUT_IN_USE')
    report_path = args.output / 'session-tls-report.json'
    report = {'scope': 'native isolation observer and real packaged backend over loopback TLS with a caller-scoped test certificate',
              'backend_executable': str(args.executable.resolve()),
              'status': 'running', 'native_refresh_observations': [], 'os_trust_store_changed': False, 'certificate_verification_disabled': False}
    lock = threading.Lock()

    def observe(value):
        with lock:
            report['native_refresh_observations'].append(value)
            write_report(report_path, report)

    with tempfile.TemporaryDirectory(prefix='querypilot-tls-qa-') as temporary, (args.output / 'backend.log').open('wb') as log:
        child = subprocess.Popen([str(args.executable.resolve()), '--env-file', str(args.env_file.resolve()), '--ready-file', str(backend_ready.resolve()), '--watch-parent-stdin'],
                                 stdin=subprocess.PIPE, stdout=log, stderr=log, creationflags=0x08000000 if sys.platform == 'win32' else 0)
        servers = []
        try:
            deadline = time.monotonic() + 45
            while not backend_ready.exists():
                if child.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('E_QA_BACKEND_START')
                time.sleep(.1)
            target = loopback_url(backend_ready)
            cert, key = certificates(Path(temporary))
            for secure in (False, True):
                server = ThreadingHTTPServer(('127.0.0.1', 0), proxy(target, observe))
                if secure:
                    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    context.load_cert_chain(str(cert), str(key))
                    server.socket = context.wrap_socket(server.socket, server_side=True)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                servers.append(server)
            http_url = f'http://127.0.0.1:{servers[0].server_port}'
            https_url = f'https://127.0.0.1:{servers[1].server_port}'
            report['tls_checks'] = tls_checks(https_url, cert, args.env_file)
            report['tls_status'] = 'passed' if all(c['passed'] for c in report['tls_checks']) else 'failed'
            write_report(report_path, report)
            write_report(ready, {'http_url': http_url, 'https_url': https_url, 'backend_pid': child.pid, 'qa_pid': __import__('os').getpid()})
            print(json.dumps({'ready': str(ready), 'http_url': http_url, 'https_url': https_url, 'tls_status': report['tls_status']}, ensure_ascii=False), flush=True)
            deadline = time.monotonic() + 1800
            while not stop.exists() and time.monotonic() < deadline:
                time.sleep(.2)
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()
            child.stdin.close()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            ready.unlink(missing_ok=True)
            report['owned_backend_stopped'] = child.poll() is not None
    report['temporary_key_directory_removed'] = not Path(temporary).exists()
    report['status'] = 'completed'
    write_report(report_path, report)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env')
    parser.add_argument('--output', type=Path, required=True)
    try:
        run(parser.parse_args())
    except Exception as error:
        print(json.dumps({'status': 'failed', 'error_type': type(error).__name__}))
        raise SystemExit(1)
