"""Official MCP SDK client in an independent process, against a real HTTP server.
Only run with an isolated test account/database. Secrets enter through stdin.
"""
import asyncio
import hashlib
import json
import sqlite3
import sys
import tempfile
from urllib.parse import urlsplit,parse_qs
import httpx2
from mcp import Client
from mcp.client.oauth import OAuthApp,FileOAuthStore,ServerSettings

async def main(config):
    origin=config['origin'];url=origin+'/mcp';consents=0
    with tempfile.TemporaryDirectory(prefix='taskline-external-client-') as directory:
        store=FileOAuthStore(directory,encryption_key=None)
        async def consent(auth,challenge):
            nonlocal consents
            consents+=1
            request=await auth.start_authorization(challenge,session_id='isolated-test-session')
            async with httpx2.AsyncClient(follow_redirects=False) as browser:
                page=await browser.get(request.url)
                assert page.status_code==302,page.text
                pending=parse_qs(urlsplit(page.headers['location']).query)['request'][0]
                headers={'Cookie':config['cookie'],'Origin':origin}
                detail=await browser.get(origin+'/api/ai/authorize',params={'request':pending},headers=headers)
                detail.raise_for_status()
                approval=await browser.post(origin+'/api/ai/authorize',headers=headers,json={'request':pending,'scope':' '.join(detail.json()['scopes']),'approve':True})
                approval.raise_for_status()
            await auth.finish_authorization(approval.json()['redirect_uri'],session_id='isolated-test-session')
        def oauth_app():
            return OAuthApp('Official SDK external Taskline test',store=store,
                redirect_uri='http://127.0.0.1:49876/oauth/{issuer_hash}/callback',authorization_handler=consent,
                server_settings={url:ServerSettings(scopes=['tasks:read','tasks:write','projects:read','reports:read'])})
        oauth=oauth_app();auth=oauth.auth(url,user_id='isolated-test-user')
        async with Client(url,auth=auth) as client:
            listed=await client.list_tools()
            tools=listed.tools if hasattr(listed,'tools') else listed
            names=[tool.name for tool in tools]
            assert 'list_tasks' in names and 'create_task' in names and 'delete_task' not in names,names
            result=await client.call_tool('get_today_tasks',{})
            data=result.structured_content
            assert data['ok'],data
            created=await client.call_tool('create_task',{'title':'SDK external client task','base_revision':data['revision'],'request_id':'official-sdk-create'})
            data=created.structured_content;assert data['ok'],data
            identity=data['data']['id']
            edited=await client.call_tool('update_task',{'id':identity,'title':'SDK external edit','expected_version':data['data']['record_version'],'base_revision':data['revision'],'request_id':'official-sdk-edit'})
            data=edited.structured_content;assert data['ok'],data
            completed=await client.call_tool('complete_task',{'id':identity,'expected_version':data['data']['record_version'],'base_revision':data['revision'],'request_id':'official-sdk-complete'})
            assert completed.structured_content['data']['completed']==1
            await client.call_tool('list_projects',{})
            old=await auth.get_access_token()
            if config.get('database'):
                with sqlite3.connect(config['database']) as db:
                    db.execute('UPDATE oauth_tokens SET expires_at=0 WHERE hash=?',(hashlib.sha256(old.encode()).hexdigest(),))
                refreshed=await client.call_tool('get_task',{'id':identity})
                assert refreshed.structured_content['ok']
                assert old!=await auth.get_access_token()
            renewal=' and automatic refresh' if config.get('database') else ''
            print('PASS external official MCP SDK: OAuth discovery, PKCE, consent, tools, create/edit/complete'+renewal+'; protocol '+client.protocol_version,flush=True)
        # A new client instance uses the persisted grant without a new consent.
        auth=oauth_app().auth(url,user_id='isolated-test-user')
        async with Client(url,auth=auth) as client:
            result=await client.call_tool('get_task',{'id':identity})
            assert result.structured_content['data']['completed']==1
        assert consents==1,consents
        print('PASS persistent OAuth storage across new MCP client sessions, with only one consent',flush=True)

if __name__=='__main__':asyncio.run(main(json.load(sys.stdin)))
