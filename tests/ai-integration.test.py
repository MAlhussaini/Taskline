"""Real HTTP/OAuth + official external MCP client; temporary databases only."""
import concurrent.futures
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit, parse_qs
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from accounts import COOKIE,password_hash
from authlib.oauth2.rfc7636 import create_s256_code_challenge


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='taskline-ai-test-')
        cls.root=Path(cls.temp.name)
        spec=importlib.util.spec_from_file_location('ai_test_app',ROOT/'app.py')
        cls.app=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.app)
        cls.app.DB_PATH=cls.root/'tasks.db';cls.app.UPLOAD_DIR=cls.root/'uploads'
        cls.app.initialize_database()
        cls.store=cls.app.initialize_accounts('owner@example.test',cls.root/'state',cls.root/'backups')
        with cls.store.connect() as db:
            db.execute('UPDATE auth_users SET password_hash=? WHERE is_owner=1',(password_hash('test-only-password'),))
        cls.other=cls.store.create_user({'email':'other@example.test','password':'test-only-password'})
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1]
        cls.origin=f'http://127.0.0.1:{cls.port}'
        cls.env={**os.environ,'TASKLINE_DB':str(cls.app.DB_PATH),'TASKLINE_STATE_DIR':str(cls.root/'state'),
            'TASKLINE_BACKUP_DIR':str(cls.root/'backups'),'TASKLINE_DATA_DIR':str(cls.root),'TASKLINE_OWNER_EMAIL':'owner@example.test',
            'TASKLINE_HOST':'127.0.0.1','TASKLINE_PORT':str(cls.port),'TASKLINE_PUBLIC_URL':cls.origin,'TASKLINE_ALLOW_HTTP_LOOPBACK':'1',
            'TASKLINE_REFRESH_CONCURRENCY_SECONDS':'5'}
        cls.start()
        status,headers,_=cls.http('POST','/api/auth/login',{'email':'owner@example.test','password':'test-only-password'})
        assert status==200
        cls.cookie=headers['set-cookie'].split(';')[0]
        status,headers,_=cls.http('POST','/api/auth/login',{'email':'other@example.test','password':'test-only-password'})
        assert status==200
        cls.other_cookie=headers['set-cookie'].split(';')[0]

    @classmethod
    def start(cls):
        cls.log=(cls.root/'server.log').open('ab')
        cls.process=subprocess.Popen([sys.executable,str(ROOT/'app.py')],env=cls.env,cwd=ROOT,stdout=cls.log,stderr=cls.log)
        for _ in range(150):
            if cls.process.poll() is not None:
                raise AssertionError((cls.root/'server.log').read_text())
            try:
                if cls.http('GET','/.well-known/oauth-authorization-server')[0]==200:return
            except OSError:pass
            time.sleep(.1)
        raise AssertionError('Server failed to start')

    @classmethod
    def stop(cls):
        cls.process.terminate();cls.process.wait(timeout=15);cls.log.close()

    @classmethod
    def tearDownClass(cls):
        cls.stop();cls.temp.cleanup()

    @classmethod
    def http(cls,method,path,data=None,token=None,cookie=None,form=False,extra=None):
        headers={'Origin':cls.origin,**(extra or {})}
        if token:headers['Authorization']='Bearer '+token
        if cookie:headers['Cookie']=cookie
        raw=None
        if data is not None:
            headers['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
            raw=urlencode(data) if form else json.dumps(data)
        conn=http.client.HTTPConnection('127.0.0.1',cls.port,timeout=20)
        conn.request(method,path,body=raw,headers=headers)
        response=conn.getresponse();body=response.read();status=response.status;head=dict(response.getheaders());head={k.lower():v for k,v in head.items()};conn.close()
        try:body=json.loads(body)
        except ValueError:body=body.decode()
        return status,head,body

    def authorize(self,scope='tasks:read tasks:write tasks:delete projects:read projects:write reports:read',cookie=None,client=None):
        redirect='http://127.0.0.1:49876/callback'
        if client is None:
            status,_,client=self.http('POST','/oauth/register',{'client_name':'External regression client','application_type':'native','redirect_uris':[redirect],
                'token_endpoint_auth_method':'none','scope':scope})
            self.assertEqual(status,201,client)
        verifier=secrets.token_urlsafe(48)
        params={'client_id':client['client_id'],'redirect_uri':redirect,'scope':scope,'response_type':'code',
            'resource':self.origin+'/mcp','state':'test-state','code_challenge_method':'S256','code_challenge':create_s256_code_challenge(verifier)}
        status,headers,_=self.http('GET','/oauth/authorize?'+urlencode(params));self.assertEqual(status,302)
        pending=parse_qs(urlsplit(headers['location']).query)['request'][0]
        status,_,consent=self.http('GET','/api/ai/authorize?request='+pending,cookie=cookie or self.cookie);self.assertEqual(status,200,consent)
        status,_,approved=self.http('POST','/api/ai/authorize',{'request':pending,'scope':scope,'approve':True},cookie=cookie or self.cookie);self.assertEqual(status,200,approved)
        response=parse_qs(urlsplit(approved['redirect_uri']).query)
        self.assertEqual(response['iss'],[self.origin]);self.assertEqual(response['state'],['test-state'])
        data={'grant_type':'authorization_code','code':response['code'][0],'client_id':client['client_id'],'redirect_uri':redirect,'code_verifier':verifier,'resource':self.origin+'/mcp'}
        status,_,pair=self.http('POST','/oauth/token',data,form=True);self.assertEqual(status,200,pair)
        self.assertEqual(self.http('POST','/oauth/token',data,form=True)[0],400)
        return client,pair

    def tool(self,name,args,token,expected=200):
        status,headers,data=self.http('POST','/api/v1/tools/'+name,args,token=token)
        self.assertEqual(status,expected,data)
        self.assertIn('x-request-id',headers)
        if 'request_id' in data:self.assertEqual(data['request_id'],headers['x-request-id'])
        return data

    def test_end_to_end_and_restart(self):
        client,pair=self.authorize();token=pair['access_token']
        baseline=self.tool('get_today_tasks',{},token)
        result=self.tool('create_task',{'title':'External integration fixture','task_date':'2026-12-24','base_revision':baseline['revision'],'request_id':'create-fixture-1'},token)
        self.assertTrue(result['ok']);task=result['data']
        replay=self.tool('create_task',{'title':'External integration fixture','task_date':'2026-12-24','base_revision':baseline['revision'],'request_id':'create-fixture-1'},token)
        self.assertTrue(replay['replayed']);self.assertEqual(replay['data']['id'],task['id'])
        self.tool('create_task',{'title':'Different','base_revision':result['revision'],'request_id':'create-fixture-1'},token,409)
        status,_,rows=self.http('GET','/api/tasks?date=2026-12-24',cookie=self.cookie)
        self.assertEqual(status,200);self.assertIn(task['id'],[row['id'] for row in rows])
        current=self.tool('get_task',{'id':task['id']},token)
        changed=self.tool('update_task',{'id':task['id'],'title':'Edited by external client','expected_version':current['data']['record_version'],
            'base_revision':current['revision'],'request_id':'update-fixture-1'},token)
        # A stale browser edit cannot overwrite the AI edit.
        status,_,error=self.http('PUT',f"/api/tasks/{task['id']}",{'title':'stale browser'},cookie=self.cookie,extra={'If-Match':f'"{current["revision"]}"'})
        self.assertEqual(status,409,error)
        current=self.tool('get_task',{'id':task['id']},token)
        done=self.tool('complete_task',{'id':task['id'],'base_revision':current['revision'],'expected_version':current['data']['record_version'],'request_id':'complete-fixture-1'},token)
        self.assertEqual(done['data']['completed'],1)
        self.tool('reopen_task',{'id':task['id'],'base_revision':current['revision'],'expected_version':current['data']['record_version'],'request_id':'stale-fixture-1'},token,409)
        # A different account with its own OAuth grant cannot read the task.
        _,other=self.authorize(cookie=self.other_cookie)
        self.tool('get_task',{'id':task['id']},other['access_token'],404)
        _,readonly=self.authorize('tasks:read')
        self.tool('delete_task',{'id':task['id'],'base_revision':done['revision'],'expected_version':done['data']['record_version'],'request_id':'forbidden-delete'},readonly['access_token'],403)
        # Sensitive operation cannot be approved using a bearer token.
        current=self.tool('get_task',{'id':task['id']},token)
        deletion={'id':task['id'],'base_revision':current['revision'],'expected_version':current['data']['record_version'],'request_id':'delete-fixture-1'}
        pending=self.tool('delete_task',deletion,token,409)['error']
        self.assertEqual(pending['code'],'confirmation_required')
        self.assertEqual(self.http('POST','/api/ai/approvals',{'id':pending['confirmation_id'],'approve':True},token=token)[0],401)
        self.assertEqual(self.http('POST','/api/ai/approvals',{'id':pending['confirmation_id'],'approve':True},cookie=self.other_cookie)[0],404)
        self.assertEqual(self.http('POST','/api/ai/approvals',{'id':pending['confirmation_id'],'approve':True},cookie=self.cookie)[0],200)
        deleted=self.tool('delete_task',deletion|{'confirmation_id':pending['confirmation_id']},token)
        self.assertTrue(deleted['ok']);self.tool('get_task',{'id':task['id']},token,404)
        self.stop();self.start()
        self.tool('list_projects',{},token)
        # Simulate access expiry in the isolated store, then rotate and continue.
        with self.store.connect() as db:db.execute("UPDATE oauth_tokens SET expires_at=0 WHERE hash=?",(hashlib.sha256(token.encode()).hexdigest(),))
        self.tool('list_tasks',{},token,401)
        data={'grant_type':'refresh_token','refresh_token':pair['refresh_token'],'client_id':client['client_id'],'resource':self.origin+'/mcp'}
        status,_,rotated=self.http('POST','/oauth/token',data,form=True);self.assertEqual(status,200,rotated)
        self.assertNotEqual(rotated['refresh_token'],pair['refresh_token']);self.tool('list_tasks',{},rotated['access_token'])
        with self.store.connect() as db:db.execute('UPDATE oauth_tokens SET used_at=? WHERE hash=?',(int(time.time())-10,hashlib.sha256(pair['refresh_token'].encode()).hexdigest()))
        self.assertEqual(self.http('POST','/oauth/token',data,form=True)[0],400)
        self.tool('list_tasks',{},rotated['access_token'],401)
        print('PASS HTTP OAuth flow, scopes, isolation, idempotency, versions, approval, restart, expiry, rotation and replay revocation',flush=True)

    def test_external_official_mcp_client(self):
        # This client runs in a separate process and discovers OAuth and tools over HTTP.
        result=subprocess.run([sys.executable,str(ROOT/'tests/ai-external-client.py')],input=json.dumps({'origin':self.origin,'cookie':self.cookie,'database':str(self.app.DB_PATH)}),
            text=True,capture_output=True,timeout=90)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr+'\n'+(self.root/'server.log').read_text()[-5000:])
        print(result.stdout,flush=True)

    def test_concurrent_refresh_and_scope_changes(self):
        client,pair=self.authorize('tasks:read tasks:write')
        data={'grant_type':'refresh_token','refresh_token':pair['refresh_token'],'client_id':client['client_id'],'resource':self.origin+'/mcp'}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.http('POST','/oauth/token',data,form=True),range(2)))
        self.assertEqual(sorted(r[0] for r in results),[200,400])
        winner=next(r[2] for r in results if r[0]==200)
        self.tool('list_tasks',{},winner['access_token'])
        status,_,connections=self.http('GET','/api/ai/connections',cookie=self.cookie)
        grant=next(c for c in connections['connections'] if c['client_id']==client['client_id'])
        self.assertEqual(self.http('PUT','/api/ai/connections/'+grant['id'],{'scope':'tasks:read'},cookie=self.cookie)[0],200)
        current=self.tool('list_tasks',{},winner['access_token'])
        self.tool('create_task',{'title':'Forbidden now','request_id':'removed-permission','base_revision':current['revision']},winner['access_token'],403)
        self.assertEqual(self.http('PUT','/api/ai/connections/'+grant['id'],{'scope':'tasks:read tasks:delete'},cookie=self.cookie)[0],400)
        self.assertEqual(self.http('DELETE','/api/ai/connections/'+grant['id'],{},cookie=self.other_cookie)[0],404)
        self.assertEqual(self.http('DELETE','/api/ai/connections/'+grant['id'],{},cookie=self.cookie)[0],200)
        self.tool('list_tasks',{},winner['access_token'],401)
        print('PASS concurrent refresh has one winner; reduced permissions and revocation take immediate effect',flush=True)

    def test_redirect_pkce_and_revocation(self):
        self.assertEqual(self.http('POST','/oauth/register',{'redirect_uris':['http://evil.test/callback']})[0],400)
        client,pair=self.authorize('tasks:read')
        self.assertEqual(self.http('GET','/mcp?access_token='+pair['access_token'])[0],400)
        self.assertEqual(self.http('POST','/oauth/revoke',{'client_id':client['client_id'],'token':pair['refresh_token']},form=True)[0],200)
        self.tool('list_tasks',{},pair['access_token'],401)

    def test_cimd_uses_shared_capabilities(self):
        from ai_oauth import OAuthError, OAuthStore

        oauth = OAuthStore(self.store, self.origin)
        client_id = 'https://chatgpt.com/oauth/public-client.json'
        redirect = 'https://chatgpt.com/connector_platform_oauth_redirect'
        additional_grant = 'urn:ietf:params:oauth:grant-type:jwt-bearer'
        document = {
            'client_id': client_id,
            'client_name': 'ChatGPT',
            'redirect_uris': [redirect],
            'grant_types': ['authorization_code', 'refresh_token', additional_grant],
            'response_types': ['code'],
            'token_endpoint_auth_method': 'none',
            'token_endpoint_auth_methods_supported': ['none'],
        }
        verifier = secrets.token_urlsafe(48)
        params = {
            'client_id': client_id, 'redirect_uri': redirect, 'response_type': 'code',
            'scope': 'tasks:read offline_access', 'resource': oauth.resource,
            'code_challenge_method': 'S256', 'code_challenge': create_s256_code_challenge(verifier),
        }
        with patch('ai_oauth.fetch_client_document', return_value=document):
            pending = oauth.begin(params)
        self.assertEqual(oauth.client(client_id)['grant_types'], ['authorization_code', 'refresh_token'])

        with self.assertRaisesRegex(OAuthError, 'redirect URI'):
            oauth.begin(params | {'redirect_uri': redirect + '/other'})
        with self.assertRaisesRegex(OAuthError, 'PKCE'):
            oauth.begin(params | {'code_challenge_method': 'plain'})
        user = self.store.resolve(self.cookie.partition('=')[2])
        _, consent = oauth.consent(pending, user, params['scope'], True)
        exchange = {
            'client_id': client_id, 'redirect_uri': redirect, 'grant_type': 'authorization_code',
            'code': consent['code'], 'code_verifier': verifier, 'resource': oauth.resource,
        }
        self.assertEqual(self.http('POST', '/oauth/token', exchange | {'code_verifier': 'x'*43}, form=True)[0], 400)
        status, _, pair = self.http('POST', '/oauth/token', exchange, form=True)
        self.assertEqual(status, 200)
        self.tool('list_tasks', {}, pair['access_token'])
        status, _, renewed = self.http('POST', '/oauth/token', {
            'client_id': client_id, 'grant_type': 'refresh_token', 'refresh_token': pair['refresh_token'],
        }, form=True)
        self.assertEqual(status, 200)
        self.assertNotEqual(renewed['refresh_token'], pair['refresh_token'])
        self.tool('list_tasks', {}, renewed['access_token'])
        status, _, error = self.http('POST', '/oauth/token', {
            'client_id': client_id, 'grant_type': additional_grant,
        }, form=True)
        self.assertEqual((status, error['error']), (400, 'unsupported_grant_type'))

        # Updated CIMD documents use the same capability and redirect validation as new ones.
        with self.store.connect() as db:
            db.execute('UPDATE oauth_clients SET fetched_at=0 WHERE id=?', (client_id,))
        updated = document | {
            'redirect_uris': [redirect + '/new'],
            'token_endpoint_auth_method': 'private_key_jwt',
            'token_endpoint_auth_methods_supported': ['none', 'private_key_jwt'],
        }
        with patch('ai_oauth.fetch_client_document', return_value=updated):
            with self.assertRaisesRegex(OAuthError, 'redirect URI'):
                oauth.begin(params)
            oauth.begin(params | {'redirect_uri': updated['redirect_uris'][0]})
        with self.assertRaisesRegex(OAuthError, 'Signed client assertions'):
            oauth.authenticate_client({'client_id': client_id, 'client_assertion': 'example'})
        for unsupported in (
            {'grant_types': [additional_grant]},
            {'response_types': ['token']},
            {'token_endpoint_auth_methods_supported': ['private_key_jwt']},
        ):
            with self.subTest(unsupported=unsupported), self.assertRaises(OAuthError):
                oauth.discovered_metadata(document | unsupported, client_id)


    def test_reorder_tasks_preserves_families_and_list_boundaries(self):
        client, pair = self.authorize('tasks:read tasks:write')
        token = pair['access_token']
        date = '2001-01-01'

        def create(title, workspace='personal', **fields):
            status, _, task = self.http('POST', '/api/tasks?workspace='+workspace, {
                'title': title, 'task_date': date, **fields,
            }, cookie=self.cookie)
            self.assertEqual(status, 201, task)
            return task['id']

        parent = create('Parent')
        first = create('First step', parent_id=parent)
        second = create('Second step', parent_id=parent)
        untouched = create('Keep this task')
        task = create('Move this task')
        starred = create('Priority task')
        completed = create('Completed task')
        other_date = create('Another day', task_date='2001-01-02')
        work_a = create('Original first', 'work', location='inbox', task_date='2001-01-03')
        work_b = create('Original second', 'work', location='inbox', task_date='2001-01-02')
        for identity, fields in (
            (untouched, {'label':'Keep', 'label_color':'green'}),
            (starred, {'starred':2}), (completed, {'completed':True}),
        ):
            self.assertEqual(self.http('PUT', f'/api/tasks/{identity}', fields, cookie=self.cookie)[0], 200)

        filters = {'location':'day', 'date':date}
        baseline = self.tool('list_tasks', filters, token)
        base_args = {'location':'day', 'task_date':date, 'base_revision':baseline['revision']}
        visible = [starred, task, untouched, parent, second, first, completed]
        args = base_args | {'ids':[starred, task, parent, second, first, completed], 'request_id':'order-day-roots'}
        reordered = self.tool('reorder_tasks', args, token)
        self.assertEqual(reordered['data']['ids'], visible)
        after = self.tool('list_tasks', filters, token)
        self.assertEqual([row['id'] for row in after['data']['items']], reordered['data']['saved_ids'])
        before_by_id = {row['id']:row for row in baseline['data']['items']}
        for row in after['data']['items']:
            unchanged = before_by_id[row['id']]
            self.assertEqual({k:v for k,v in row.items() if k not in ('position','record_version')},
                             {k:v for k,v in unchanged.items() if k not in ('position','record_version')})
        self.assertEqual(self.tool('reorder_tasks', args, token)['revision'], reordered['revision'])
        self.assertTrue(self.tool('reorder_tasks', args, token)['replayed'])
        self.assertEqual(self.tool('reorder_tasks', args | {'ids':[task,parent]}, token, 409)['error']['code'],
                         'idempotency_conflict')
        self.assertEqual(self.tool('reorder_tasks', args | {'request_id':'order-stale'}, token, 409)['error']['code'],
                         'version_conflict')

        fresh = base_args | {'base_revision':after['revision'], 'request_id':'order-day-check'}
        invalid_orders = (
            {'ids':[task, other_date]}, {'ids':[task, work_a]}, {'ids':[task, task]},
            {'ids':[task, starred]}, {'ids':[parent], 'target_index':0},
            {'ids':[task, parent], 'target_index':1}, {'ids':[task], 'target_index':99},
            {'ids':[first,parent]}, {'ids':[task, 1 << 70]},
        )
        for bad in invalid_orders:
            with self.subTest(bad=bad):
                self.tool('reorder_tasks', fresh | bad, token, 400)
        self.tool('reorder_tasks', {'ids':[task], 'location':'day',
                                   'base_revision':after['revision'], 'request_id':'order-no-date'}, token, 400)
        unchanged = self.tool('list_tasks', filters, token)
        self.assertEqual((unchanged['data'], unchanged['revision']), (after['data'], after['revision']))

        inserted = self.tool('reorder_tasks', fresh | {'ids':[parent], 'target_index':1}, token)
        self.assertEqual(inserted['data']['ids'], [starred,parent,second,first,task,untouched,completed])
        siblings = self.tool('reorder_tasks', fresh | {
            'ids':[first], 'target_index':0, 'base_revision':inserted['revision'], 'request_id':'order-siblings',
        }, token)
        self.assertEqual(siblings['data']['ids'], [starred,parent,first,second,task,untouched,completed])

        day_before_inbox = self.tool('list_tasks', filters, token)['data']['items']
        inbox = {'workspace':'work', 'location':'inbox'}
        before_inbox = self.tool('list_tasks', inbox, token)
        self.assertEqual([row['id'] for row in before_inbox['data']['items']], [work_a,work_b])
        reordered = self.tool('reorder_tasks', inbox | {
            'ids':[work_b,work_a], 'base_revision':before_inbox['revision'], 'request_id':'order-work-inbox',
        }, token)
        self.assertEqual(reordered['data']['ids'], [work_b,work_a])
        self.assertEqual([row['id'] for row in self.tool('list_tasks', inbox, token)['data']['items']], [work_b,work_a])
        self.assertEqual(self.tool('list_tasks', filters, token)['data']['items'], day_before_inbox)
        concurrent_base = fresh | {'base_revision':reordered['revision']}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            requests = [
                concurrent_base | {'ids':[task,parent], 'request_id':'order-concurrent-a'},
                concurrent_base | {'ids':[untouched,parent], 'request_id':'order-concurrent-b'},
            ]
            outcomes = list(pool.map(lambda data: self.http('POST','/api/v1/tools/reorder_tasks',data,token=token), requests))
        self.assertEqual(sorted(status for status, _, _ in outcomes), [200,409])
        winner = next(result for status, _, result in outcomes if status == 200)
        self.assertEqual([row['id'] for row in self.tool('list_tasks', filters, token)['data']['items']],
                         winner['data']['saved_ids'])

        _, read_only = self.authorize('tasks:read', client=client)
        self.tool('reorder_tasks', fresh | {'ids':[task]}, read_only['access_token'], 403)
        _, other = self.authorize('tasks:read tasks:write', cookie=self.other_cookie, client=client)
        other_revision = self.tool('list_tasks', filters, other['access_token'])['revision']
        self.tool('reorder_tasks', fresh | {'ids':[task], 'base_revision':other_revision}, other['access_token'], 400)

    def test_real_entity_tools(self):
        status,_,schema=self.http('GET','/api/v1/openapi.json')
        self.assertEqual(status,200,schema)
        self.assertEqual(schema['openapi'],'3.1.0')
        self.assertIn('/api/v1/tools/create_task',schema['paths'])
        from ai_oauth import SCOPES
        _,pair=self.authorize(' '.join(SCOPES));token=pair['access_token']
        def read(name,args=None):return self.tool(name,args or {},token)
        def write(name,args,record=None):
            revision=read('get_capabilities')['revision']
            return self.tool(name,args|{'base_revision':revision,'request_id':secrets.token_hex(12)}|({'expected_version':record['record_version']} if record else {}),token)
        invalid=self.tool('get_today_tasks',{'timezone':'Not/A_Timezone','request_id':'bad-timezone-case'},token,400)
        self.assertEqual(invalid['request_id'],'bad-timezone-case')
        malformed=self.tool('list_tasks',{'request_id':{'invalid':'type'}},token,400)
        self.assertIsInstance(malformed['request_id'],str)
        before=read('get_capabilities')['revision']
        invalid=self.tool('create_task',{'title':'   ','base_revision':before,'request_id':'bad-title-rollback'},token,400)
        self.assertIn(invalid['error']['code'],('invalid_arguments','business_error'))
        self.assertEqual(read('get_capabilities')['revision'],before)
        project=write('create_project',{'title':'Real checklist'})['data']
        item=write('create_list_item',{'list_id':project['id'],'title':'Item'})['data']
        item=write('update_list_item',{'id':item['id'],'completed':True},item)['data']
        self.assertEqual(read('get_project',{'id':project['id']})['data']['items'][0]['completed'],1)
        routine=write('create_routine',{'title':'Real recurrence','start_date':'2026-12-24','frequency':'daily','steps':['First step']})['data']
        routine=write('update_routine',{'id':routine['id'],'title':'Updated recurrence'},routine)['data']
        self.assertEqual(read('get_routine',{'id':routine['id']})['data']['title'],'Updated recurrence')
        dream=write('create_dream',{'title':'Real dream'})['data']
        dream=write('update_dream',{'id':dream['id'],'description':'Real notes'},dream)['data']
        item=write('create_dream_item',{'dream_id':dream['id'],'title':'Dream step'})['data']
        write('update_dream_item',{'id':item['id'],'completed':True},item)
        self.assertEqual(read('get_dream',{'id':dream['id']})['data']['description'],'Real notes')
        status,_,_=self.http('PUT','/api/settings',{'features':{'debts':True}},cookie=self.cookie);self.assertEqual(status,200)
        contact=write('create_financial_contact',{'title':'Test contact'})['data']
        ledger=write('create_financial_entry',{'list_id':contact['id'],'title':'Signed amount','amount':'7.00','entry_date':'2026-12-24'})['data']
        contact=read('get_financial_contact',{'id':contact['id']})
        args={'id':contact['data']['id'],'balance_cents':700,'entry_date':'2026-12-24','expected_version':contact['data']['record_version'],'base_revision':contact['revision'],'request_id':'entity-settlement-test'}
        pending=self.tool('settle_financial_contact',args,token,409)['error']
        status,_,_=self.http('POST','/api/ai/approvals',{'id':pending['confirmation_id'],'approve':True},cookie=self.cookie);self.assertEqual(status,200)
        settled=self.tool('settle_financial_contact',args|{'confirmation_id':pending['confirmation_id']},token)['data']
        self.assertEqual(settled['balance_cents'],0)
        self.assertTrue(any(e['kind']=='settlement' for e in settled['entries']))
        read('get_productivity_summary');read('get_settings')
        print('PASS real checklist items, recurring definitions, dream notes/items and approved financial settlement through shared business handlers')

if __name__=='__main__':unittest.main()
