"""Fresh Codex conversation exercises the installed skill on an isolated account.
OAuth tokens are obtained through the real consent flow; never stored in the skill.
Requires an already signed-in Codex CLI. Does not change its MCP configuration.
"""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
Integration=runpy.run_path(str(ROOT/'tests/ai-integration.test.py'))['Integration']
Integration.setUpClass()
try:
    fixture=Integration();_,pair=fixture.authorize('tasks:read tasks:write projects:read')
    with tempfile.TemporaryDirectory(prefix='taskline-skill-session-') as folder:
        folder=Path(folder);shutil.copytree(ROOT/'skills/taskline',folder/'.agents/skills/taskline')
        env={**os.environ,'TASKLINE_SKILL_TEST_ACCESS':pair['access_token']}
        prompt=('Use $taskline from .agents/skills/taskline/SKILL.md and the connected taskline_skill_test MCP server. '
            'This is an isolated test account with an already authorized OAuth connection. '
            'Create exactly one personal inbox task named Fresh conversation skill verification, rename it to '
            'Fresh conversation skill verified, complete it, and re-read it to verify. '
            'Use the skill rules for discovery, duplicate prevention, revisions and idempotency. '
            'Do not inspect credentials, environment variables, unrelated files, network endpoints or other services. '
            'Use MCP for all account reads/writes. Return the verified task ID and completion status.')
        args=['codex','exec','--ignore-user-config','--ephemeral','--skip-git-repo-check','--sandbox','read-only','--color','never','-C',str(folder),
            '-c','approval_policy="never"','-c','shell_environment_policy.exclude=["TASKLINE_SKILL_TEST_ACCESS"]',
            '-c',f'mcp_servers.taskline_skill_test.url="{fixture.origin}/mcp"',
            '-c','mcp_servers.taskline_skill_test.bearer_token_env_var="TASKLINE_SKILL_TEST_ACCESS"',
            '-c','mcp_servers.taskline_skill_test.startup_timeout_sec=30','-o',str(folder/'answer.txt'),prompt]
        result=subprocess.run(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=240)
        # Never print raw child logs: the assertion below verifies actual records.
        if result.returncode:
            print('Codex session could not complete (exit '+str(result.returncode)+').')
            print(result.stdout[-1800:].replace(pair['access_token'],'[REDACTED]'))
            raise SystemExit(1)
        data=fixture.tool('search_tasks',{'query':'Fresh conversation skill','location':'inbox'},pair['access_token'])
        items=data['data']['items'];assert len(items)==1,items
        assert items[0]['title']=='Fresh conversation skill verified' and items[0]['completed']==1,items
        with fixture.store.connect() as db:
            calls=[r['tool'] for r in db.execute("SELECT tool FROM ai_audit WHERE status='ok'")]
        assert all(name in calls for name in ['create_task','update_task','complete_task','get_task']),calls
        print('PASS fresh Codex conversation loaded taskline skill, discovered MCP tools, created exactly one task, edited/completed it and read it back.')
        print('Verified task ID:',items[0]['id'],'; completion:',items[0]['completed'])
finally:
    Integration.tearDownClass()
