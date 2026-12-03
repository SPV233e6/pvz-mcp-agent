"""Portable PvZ handoff entrypoint. Does not start gameplay unless 'play' is requested."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
from scripts.handoff_runtime import GAME_SHA256,MCP,environment,load_config,runtime_paths

ROOT=Path(__file__).resolve().parent
def output(value):print(json.dumps(value,ensure_ascii=True,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['configure','doctor','tools','call','verify-progress','play','pause'])
    p.add_argument('tool',nargs='?')
    p.add_argument('--game');p.add_argument('--pid');p.add_argument('--speed',type=int)
    p.add_argument('--args-file');p.add_argument('--json',default='{}');p.add_argument('--out')
    p.add_argument('--save-file');p.add_argument('--mode',type=int);p.add_argument('--resume',action='store_true')
    p.add_argument('--retry',action='store_true');p.add_argument('--inspect-start',action='store_true')
    a=p.parse_args();cfg=load_config(ROOT,a.game,a.pid,a.speed)
    node,python=runtime_paths(ROOT)
    if a.command=='configure':
        (ROOT/'config.local.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
        client={'mcpServers':{'pvz-agent':{'command':str(node),'args':[str(ROOT/'launch-mcp.mjs')],'env':{'PVZ_PYTHON':str(python)}}}}
        (ROOT/'mcp-config.json').write_text(json.dumps(client,indent=2),encoding='utf-8')
        output({'config':str(ROOT/'config.local.json'),'mcp_config':str(ROOT/'mcp-config.json'),'settings':cfg});return
    if a.command=='doctor':
        game=Path(cfg['game']);digest=hashlib.sha256(game.read_bytes()).hexdigest() if game.is_file() else None
        checks={'windows':os.name=='nt','node':node.is_file(),'python':python.is_file(),
            'mcp_sdk':(ROOT/'node_modules/@modelcontextprotocol/server/dist/index.mjs').is_file(),
            'game_exists':game.is_file(),'game_build_supported':digest==GAME_SHA256}
        info={'checks':checks,'game':str(game),'actual_sha256':digest,'expected_sha256':GAME_SHA256,'settings':cfg}
        if checks['node']:info['node_version']=subprocess.check_output([str(node),'--version'],text=True).strip()
        if checks['python']:info['python_version']=subprocess.check_output([str(python),'-c','import sys,struct;print(sys.version.split()[0],struct.calcsize("P")*8)'],text=True).strip()
        output(info)
        if not all(checks.values()):raise SystemExit(2)
        return
    if a.command=='pause':
        marker=ROOT/'state/pause.request';marker.write_text('Requested by operator\n',encoding='utf-8')
        output({'pause_requested':True,'path':str(marker),'note':'The autoplay loop will pause the board and close its MCP client. This does not terminate the game.'});return
    if a.command=='play':
        cmd=[str(python),'-X','utf8','-u',str(ROOT/'normal_play.py'),'--game',cfg['game'],'--pid',str(cfg['pid']),'--speed',str(cfg['speed'])]
        if a.mode is not None:cmd+=['--mode',str(a.mode)]
        for key in ('resume','retry','inspect_start'):
            if getattr(a,key):cmd+=['--'+key.replace('_','-')]
        child=subprocess.Popen(cmd,cwd=str(ROOT),env=environment(ROOT,cfg))
        session={'pid':child.pid,'started_at':time.strftime('%Y-%m-%dT%H:%M:%S'),'command':cmd}
        target=ROOT/'state/autoplay-session.json';target.write_text(json.dumps(session,indent=2),encoding='utf-8')
        code=child.wait();session.update(exit_code=code,finished_at=time.strftime('%Y-%m-%dT%H:%M:%S'));target.write_text(json.dumps(session,indent=2),encoding='utf-8')
        raise SystemExit(code)
    with MCP(ROOT,cfg) as m:
        if a.command=='tools':result=m.request('tools/list',{})
        elif a.command=='call':
            if not a.tool:raise ValueError('call requires an actual tool name from tools/list')
            args=json.loads(Path(a.args_file).read_text(encoding='utf-8')) if a.args_file else json.loads(a.json)
            result=m.call(a.tool,args)
        else:
            s=m.call('pvz_status');records=s.get('records',[])
            result={'scene':s.get('scene'),'board':s.get('board'),'adventure_playthroughs':s.get('playthrough',0),
                'mini_completed':sum(records[i-1]>0 for i in range(16,36)) if len(records)>=70 else 0,
                'puzzle_completed':sum(records[i-1]>0 for i in list(range(51,60))+list(range(61,70))) if len(records)>=70 else 0,
                'survival_records':records[:10]}
            result['all_finite_progress_complete']=(result['adventure_playthroughs']>=1 and result['mini_completed']==20 and result['puzzle_completed']==18 and all(v>=5 for v in records[:5]) and len(records)>=10 and all(v>=10 for v in records[5:10]))
            if a.save_file:
                raw=Path(a.save_file).read_bytes()
                if len(raw)<416 or struct.unpack_from('<i',raw)[0]!=12:raise ValueError('Expected a native v12 profile, not users.dat or a board save')
                disk=list(struct.unpack_from('<100i',raw,16));result['disk_matches_memory']=disk==records
                if disk!=records:raise SystemExit('Profile disk/memory mismatch; do not claim completion')
    if a.out:Path(a.out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    else:output(result)

if __name__=='__main__':main()
