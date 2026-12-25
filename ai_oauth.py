"""Persistent OAuth authorization grants for Taskline's existing accounts.

Opaque tokens are stored only as hashes; refresh rotation is transactional.
"""
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import time
from urllib.parse import urlsplit
from authlib.oauth2.rfc7636 import create_s256_code_challenge

SCOPES = {
    'offline_access':'استمرار الاتصال بالتجديد التلقائي / Refresh authorized access',
    'tasks:read':'قراءة المهام والوسوم / Read tasks and labels',
    'tasks:write':'إنشاء وتعديل وإنجاز المهام / Write tasks',
    'tasks:delete':'حذف المهام / Delete tasks',
    'projects:read':'قراءة قوائم المهام / Read checklists',
    'projects:write':'تعديل قوائم المهام / Write checklists',
    'projects:delete':'حذف قوائم المهام / Delete checklists',
    'routines:read':'قراءة الروتين / Read routines',
    'routines:write':'تعديل الروتين / Write routines',
    'routines:delete':'حذف الروتين / Delete routines',
    'dreams:read':'قراءة الأحلام / Read dreams',
    'dreams:write':'تعديل الأحلام / Write dreams',
    'dreams:delete':'حذف الأحلام / Delete dreams',
    'finances:read':'قراءة العمليات المالية / Read finances',
    'finances:write':'تعديل العمليات المالية / Write finances',
    'finances:delete':'حذف العمليات المالية / Delete finances',
    'reports:read':'قراءة التقارير / Read reports',
    'settings:read':'قراءة إعدادات التطبيق / Read settings',
}
DEFAULT_SCOPES = 'tasks:read projects:read reports:read offline_access'
SUPPORTED_GRANTS = ('authorization_code', 'refresh_token')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class OAuthError(Exception):
    def __init__(self, error, description, status=400):
        self.error, self.description, self.status = error, description, status
        super().__init__(description)


def check_scopes(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise OAuthError('invalid_scope', 'Invalid scope')
    scopes = value.split()
    if not scopes or set(scopes) - set(SCOPES):
        raise OAuthError('invalid_scope', 'Unsupported scope')
    return ' '.join(sorted(set(scopes)))


def valid_redirect(uri, application_type='web'):
    if not isinstance(uri, str) or len(uri) > 2048 or any(c.isspace() for c in uri):
        return False
    try:
        url = urlsplit(uri)
        if not url.hostname or url.username or url.password or url.fragment:
            return False
        if url.scheme == 'https':
            return True
        return application_type == 'native' and url.scheme == 'http' and url.hostname in ('127.0.0.1', '::1', 'localhost') and bool(url.port)
    except ValueError:
        return False


def redirect_matches(client, uri):
    if not valid_redirect(uri, client.get('application_type', 'web')):
        return False
    if uri in client['redirect_uris']:
        return True
    u = urlsplit(uri)
    if client.get('application_type') == 'native' and u.scheme == 'http':
        return any((v.scheme, v.hostname, v.path, v.query) == (u.scheme, u.hostname, u.path, u.query)
                   for v in map(urlsplit, client['redirect_uris']))
    return False


def fetch_client_document(url):
    """CIMD: public HTTPS only, pinned DNS address, no redirects or internal egress."""
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.fragment or u.query or u.port not in (None,443) or u.path in ('','/'):
        raise OAuthError('invalid_client', 'Invalid client metadata URL')
    addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise OAuthError('invalid_client', 'Client metadata must use a public HTTPS address')
    conn = http.client.HTTPSConnection(u.hostname, timeout=5, context=ssl.create_default_context())
    conn._create_connection = lambda address, timeout, source_address=None: socket.create_connection((addresses[0][4][0],443), timeout)
    try:
        conn.request('GET',u.path,headers={'Accept':'application/json'})
        response = conn.getresponse()
        if response.status != 200 or 'application/json' not in response.getheader('Content-Type',''):
            raise OAuthError('invalid_client', 'Client metadata unavailable')
        raw = response.read(65537)
        if len(raw) > 65536:
            raise OAuthError('invalid_client','Client metadata too large')
        data = json.loads(raw)
        if data.get('client_id') != url:
            raise OAuthError('invalid_client', 'Client ID mismatch')
        return data
    finally:
        conn.close()


class OAuthStore:
    def __init__(self, accounts, issuer):
        self.accounts, self.issuer = accounts, issuer.rstrip('/')
        self.resource = self.issuer + '/mcp'
        self.access_ttl = int(os.environ.get('TASKLINE_ACCESS_TOKEN_SECONDS','3600'))
        self.refresh_ttl = int(os.environ.get('TASKLINE_REFRESH_TOKEN_SECONDS','7776000'))
        self.rotation_grace = int(os.environ.get('TASKLINE_REFRESH_CONCURRENCY_SECONDS','5'))
        if not 1 <= self.access_ttl <= 86400 or not 1 <= self.refresh_ttl <= 31536000 or not 0 <= self.rotation_grace <= 30:
            raise RuntimeError('Invalid OAuth token lifetimes')
        with accounts.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS oauth_clients(id TEXT PRIMARY KEY, metadata TEXT NOT NULL, secret_hash TEXT, fetched_at INTEGER);
                CREATE TABLE IF NOT EXISTS oauth_pending(id TEXT PRIMARY KEY, params TEXT NOT NULL, expires_at INTEGER);
                CREATE TABLE IF NOT EXISTS oauth_grants(id TEXT PRIMARY KEY, user_id INTEGER, client_id TEXT, scopes TEXT,
                    credential_stamp TEXT, created_at INTEGER, expires_at INTEGER, last_used INTEGER, revoked INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS oauth_codes(hash TEXT PRIMARY KEY, grant_id TEXT, redirect_uri TEXT, challenge TEXT,
                    expires_at INTEGER, used INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS oauth_tokens(hash TEXT PRIMARY KEY, kind TEXT, grant_id TEXT, scopes TEXT,
                    resource TEXT, expires_at INTEGER, used_at INTEGER, revoked INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS oauth_rates(key TEXT, created_at INTEGER);
                CREATE INDEX IF NOT EXISTS oauth_rates_time ON oauth_rates(created_at);
                CREATE INDEX IF NOT EXISTS oauth_tokens_grant ON oauth_tokens(grant_id);
            ''')
        # Optional pre-registration for clients without dynamic registration.
        if os.environ.get('TASKLINE_OAUTH_CLIENTS_FILE'):
            with open(os.environ['TASKLINE_OAUTH_CLIENTS_FILE']) as stream:
                for client in json.load(stream):
                    self.register(client, fixed_id=client['client_id'])

    def rate_limit(self, key, limit=120):
        now = int(time.time())
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM oauth_rates WHERE created_at<?',(now-60,))
            if db.execute('SELECT COUNT(*) FROM oauth_rates WHERE key=?',(digest(key),)).fetchone()[0] >= limit:
                raise OAuthError('temporarily_unavailable','Too many requests; retry later',429)
            db.execute('INSERT INTO oauth_rates VALUES(?,?)',(digest(key),now))

    def registration_metadata(self, data, client_id):
        redirects = data.get('redirect_uris')
        app_type = data.get('application_type','web')
        if app_type not in ('web','native') or not isinstance(redirects,list) or not 1 <= len(redirects) <= 10 or not all(valid_redirect(uri,app_type) for uri in redirects):
            raise OAuthError('invalid_redirect_uri','Register exact HTTPS redirects or native loopback redirects')
        method = data.get('token_endpoint_auth_method','none')
        if method not in ('none','client_secret_post','client_secret_basic'):
            raise OAuthError('invalid_client_metadata','Unsupported client authentication method')
        grants = data.get('grant_types', list(SUPPORTED_GRANTS))
        if not isinstance(grants, list) or any(grant not in SUPPORTED_GRANTS for grant in grants):
            raise OAuthError('invalid_client_metadata', 'Unsupported OAuth grant types')
        if 'authorization_code' not in grants:
            raise OAuthError('invalid_client_metadata', 'Authorization code is required')
        if data.get('response_types',['code']) != ['code']:
            raise OAuthError('invalid_client_metadata','Only code responses are supported')
        return {'client_id':client_id, 'client_name':str(data.get('client_name','External application'))[:120],
            'redirect_uris':redirects,'application_type':app_type,'token_endpoint_auth_method':method,
            'grant_types':grants,'response_types':['code'],'scope':check_scopes(data.get('scope',' '.join(SCOPES)))}

    def register(self, data, fixed_id=None):
        metadata = self.registration_metadata(data, fixed_id or secrets.token_urlsafe(24))
        secret = secrets.token_urlsafe(32) if metadata['token_endpoint_auth_method'] != 'none' else None
        with self.accounts.connect() as db:
            if fixed_id and db.execute('SELECT 1 FROM oauth_clients WHERE id=?',(fixed_id,)).fetchone():
                return self.client(fixed_id)
            db.execute('INSERT INTO oauth_clients VALUES(?,?,?,?)',(metadata['client_id'],json.dumps(metadata),digest(secret) if secret else None,int(time.time())))
        return metadata | ({'client_secret':secret,'client_secret_expires_at':0} if secret else {})

    def discovered_metadata(self, document, client_id):
        # A published CIMD document describes the client's capabilities across servers.
        # Use the overlap with what Taskline can process.
        grants = document.get('grant_types', list(SUPPORTED_GRANTS))
        responses = document.get('response_types', ['code'])
        methods = document.get('token_endpoint_auth_methods_supported',
                               [document.get('token_endpoint_auth_method', 'none')])
        for values in (grants, responses, methods):
            if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
                raise OAuthError('invalid_client_metadata', 'Client capabilities must be arrays of strings')
        if 'authorization_code' not in grants or 'code' not in responses:
            raise OAuthError('invalid_client_metadata', 'Client must support the authorization code flow')
        if 'none' not in methods:
            raise OAuthError('invalid_client_metadata', 'CIMD requires public client support with PKCE')
        return self.registration_metadata({
            **document,
            'grant_types': [grant for grant in SUPPORTED_GRANTS if grant in grants],
            'response_types': ['code'],
            'token_endpoint_auth_method': 'none',
        }, client_id)

    def client(self, client_id):
        if not isinstance(client_id,str) or len(client_id)>2048:
            raise OAuthError('invalid_client','Invalid client')
        with self.accounts.connect() as db:
            row = db.execute('SELECT * FROM oauth_clients WHERE id=?',(client_id,)).fetchone()
        if client_id.startswith('https://') and (not row or row['fetched_at'] < time.time()-3600):
            try:
                document = fetch_client_document(client_id)
                metadata = self.discovered_metadata(document, client_id)
                with self.accounts.connect() as db:
                    db.execute('''INSERT INTO oauth_clients(id,metadata,secret_hash,fetched_at) VALUES(?,?,NULL,?)
                        ON CONFLICT(id) DO UPDATE SET metadata=excluded.metadata,fetched_at=excluded.fetched_at
                        WHERE oauth_clients.secret_hash IS NULL''', (client_id, json.dumps(metadata), int(time.time())))
                    row = db.execute('SELECT * FROM oauth_clients WHERE id=?',(client_id,)).fetchone()
            except OAuthError:
                raise
            except Exception:
                raise OAuthError('invalid_client','Could not load client metadata') from None
        if not row:
            raise OAuthError('invalid_client','Unknown client')
        return json.loads(row['metadata'])

    def authenticate_client(self, data, basic=None):
        if 'client_assertion' in data or 'client_assertion_type' in data:
            raise OAuthError('invalid_client', 'Signed client assertions are not supported', 401)
        client_id, supplied = data.get('client_id'), data.get('client_secret','')
        if basic:
            client_id, supplied = basic
        client = self.client(client_id)
        method = client['token_endpoint_auth_method']
        if method != 'none':
            with self.accounts.connect() as db:
                row = db.execute('SELECT secret_hash FROM oauth_clients WHERE id=?',(client_id,)).fetchone()
            if (method == 'client_secret_basic') != bool(basic) or not hmac.compare_digest(row[0] or '',digest(supplied)):
                raise OAuthError('invalid_client','Client authentication failed',401)
        elif basic or supplied:
            raise OAuthError('invalid_client','Public clients use PKCE, not a client secret',401)
        return client

    def begin(self, params):
        client = self.client(params.get('client_id'))
        if params.get('response_type') != 'code' or not redirect_matches(client,params.get('redirect_uri')):
            raise OAuthError('invalid_request','Invalid response type or redirect URI')
        if params.get('resource') != self.resource:
            raise OAuthError('invalid_target','Use the canonical MCP resource URL')
        if params.get('code_challenge_method') != 'S256' or not re.fullmatch(r'[A-Za-z0-9_-]{43}',params.get('code_challenge','')):
            raise OAuthError('invalid_request','S256 PKCE is required')
        scopes = check_scopes(params.get('scope',DEFAULT_SCOPES))
        if set(scopes.split())-set(client['scope'].split()):
            raise OAuthError('invalid_scope','Scope exceeds client registration')
        if len(params.get('state',''))>2048:
            raise OAuthError('invalid_request','State too large')
        params = {key:params.get(key,'') for key in ('client_id','redirect_uri','state','code_challenge','resource')}
        params['scope']=scopes
        pending=secrets.token_urlsafe(24)
        with self.accounts.connect() as db:
            db.execute('DELETE FROM oauth_pending WHERE expires_at<?',(int(time.time()),))
            db.execute('INSERT INTO oauth_pending VALUES(?,?,?)',(pending,json.dumps(params),int(time.time())+600))
        return pending

    def pending(self, identity):
        with self.accounts.connect() as db:
            row=db.execute('SELECT * FROM oauth_pending WHERE id=? AND expires_at>?',(identity,int(time.time()))).fetchone()
        if not row:
            raise OAuthError('invalid_request','Authorization expired. Start again.')
        params=json.loads(row['params'])
        return params

    def consent(self, identity, user, scopes, approved):
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM oauth_pending WHERE id=? AND expires_at>?',(identity,int(time.time()))).fetchone()
            if not row:
                raise OAuthError('invalid_request','Authorization expired or already used')
            params=json.loads(row['params'])
            db.execute('DELETE FROM oauth_pending WHERE id=?',(identity,))
            if not approved:
                return params, {'error':'access_denied'}
            selected=check_scopes(scopes)
            if set(selected.split())-set(params['scope'].split()):
                raise OAuthError('invalid_scope','Cannot add unrequested permissions')
            now=int(time.time()); grant=secrets.token_urlsafe(24); code=secrets.token_urlsafe(32)
            db.execute('INSERT INTO oauth_grants(id,user_id,client_id,scopes,credential_stamp,created_at,expires_at) VALUES(?,?,?,?,?,?,?)',
                (grant,user['id'],params['client_id'],selected,digest(user['password_hash']),now,now+self.refresh_ttl))
            db.execute('INSERT INTO oauth_codes VALUES(?,?,?,?,?,0)',(digest(code),grant,params['redirect_uri'],params['code_challenge'],now+120))
        return params, {'code':code}

    def grant(self, db, grant_id):
        row=db.execute('SELECT g.*,u.password_hash,u.active FROM oauth_grants g JOIN auth_users u ON u.id=g.user_id WHERE g.id=?',(grant_id,)).fetchone()
        if not row or row['revoked'] or not row['active'] or row['expires_at']<=time.time() or row['credential_stamp']!=digest(row['password_hash']):
            raise OAuthError('invalid_grant','Authorization expired or revoked')
        return row

    def issue(self, db, grant, scopes):
        now=int(time.time()); access=secrets.token_urlsafe(32); refresh=secrets.token_urlsafe(48)
        expires=min(now+self.access_ttl,grant['expires_at'])
        for token,kind,expiry in ((access,'access',expires),(refresh,'refresh',grant['expires_at'])):
            db.execute('INSERT INTO oauth_tokens(hash,kind,grant_id,scopes,resource,expires_at) VALUES(?,?,?,?,?,?)',
                (digest(token),kind,grant['id'],scopes,self.resource,expiry))
        return {'access_token':access,'refresh_token':refresh,'token_type':'Bearer','expires_in':expires-now,
                'scope':scopes,'refresh_token_expires_in':grant['expires_at']-now}

    def token(self, data, basic=None):
        client=self.authenticate_client(data,basic)
        if data.get('resource',self.resource)!=self.resource:
            raise OAuthError('invalid_target','Resource mismatch')
        result=None; replay=False
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if data.get('grant_type')=='authorization_code':
                code=db.execute('SELECT * FROM oauth_codes WHERE hash=?',(digest(data.get('code','')),)).fetchone()
                if not code or code['used'] or code['expires_at']<=time.time():
                    raise OAuthError('invalid_grant','Code expired or already used')
                grant=self.grant(db,code['grant_id'])
                verifier=data.get('code_verifier','')
                if grant['client_id']!=client['client_id'] or data.get('redirect_uri')!=code['redirect_uri'] or not re.fullmatch(r'[A-Za-z0-9._~-]{43,128}',verifier) or not hmac.compare_digest(create_s256_code_challenge(verifier),code['challenge']):
                    raise OAuthError('invalid_grant','Code binding or PKCE validation failed')
                db.execute('UPDATE oauth_codes SET used=1 WHERE hash=?',(code['hash'],))
                result=self.issue(db,grant,grant['scopes'])
            elif data.get('grant_type')=='refresh_token' and 'refresh_token' in client['grant_types']:
                old=db.execute("SELECT * FROM oauth_tokens WHERE hash=? AND kind='refresh'",(digest(data.get('refresh_token','')),)).fetchone()
                if not old or old['revoked'] or old['expires_at']<=time.time():
                    raise OAuthError('invalid_grant','Refresh token expired or revoked')
                grant=self.grant(db,old['grant_id'])
                if grant['client_id']!=client['client_id']:
                    raise OAuthError('invalid_grant','Client mismatch')
                if old['used_at'] is not None:
                    # One concurrent caller wins. Never return a second token pair.
                    # A near-simultaneous loser may retry with the winner's stored pair;
                    # later reuse revokes the whole family, including its access tokens.
                    if time.time()-old['used_at']>self.rotation_grace:
                        db.execute('UPDATE oauth_grants SET revoked=1 WHERE id=?',(grant['id'],))
                    replay=True
                else:
                    available=set(old['scopes'].split()) & set(grant['scopes'].split())
                    scopes=check_scopes(data.get('scope',' '.join(sorted(available))))
                    if set(scopes.split())-available:
                        raise OAuthError('invalid_scope','Cannot increase refresh token permissions')
                    db.execute('UPDATE oauth_tokens SET used_at=? WHERE hash=?',(int(time.time()),old['hash']))
                    result=self.issue(db,grant,scopes)
            else:
                raise OAuthError('unsupported_grant_type','Use authorization_code or refresh_token')
        if replay:
            raise OAuthError('invalid_grant','Refresh token already used; use the latest token or authorize again')
        return result

    def verify(self, token):
        if not token or len(token)>256:
            raise OAuthError('invalid_token','Access token required',401)
        with self.accounts.connect() as db:
            row=db.execute("SELECT * FROM oauth_tokens WHERE hash=? AND kind='access'",(digest(token),)).fetchone()
            if not row or row['revoked'] or row['resource']!=self.resource or row['expires_at']<=time.time():
                raise OAuthError('invalid_token','Access token expired or invalid',401)
            try:
                grant=self.grant(db,row['grant_id'])
            except OAuthError:
                raise OAuthError('invalid_token','Authorization revoked or expired',401) from None
            user=dict(db.execute('SELECT * FROM auth_users WHERE id=?',(grant['user_id'],)).fetchone())
            db.execute('UPDATE oauth_grants SET last_used=? WHERE id=?',(int(time.time()),grant['id']))
            client=db.execute('SELECT metadata FROM oauth_clients WHERE id=?',(grant['client_id'],)).fetchone()
            return {'user':user,'grant_id':grant['id'],'client_id':grant['client_id'],'client_name':json.loads(client[0])['client_name'],
                    'scopes':set(row['scopes'].split()) & set(grant['scopes'].split()), 'expires_at':row['expires_at']}

    def revoke(self,data,basic=None):
        client=self.authenticate_client(data,basic)
        with self.accounts.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT g.id,g.client_id FROM oauth_tokens t JOIN oauth_grants g ON g.id=t.grant_id WHERE t.hash=?',(digest(data.get('token','')),)).fetchone()
            if row and row['client_id']==client['client_id']:
                db.execute('UPDATE oauth_grants SET revoked=1 WHERE id=?',(row['id'],))
