"""A made-up OpenAI for Sign in with ChatGPT (askcat_server/chatgpt.py), served on this computer: its OpenID configuration and keys, the
authorize page (which answers at once, as if the person had signed in and agreed), the token endpoint (codes, PKCE, rotating refresh tokens,
reuse found out), revocation, /v1/models and /v1/responses as the preview takes them. Nothing here is OpenAI's: no real sign-in, no real
token. Its RSA key is made here, with the standard library, for each run.

    fake = Fake(); fake.start()   # fake.url: http://127.0.0.1:<port>; fake.api: <url>/v1
    fake.mode = 'limit'           # how /v1/responses answers next (see `respond`)
"""
import base64, hashlib, http.server, json, secrets, socket, threading, time
from urllib.parse import parse_qs, urlencode, urlsplit


def _prime(bits: int) -> int:
    while True:
        n = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and _probably(n):
            return n


def _probably(n: int) -> bool:
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2; r += 1
    for _ in range(24):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def rsa(bits=2048):
    e = 65537
    while True:
        p, q = _prime(bits // 2), _prime(bits // 2)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e and (p * q).bit_length() == bits:
            return p * q, e, pow(e, -1, phi)


b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
INFO = bytes.fromhex('3031300d060960864801650304020105000420')


def sign(n, d, kid, claims, alg='RS256'):
    h = b64(json.dumps({'alg': alg, 'kid': kid, 'typ': 'JWT'}).encode()) + '.' + b64(json.dumps(claims).encode())
    k = (n.bit_length() + 7) // 8
    t = INFO + hashlib.sha256(h.encode()).digest()
    em = b'\x00\x01' + b'\xff' * (k - len(t) - 3) + b'\x00' + t
    return h + '.' + b64(pow(int.from_bytes(em, 'big'), d, n).to_bytes(k, 'big'))


def free() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


FORBIDDEN = ('temperature', 'top_p', 'max_output_tokens', 'previous_response_id', 'user', 'metadata', 'background', 'conversation', 'truncation', 'prompt', 'safety_identifier')


class Fake:
    def __init__(self, access_seconds=3600):
        self.n, self.e, self.d = rsa()
        self.kid = 'k' + secrets.token_hex(4)
        self.access_seconds = access_seconds
        self.codes, self.access, self.refresh = {}, {}, {}  # code -> grant; token -> {sub, client, until}; refresh -> {sub, client, used, revoked}
        self.clients = {}            # issued client_id -> sub
        self.subject = 'user-' + secrets.token_hex(4)
        self.email = 'someone@example.test'
        self.mode = 'ok'             # (responses: ok, tool, limit, ineligible, invalid_user, unsupported, unavailable, failed_limit, cut, detail401)
        self.authorize_mode = 'ok'   # (ok, denied, noplan, noclient, otherclient)
        self.refresh_delay = 0.0
        self.authorize_delay = 0.0
        self.refresh_fails = ''      # ('' or an error code the next refresh gets)
        self.log = []                # (what was asked, in order: (kind, details))
        self.bodies = []             # (the Responses bodies)
        self.reused = 0
        self.revoked = []
        self.lock = threading.Lock()

    # ---------- serving ----------
    def start(self, port=None):
        fake = self
        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            def log_message(self, *a): pass
            def do_GET(self): fake.handle(self, 'GET')
            def do_POST(self): fake.handle(self, 'POST')
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', port or free()), H)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.api = self.url + '/v1'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.server.shutdown()

    def _send(self, h, status, body=None, headers=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b'')
        h.send_response(status)
        for k, v in (headers or {}).items():
            h.send_header(k, v)
        if body is not None and raw is None:
            h.send_header('Content-Type', 'application/json')
        h.send_header('Content-Length', str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def handle(self, h, method):
        u = urlsplit(h.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        body = h.rfile.read(int(h.headers.get('Content-Length') or 0)) if method == 'POST' else b''
        if u.path == '/.well-known/openid-configuration':
            return self._send(h, 200, {'issuer': self.url, 'authorization_endpoint': self.url + '/api/accounts/authorize', 'token_endpoint': self.url + '/api/accounts/oauth/token',
                                       'jwks_uri': self.url + '/.well-known/jwks.json', 'revocation_endpoint': self.url + '/oauth/revoke'})
        if u.path == '/.well-known/jwks.json':
            k = (self.n.bit_length() + 7) // 8
            return self._send(h, 200, {'keys': [{'kty': 'RSA', 'kid': self.kid, 'alg': 'RS256', 'use': 'sig', 'n': b64(self.n.to_bytes(k, 'big')), 'e': b64(self.e.to_bytes(3, 'big'))}]})
        if u.path == '/api/accounts/authorize':
            return self.authorize(h, q)
        if u.path == '/api/accounts/oauth/token' and method == 'POST':
            return self.token(h, {k: v[0] for k, v in parse_qs(body.decode()).items()})
        if u.path == '/oauth/revoke' and method == 'POST':
            f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            self.log.append(('revoke', f.get('token_type_hint')))
            r = self.refresh.get(f.get('token'))
            if r and r['client'] == f.get('client_id'):
                r['revoked'] = True
                self.revoked.append(f['token'])
            return self._send(h, 200, raw=b'')
        if u.path == '/v1/models':
            who = self.bearer(h)
            if not who:
                return self._send(h, 401, {'error': {'message': 'no', 'code': 'invalid_token'}})
            self.log.append(('models', who['sub']))
            return self._send(h, 200, {'models': [{'slug': 'gpt-6-fake', 'display_name': 'GPT-6 (fake)', 'visibility': 'list'},
                                                  {'slug': 'hidden-one', 'display_name': 'Hidden', 'visibility': 'hide'},
                                                  {'slug': 'gpt-6-mini-fake', 'display_name': 'GPT-6 mini (fake)', 'visibility': 'list'}]})
        if u.path == '/v1/responses' and method == 'POST':
            return self.respond(h, json.loads(body or b'{}'))
        return self._send(h, 404, {'error': 'not here'})

    def bearer(self, h):
        tok = (h.headers.get('Authorization') or '').removeprefix('Bearer ')
        a = self.access.get(tok)
        return a if a and a['until'] > time.time() else None

    # ---------- signing in ----------
    def authorize(self, h, q):
        time.sleep(self.authorize_delay)
        self.log.append(('authorize', dict(q)))
        red = q.get('redirect_uri', '')
        ru = urlsplit(red)
        ok = (q.get('response_type') == 'code' and ru.scheme == 'http' and ru.hostname == '127.0.0.1' and ru.path == '/auth/callback' and q.get('code_challenge_method') == 'S256'
              and q.get('scope') == 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct' and q.get('resource') == self.api
              and q.get('state') and q.get('nonce') and q.get('code_challenge') and q.get('ext_agent_host_id', '').startswith('urn:uuid:'))
        dynamic = q.get('client_id') == 'dynamic_agent_client'
        ok = ok and (dynamic and q.get('agent_name_hint') == 'askcat' or not dynamic and 'agent_name_hint' not in q and q.get('client_id') in self.clients)
        if not ok:
            return self._send(h, 400, {'error': 'invalid_request'})
        back = {'state': q['state']}
        if self.authorize_mode == 'denied':
            back['error'] = 'access_denied'
        else:
            cid = 'oaiapp_' + secrets.token_hex(6) if dynamic else q['client_id']
            self.clients[cid] = self.subject
            code = 'code-' + secrets.token_urlsafe(12)
            scope = 'openid profile email offline_access resource.invoke' + ('' if self.authorize_mode == 'noplan' else ' chatgpt.tokens.use.direct')
            self.codes[code] = {'client': cid, 'challenge': q['code_challenge'], 'redirect': red, 'nonce': q['nonce'], 'scope': scope, 'used': False}
            back['code'] = code
            back['scope'] = scope
            if dynamic and self.authorize_mode != 'noclient':
                back['client_id'] = cid
            if self.authorize_mode == 'otherclient':
                back['client_id'] = 'oaiapp_someoneelse'
        self.last_redirect = red + '?' + urlencode(back)
        return self._send(h, 302, raw=b'', headers={'Location': self.last_redirect})

    def tokens_for(self, sub, client, scope, nonce=None):
        access, refresh = 'at-' + secrets.token_urlsafe(24), 'rt-' + secrets.token_urlsafe(24)
        self.access[access] = {'sub': sub, 'client': client, 'until': time.time() + self.access_seconds}
        self.refresh[refresh] = {'sub': sub, 'client': client, 'used': False, 'revoked': False, 'scope': scope}
        now = int(time.time())
        claims = {'iss': self.url, 'aud': client, 'sub': sub, 'email': self.email, 'name': 'Someone', 'iat': now, 'exp': now + 3600, **({'nonce': nonce} if nonce else {})}
        return {'access_token': access, 'refresh_token': refresh, 'id_token': sign(self.n, self.d, self.kid, claims), 'token_type': 'Bearer', 'expires_in': self.access_seconds, 'scope': scope, 'earliest_refresh_at': now}

    def token(self, h, f):
        if f.get('grant_type') == 'authorization_code':
            c = self.codes.get(f.get('code'))
            self.log.append(('code', f.get('client_id')))
            want = base64.urlsafe_b64encode(hashlib.sha256((f.get('code_verifier') or '').encode()).digest()).rstrip(b'=').decode()
            if not c or c['used'] or c['client'] != f.get('client_id') or c['redirect'] != f.get('redirect_uri') or c['challenge'] != want or f.get('resource') != self.api:
                return self._send(h, 400, {'error': 'invalid_grant'})
            c['used'] = True
            return self._send(h, 200, self.tokens_for(self.clients[c['client']], c['client'], c['scope'], c['nonce']))
        if f.get('grant_type') == 'refresh_token':
            time.sleep(self.refresh_delay)
            with self.lock:
                self.log.append(('refresh', f.get('client_id')))
                if self.refresh_fails:
                    code, self.refresh_fails = self.refresh_fails, ''
                    return self._send(h, 400, {'error': code})
                r = self.refresh.get(f.get('refresh_token'))
                if not r or r['revoked'] or r['client'] != f.get('client_id') or f.get('resource') != self.api or 'scope' in f:
                    return self._send(h, 400, {'error': 'invalid_grant'})
                if r['used']:
                    self.reused += 1
                    return self._send(h, 400, {'error': 'refresh_token_reused'})
                r['used'] = True
                out = self.tokens_for(r['sub'], r['client'], r['scope'])
                return self._send(h, 200, out)
        return self._send(h, 400, {'error': 'unsupported_grant_type'})

    # ---------- answering ----------
    def respond(self, h, body):
        who = self.bearer(h)
        if self.mode == 'detail401' or not who:
            return self._send(h, 401, {'detail': 'not accepted'})
        self.bodies.append(body)
        bad = [k for k in FORBIDDEN if k in body]
        if bad or body.get('store') is not False or body.get('stream') is not True or not isinstance(body.get('input'), list) or any(i.get('role') == 'system' for i in body['input'] if isinstance(i, dict)):
            return self._send(h, 400, {'error': {'code': 'subscription_sharing_unsupported_capability', 'param': (bad or ['body'])[0], 'message': 'not taken'}})
        if any(t.get('type') != 'namespace' for t in body.get('tools') or []):
            return self._send(h, 400, {'error': {'code': 'subscription_sharing_unsupported_capability', 'param': 'tools', 'message': 'not in a namespace'}})
        codes = {'limit': (429, 'subscription_sharing_usage_limit_exceeded'), 'ineligible': (403, 'subscription_sharing_user_not_eligible'),
                 'invalid_user': (401, 'subscription_sharing_invalid_user'), 'unsupported': (400, 'subscription_sharing_unsupported_capability'),
                 'unavailable': (503, 'subscription_sharing_usage_unavailable')}
        if self.mode in codes:
            st, code = codes[self.mode]
            return self._send(h, st, {'error': {'code': code, 'param': 'tools' if self.mode == 'unsupported' else None, 'message': code}})
        ev = [{'type': 'response.created'}]
        if self.mode == 'tool' and not any(i.get('type') == 'function_call_output' for i in body['input']):
            ev += [{'type': 'response.output_item.added', 'item': {'type': 'function_call', 'id': 'fc_1', 'call_id': 'call_1', 'name': body['tools'][0]['tools'][0]['name'], 'namespace': 'askcat'}},
                   {'type': 'response.function_call_arguments.delta', 'item_id': 'fc_1', 'delta': '{}'}]
        else:
            ev += [{'type': 'response.output_text.delta', 'delta': 'Hello from '}, {'type': 'response.output_text.delta', 'delta': 'the plan.'}]
        if self.mode == 'failed_limit':
            ev += [{'type': 'response.failed', 'response': {'error': {'code': 'subscription_sharing_usage_limit_exceeded', 'message': 'limit'}}}]
        elif self.mode != 'cut':
            ev += [{'type': 'response.completed', 'response': {'usage': {'input_tokens': 9, 'output_tokens': 4, 'total_tokens': 13}}}]
        raw = ''.join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in ev).encode()
        return self._send(h, 200, raw=raw, headers={'Content-Type': 'text/event-stream'})
