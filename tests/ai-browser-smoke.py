"""Real browser login, consent, connection management and live Taskline updates."""
import base64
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
from authlib.oauth2.rfc7636 import create_s256_code_challenge
ROOT=Path(__file__).resolve().parents[1]
Integration=runpy.run_path(str(ROOT/'tests/ai-integration.test.py'))['Integration']
helpers=runpy.run_path(str(ROOT/'tests/calendar-browser-smoke.py'))
DevTools,wait_for=helpers['DevTools'],helpers['wait_for']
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
