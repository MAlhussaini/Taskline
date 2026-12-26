"""Real browser login, consent, connection management and live Taskline updates."""
import base64
import asyncio
import json
from pathlib import Path
import runpy
import secrets
import subprocess
import tempfile
import time
import urllib.request
from urllib.parse import urlencode,parse_qs,urlsplit
import websocket
import httpx2
from mcp import Client
from authlib.oauth2.rfc7636 import create_s256_code_challenge
ROOT=Path(__file__).resolve().parents[1]
Integration=runpy.run_path(str(ROOT/'tests/ai-integration.test.py'))['Integration']
helpers=runpy.run_path(str(ROOT/'tests/calendar-browser-smoke.py'))
DevTools,wait_for=helpers['DevTools'],helpers['wait_for']


async def reorder_via_mcp(origin, token, selector, ids, request_id):
    class AccessToken(httpx2.Auth):
        def auth_flow(self, request):
            request.headers['Authorization'] = 'Bearer '+token
            yield request
    async with Client(origin+'/mcp', auth=AccessToken()) as mcp:
        tools = await mcp.list_tools()
        assert 'reorder_tasks' in {tool.name for tool in getattr(tools, 'tools', tools)}
        filters = {key:value for key,value in selector.items() if key != 'task_date'}
        if 'task_date' in selector:
            filters['date'] = selector['task_date']
        baseline = (await mcp.call_tool('list_tasks', filters)).structured_content
        result = (await mcp.call_tool('reorder_tasks', selector | {
            'ids':ids, 'request_id':request_id, 'base_revision':baseline['revision'],
        })).structured_content
        assert result['ok'], result
        return result['data']['ids']


Integration.setUpClass()
try:
    fixture=Integration()
    status,_,client=fixture.http('POST','/oauth/register',{'client_name':'Browser approval test','application_type':'native','redirect_uris':[fixture.origin+'/ai-connections.html'],'scope':'tasks:read tasks:write projects:read'})
    assert status==201
    verifier=secrets.token_urlsafe(48)
    params={'client_id':client['client_id'],'redirect_uri':fixture.origin+'/ai-connections.html','response_type':'code','scope':client['scope'],
        'resource':fixture.origin+'/mcp','state':'browser-test-state','code_challenge_method':'S256','code_challenge':create_s256_code_challenge(verifier)}
    with tempfile.TemporaryDirectory(prefix='taskline-ai-browser-',ignore_cleanup_errors=True) as profile:
        process=subprocess.Popen(['/usr/bin/google-chrome','--headless=new','--no-sandbox','--disable-gpu','--remote-allow-origins=*','--remote-debugging-port=0',f'--user-data-dir={profile}','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            port_file=Path(profile)/'DevToolsActivePort';wait_for(port_file.exists)
            port=port_file.read_text().splitlines()[0]
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list') as response:target=next(t for t in json.load(response) if t['type']=='page')
            dev=DevTools(websocket.create_connection(target['webSocketDebuggerUrl'],timeout=15))
            dev.call('Runtime.enable');dev.call('Page.enable')
            dev.call('Emulation.setDeviceMetricsOverride',{'width':390,'height':844,'deviceScaleFactor':1,'mobile':True})
            dev.call('Page.navigate',{'url':fixture.origin+'/oauth/authorize?'+urlencode(params)})
            try:
                wait_for(lambda:dev.evaluate("location.pathname === '/account.html' && !!document.querySelector('#auth-form')"))
            except TimeoutError:
                print(dev.evaluate("({path:location.pathname,text:document.body.textContent.slice(0,1200)})"))
                print((fixture.root/'server.log').read_text()[-3000:])
                raise
            dev.evaluate("document.querySelector('#auth-form [name=email]').value='owner@example.test';document.querySelector('#auth-form [name=password]').value='test-only-password';document.querySelector('#auth-form').requestSubmit()")
            wait_for(lambda:dev.evaluate("location.pathname === '/ai-authorize.html' && !!document.querySelector('button.primary')"))
            assert dev.evaluate("document.querySelector('#ai-content').textContent.includes('Browser approval test')")
            for width in (320,390,768):
                dev.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':844,'deviceScaleFactor':1,'mobile':width<600})
                assert dev.evaluate('document.documentElement.scrollWidth <= innerWidth')
            dev.call('Emulation.setDeviceMetricsOverride',{'width':390,'height':844,'deviceScaleFactor':1,'mobile':True})
            shot=dev.call('Page.captureScreenshot',{'format':'png'})
            Path('/tmp/taskline-ai-consent.png').write_bytes(base64.b64decode(shot['data']))
            dev.evaluate("document.querySelector('button.primary').click()")
            wait_for(lambda:dev.evaluate("location.pathname === '/ai-connections.html' && !!document.querySelector('input.url')"))
            callback=parse_qs(dev.evaluate('location.search').lstrip('?'))
            assert callback['state']==['browser-test-state']
            status,_,pair=fixture.http('POST','/oauth/token',{'grant_type':'authorization_code','client_id':client['client_id'],'code':callback['code'][0],
                'redirect_uri':params['redirect_uri'],'code_verifier':verifier,'resource':fixture.origin+'/mcp'},form=True)
            assert status==200,pair
            assert dev.evaluate("document.querySelector('#ai-content').textContent.includes('Browser approval test')")
            shot=dev.call('Page.captureScreenshot',{'format':'png'})
            Path('/tmp/taskline-ai-connections.png').write_bytes(base64.b64decode(shot['data']))
            dev.call('Page.navigate',{'url':fixture.origin+'/'})
            wait_for(lambda:dev.evaluate('window.tasklineReady === true'))
            today=dev.evaluate('today')
            baseline=fixture.tool('list_tasks',{'date':today},pair['access_token'])
            created=fixture.tool('create_task',{'title':'Visible automatically from external client','task_date':today,'base_revision':baseline['revision'],'request_id':'browser-live-create'},pair['access_token'])
            identity=created['data']['id']
            wait_for(lambda:dev.evaluate(f'tasks.some(t=>t.id==={identity})'),timeout=15)

            def create(title, **fields):
                revision = fixture.tool('get_capabilities', {}, pair['access_token'])['revision']
                return fixture.tool('create_task', {
                    'title':title, 'base_revision':revision, 'request_id':secrets.token_hex(12), **fields,
                }, pair['access_token'])['data']['id']

            def wait_for_order(expected):
                wait_for(lambda: dev.evaluate(
                    'JSON.stringify([...document.querySelectorAll("#task-list > li[data-id]")].map(row => Number(row.dataset.id)))'
                ) == json.dumps(expected, separators=(',', ':')), timeout=15)

            parent = create('Daily parent', task_date=today)
            child = create('Daily child', parent_id=parent)
            wait_for_order([identity,parent,child])
            displayed = asyncio.run(reorder_via_mcp(fixture.origin, pair['access_token'],
                {'location':'day','task_date':today}, [parent,identity], 'browser-day-order'))
            assert displayed == [parent,child,identity]
            wait_for_order(displayed)

            inbox_a = create('Work inbox first', workspace='work', location='inbox', task_date='2001-01-02')
            inbox_b = create('Work inbox second', workspace='work', location='inbox', task_date='2001-01-01')
            dev.evaluate("document.querySelector('#workspace-toggle').click()")
            wait_for(lambda:dev.evaluate("workspace === 'work'"),timeout=15)
            dev.evaluate("document.querySelector('#nav-inbox').click()")
            wait_for_order([inbox_a,inbox_b])
            displayed = asyncio.run(reorder_via_mcp(fixture.origin, pair['access_token'],
                {'workspace':'work','location':'inbox'}, [inbox_b,inbox_a], 'browser-inbox-order'))
            assert displayed == [inbox_b,inbox_a]
            wait_for_order(displayed)
            print('PASS MCP task reorder updates the opened day and work inbox, keeping subtasks attached')

            dev.call('Page.navigate',{'url':fixture.origin+'/ai-connections.html'})
            wait_for(lambda:dev.evaluate("!!document.querySelector('input.url')"))
            assert dev.evaluate('document.documentElement.scrollWidth <= innerWidth')
            dev.evaluate("window.confirm=()=>true;[...document.querySelectorAll('button')].find(b=>b.textContent==='إلغاء هذا الاتصال').click()")
            wait_for(lambda:dev.evaluate("!document.querySelector('button.danger')"))
            fixture.tool('list_tasks',{},pair['access_token'],401)
            print('PASS real browser: login → consent → connection management; external task appears automatically; revocation and mobile layout')
        finally:
            process.terminate();process.wait(timeout=10)
finally:
    Integration.tearDownClass()
