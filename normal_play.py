"""Native PvZ strategy driver. CLI entrypoint, not an importable library."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from scripts.handoff_runtime import environment, load_config, runtime_paths

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--game', help='Exact supported game executable path')
parser.add_argument('--pid', help='auto or an explicitly selected current PID')
parser.add_argument('--speed', type=int, choices=range(1,33), help='User-selected speed; default config value or 1')
parser.add_argument('--mode', type=int, choices=range(0,71), help='Play one selected mode; 0 means one current adventure board')
parser.add_argument('--resume', action='store_true', help='Explicitly clear a previous pause request and continue')
parser.add_argument('--retry', action='store_true', help='Explicitly abandon an existing board and start fresh')
parser.add_argument('--shop', action='store_true')
parser.add_argument('--inspect-start', action='store_true', help='Starts/chooses a board, then pauses and exits; not read-only')
args=parser.parse_args()
pause_request=ROOT/'state/pause.request'
if pause_request.exists():
    if not args.resume:raise SystemExit('Pause request is pending. Use --resume only after the user asks to continue.')
config=load_config(ROOT,game=args.game,pid=args.pid,speed=args.speed)
env=environment(ROOT,config)
node_path,python_path=runtime_paths(ROOT)
play_speed=config['speed']
if os.name!='nt':raise SystemExit('Windows is required')
import msvcrt
run_lock=open(ROOT/'state/autoplay.lock','a+b')
run_lock.seek(0,2)
if not run_lock.tell():run_lock.write(b'0');run_lock.flush()
run_lock.seek(0)
try:msvcrt.locking(run_lock.fileno(),msvcrt.LK_NBLCK,1)
except OSError:raise SystemExit('Another autoplay controller is already running')
if args.resume and pause_request.exists():pause_request.unlink()
log=open(ROOT/'play-progress.jsonl','a',encoding='utf-8',buffering=1)
process=subprocess.Popen([str(node_path),str(ROOT/'app/mcp-server.mjs')],
                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=open(ROOT/'play-errors.log','a'),
                         text=True,encoding='utf-8',env=env)
sequence=0
perf_stats={'calls':0,'can_place':0,'filtered':0,'seconds':0.0,'snapshot_cache_hits':0}
cached_advance=None
perf_since=time.monotonic()

def request(method,params):
    global sequence
    sequence+=1
    process.stdin.write(json.dumps(dict(jsonrpc='2.0',id=sequence,method=method,params=params))+'\n')
    process.stdin.flush()
    while True:
        line=process.stdout.readline()
        if not line:raise RuntimeError('MCP exited')
        response=json.loads(line)
        if response.get('id')==sequence:
            if 'error' in response:raise RuntimeError(response['error'])
            return response['result']

def tool(name,**args):
    global cached_advance
    cached_advance=None
    before=time.monotonic()
    perf_stats['calls']+=1
    if name=='can_place':perf_stats['can_place']+=1
    result=request('tools/call',dict(name='pvz_'+name,arguments=args))
    perf_stats['seconds']+=time.monotonic()-before
    message=result.get('structuredContent',{}).get('error',{}).get('message','')
    if result.get('isError') and name in ('can_place','place_plant') and message=='Pause the active board first':
        status=tool('status')
        if str(status.get('board'))==str(args.get('expected_board_epoch')) and status['scene']==3:
            tool('pause')
            result=request('tools/call',dict(name='pvz_'+name,arguments=args))
    if result.get('isError'):raise RuntimeError(result)
    output=result['structuredContent']
    if name=='advance' and isinstance(output,dict) and 'scene' in output:cached_advance=output
    return output

def record(event,**data):
    value=dict(time=time.strftime('%Y-%m-%dT%H:%M:%S'),event=event,**data)
    log.write(json.dumps(value)+'\n')
    if event=='wave':
        path=ROOT/'session-checkpoint.json'
        if path.exists():
            checkpoint=json.loads(path.read_text(encoding='utf-8'))
            checkpoint.update(status='active',saved_at=value['time'],resume_only_after_user_says_continue=False)
            checkpoint.setdefault('game_state',{}).update(data,speed=play_speed)
            path.write_text(json.dumps(checkpoint,ensure_ascii=False,indent=2),encoding='utf-8')
    if event in ('connected','wave','battle_failed','normal_level_complete','shop_checkpoint','all_finite_modes_completed','izombie_progress','failure_review_required','boss_status','requested_boss_replay_started','requested_boss_replay_completed'):print(json.dumps({k:v for k,v in value.items() if k not in ('formation','nearest')}),flush=True)

def choose_deck(level,count,mode=0,background=0):
    lessons=ROOT/'play-lessons.json'
    if lessons.exists():
        learned_levels=json.loads(lessons.read_text(encoding='utf-8')).get('levels',{})
        learned=learned_levels.get(f'{mode}:{0 if mode else level}',learned_levels.get(f'{mode}:{level}',{}))
        if len(learned.get('deck',[]))==count:return learned['deck']
    if 1<=mode<=10:
        if mode in (1,6):choices=[1,0,39,44,23,2,17,21,27,30]
        elif mode in (2,7):choices=[9,8,10,42,23,2,27,31,11,17]
        elif mode in (3,8):choices=[1,0,16,43,39,44,23,2,21,17]
        elif mode in (4,9):choices=[9,8,10,42,16,43,23,2,27,31]
        else:choices=[1,32,34,33,39,44,23,37,27,2]
        return choices[:count]
    if mode!=0:
        if mode==16:choices=[1,0,5,3,2,17,21,20,23,30]
        elif mode==22:choices=[1,29,0,5,3,2,17,27,20,30]
        elif mode==28:choices=[1,21,17,4,16,43,20,3,2,0]
        elif mode==31:choices=[10,42,35,16,30,23,36,31,2,20]
        elif background in (4,5):choices=[1,32,34,33,23,2,37,17,39,20]
        elif background==3:choices=[9,8,10,24,23,16,27,2,28,5]
        elif background==2:choices=[1,0,5,23,2,16,43,17,27,19]
        elif background==1:choices=[9,8,10,5,23,17,27,2,11,28]
        else:choices=[1,0,5,23,2,17,27,20,21,30]
        return choices[:count]

    if level>=41:
        choices=[1,32]
        if level>=43:choices.append(39 if level>=49 else 34)
        if level>=42:choices.append(33)
        if level>=47:choices.append(37)
        choices.extend([23 if level>=44 else 3,2,17,20,30,28])
    elif level==39:
        choices=[9,8,10,24,23,16,27,2,28,5]
    elif level>=36:
        choices=[9,8,10,28,23,16,27,2,5,24]
    elif level>=34:
        choices=[9,8,10,24,23,16,27,2,5,26]
    elif level>=33:
        choices=[9,8,26,5,23,16,2,24,10,4]
    elif level>=31:
        choices=[9,8,0,5,23,16,2,24,10,4]
    elif level>=29:
        choices=[1,0,23,20,2,16,5,17,19,18]
    elif level>=26:
        choices=[1,0,3,20,2,16,5,17,19,18]
    else:
        choices=[1,0,3,4,2,16,5,17,19,18]
    return choices[:count]

def next_mode(status):
    route=json.loads((ROOT/'play-route.json').read_text()) if (ROOT/'play-route.json').exists() else {}
    if route.get('priority')=='puzzle' and status['level']>route.get('after_adventure_level',0):
        for mode in list(range(51,60))+list(range(61,70)):
            if status['records'][mode-1]<1:return mode
        if route.get('endless_after_izombie'):return route.get('endless_mode',70)
    if not status.get('playthrough'):return 0
    if route.get('boss_replay_after_survival_day_pending') and status['records'][0]>=5:
        route['boss_replay_in_progress']=True
        (ROOT/'play-route.json').write_text(json.dumps(route,ensure_ascii=False,indent=2),encoding='utf-8')
        record('requested_boss_replay_started')
        return 35
    for mode in list(range(16,36))+list(range(51,60))+list(range(61,70))+list(range(1,11)):
        target=5 if mode<=5 else 10 if mode<=10 else 1
        if status['records'][mode-1]<target:return mode
    record('all_finite_modes_completed')
    raise SystemExit(0)

def review_failure(state):
    path=ROOT/'play-lessons.json'
    lessons=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'version':1,'levels':{},'failures':[]}
    enemies=[z for z in state.get('zombies',[]) if z['hp']>0 and z['type'] not in (20,25)]
    failed={'time':time.strftime('%Y-%m-%dT%H:%M:%S'),'mode':state.get('mode'),'level':state.get('level'),
            'wave':state.get('waves',{}).get('spawned_count'),'stage':state.get('status',{}).get('survival_rounds'),'sun':state.get('sun',{}).get('stored'),
            'remaining_mowers':[m['row'] for m in state.get('mowers',[])],
            'nearest_enemies':[{'type':z['type'],'row':z['row'],'x':round(z['x'])} for z in sorted(enemies,key=lambda z:z['x'])[:8]],
            'deck':[c['type'] for c in state.get('cards',[]) if c['occupied']]}
    lessons.setdefault('failures',[]).append(failed)
    path.write_text(json.dumps(lessons,ensure_ascii=False,indent=2),encoding='utf-8')
    record('failure_review_required',**{k:v for k,v in failed.items() if k!='time'})

def prepare(boundary_state=None):
    current=tool('status')
    if current['scene']==8:
        tool('continue_screen')
        current=tool('status')
    if current['scene'] in (4,5,7,8):
        record('battle_failed' if current['scene']==4 else 'normal_level_complete',mode=current['mode'],next_level=current['level'],puzzle_completed=sum(current['records'][i-1]>0 for i in list(range(51,60))+list(range(61,70))))
        if current['scene']==4:review_failure(boundary_state or tool('get_state'))
        elif boundary_state:
            path=ROOT/'play-lessons.json'
            lessons=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'version':1,'levels':{}}
            key=f"{boundary_state['mode']}:{boundary_state['level'] if boundary_state['mode']==0 else 0}"
            learned=lessons.setdefault('levels',{}).setdefault(key,{})
            learned.update(verified_win=True,winning_deck=[c['type'] for c in boundary_state.get('cards',[]) if c['occupied']],remaining_mowers=last_battle_summary.get(boundary_state['mode'],{}).get('mowers',[m['row'] for m in boundary_state.get('mowers',[])]))
            path.write_text(json.dumps(lessons,ensure_ascii=False,indent=2),encoding='utf-8')
        if current['scene']!=4 and current['mode']==35:
            route_path=ROOT/'play-route.json'
            route=json.loads(route_path.read_text(encoding='utf-8'))
            if route.get('boss_replay_in_progress'):
                route['boss_replay_after_survival_day_pending']=False
                route['boss_replay_in_progress']=False
                route_path.write_text(json.dumps(route,ensure_ascii=False,indent=2),encoding='utf-8')
                record('requested_boss_replay_completed')
        tool('return_to_menu')
        checkpoint_path=ROOT/'session-checkpoint.json'
        if checkpoint_path.exists():
            checkpoint=json.loads(checkpoint_path.read_text(encoding='utf-8'))
            checkpoint.setdefault('progress',{}).update(adventure_playthroughs=current['playthrough'],next_adventure_level=current['level'],mini_completed=[m for m in range(16,36) if current['records'][m-1]],puzzles_completed=[m for m in list(range(51,60))+list(range(61,70)) if current['records'][m-1]],survival_records=current['records'][:10])
            checkpoint_path.write_text(json.dumps(checkpoint,ensure_ascii=False,indent=2),encoding='utf-8')
        if current['scene']==4:raise SystemExit(3)
        if args.mode is not None and current['mode']==args.mode:
            record('requested_mode_complete',mode=current['mode'])
            raise SystemExit(0)
        if ('--shop' in sys.argv or current['mode']==0 and (current['level'] in (41,45,49) or current.get('playthrough',0)>0) or current['mode'] in (35,59)) and current['scene']!=4:
            record('shop_checkpoint',level=current['level'])
            raise SystemExit(0)
        tool('start_game',mode=str(next_mode(tool('status'))))
    current=tool('status')
    if current['scene']==1:
        tool('start_game',mode=str(next_mode(tool('status'))))
        current=tool('status')
    if current['scene']==2 and current['board']:tool('resume')
    deadline=time.monotonic()+(120 if current['mode']==35 or current['mode']==0 and current['level']==50 else 45)
    while current['scene']!=3:
        current=tool('status')
        if current.get('dialogue_index',-1)>=0:
            tool('continue_dialogue',expected_message_index=current['dialogue_index'],expected_board_epoch=current['board'])
        if current.get('chooser_ready'):
            deck=choose_deck(current['level'],current.get('required_cards',6),current['mode'],current.get('background_type',0))
            if current['mode']==7:
                stage=current.get('survival_rounds',0)
                deck=[9,8,10,42,36,30,27,11,2] if stage==0 else [9,10,42,36,30,27,11,31,37] if stage==1 else [9,10,42,36,30,27,21,31 if stage==2 else 2,37]
            if current['mode']==9:
                stage=current.get('survival_rounds',0)
                deck=[9,8,10,42,36,30,16,43,27] if stage==0 else [9,10,42,36,30,16,43,27,37]
                if stage>=2:
                    cattails=sum(p['type']==43 for p in tool('get_state')['plants'])
                    tool('resume')
                    if cattails>=4:deck=[9,10,42,36,30,21,43,2,37]
            if current['mode']==10:
                stage=current.get('survival_rounds',0)
                deck=[1,32,17,33,39,44,23,37,27] if stage==0 else [1,41,17,33,39,44,23,37,27] if stage==1 else [1,41,2,33,39,44,23,37,27] if stage==2 else [1,17,2,33,39,20,23,37,27]
            if current['mode']==5 and current.get('survival_rounds',0)>=1 and 34 in deck:
                deck=[(27 if 27 not in deck else 2) if kind==34 else kind for kind in deck]
            tool('select_seeds',seeds=deck,expected_board_epoch=current['board'])
        if time.monotonic()>deadline:raise RuntimeError('Waiting for a native dialogue or special level')
        time.sleep(.2)

placement_rejections={}
last_battle_summary={}

def bobsled_turn(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3)]
    land=(1,2,5,6)
    def at(row,col,types=None):return any(p['row']==row and p['col']==col and (p['type'] not in (16,30) if types is None else p['type'] in types) for p in plants)
    def place(kind,row,col):
        if kind not in cards:return False
        key=(epoch,kind,row,col)
        updates=s['counters']['gameplay_updates']
        if updates-placement_rejections.get(key,-100000)<500:return False
        if not tool('can_place',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=epoch)['allowed']:
            placement_rejections[key]=updates
            return False
        tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=epoch)
        if kind==20:placement_rejections.clear()
        record('bobsled_action',type=kind,row=row,col=col,sun=sun);return True
    threats=sorted(live,key=lambda z:z['x'])
    for z in threats:
        if z['row'] not in land:continue
        row=z['row']
        if 17 in cards and (z['type']==12 and z['x']<520 or z['x']<320):
            col=max(1,min(4,int((z['x']-40)/80)+1))
            for c in (col,max(1,col-1),min(4,col+1)):
                if not at(row,c) and place(17,row,c):return
        if 20 in cards and z['x']<540:
            for c in (2,3,1):
                if not at(row,c) and place(20,row,c):return
        if 2 in cards and z['x']<330:
            col=max(1,min(4,int((z['x']-40)/80)+1))
            if not at(row,col) and place(2,row,col):return
    economy=sum(p['type']==1 for p in plants)
    if economy>=3 and 21 in cards:
        lanes=sorted(land,key=lambda r:min((z['x'] for z in live if z['row']==r),default=2000))
        for row in lanes:
            if at(row,4,(21,)):continue
            if not at(row,4) and place(21,row,4):return
    if 4 in cards:
        for row in sorted(land,key=lambda r:min((z['x'] for z in live if z['row']==r),default=2000)):
            if not at(row,3) and not any(z['row']==row and z['x']<450 for z in live):
                if place(4,row,3):return
    if economy>=4 and 43 in cards:
        for row in (3,4):
            for col in (3,4):
                if at(row,col,(16,)) and not at(row,col):
                    if place(43,row,col):return
        if 16 in cards and sun>=250:
            for col in (3,4):
                for row in (3,4):
                    if not at(row,col,(16,)) and place(16,row,col):return
    barrier=3 if 3 in cards else 23
    if barrier in cards:
        for z in threats:
            if z['row'] in land and z['x']<430 and z['type']!=12 and not at(z['row'],2):
                if place(barrier,z['row'],2):return
    if economy<8:
        if 1 in cards:
            for row in land:
                if not at(row,1) and place(1,row,1):return
            for col in (1,2):
                for row in (3,4):
                    if at(row,col,(16,)) and not at(row,col) and place(1,row,col):return
        if 16 in cards:
            for col in (1,2):
                for row in (3,4):
                    if not at(row,col,(16,)) and place(16,row,col):return


def night_survival_turn(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    stage=s['status'].get('survival_rounds',0)
    live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['type']!=20]
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    def at(r,c,types=None):return next((p for p in plants if p['row']==r and p['col']==c and (p['type']!=30 if types is None else p['type'] in types)),None)
    def grave(r,c):return any(g['row']==r and g['col']==c for g in s['graves'])
    def shovel(p):tool('shovel',plant_id=p['id'],row=p['row'],col=p['col'],expected_board_epoch=epoch)
    def place(kind,r,c):
        if kind not in cards or not tool('can_place',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)['allowed']:return False
        tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)
        record('night_funnel_action',type=kind,row=r,col=c,sun=sun,stage=stage);return True
    if any(z['type']==16 and z['phase']==73 for z in live):
        if 27 in cards:
            for c in (9,8,7,6,3):
                for r in (1,3,5):
                    old=at(r,c)
                    if old and old['type']!=8:continue
                    if grave(r,c):continue
                    if old:shovel(old)
                    if place(27,r,c):return
        return
    if 2 in cards:
        targets=[z for z in live if z['type'] in (23,32) and z['x']<650 or z['type'] in (12,22) and z['x']<750 or z['type']==15 and z['x']<620 or z['x']<240]
        for z in sorted(targets,key=lambda z:z['x']):
            for r in sorted(range(1,6),key=lambda r:(abs(r-z['row']),r==z['row'])):
                if abs(r-z['row'])>1:continue
                for c in range(1,10):
                    if abs(80+80*(c-1)-(z['x']+50))>100 or grave(r,c):continue
                    old=at(r,c)
                    if old and old['type'] not in (8,9):continue
                    if old:shovel(old)
                    if place(2,r,c):return
    economy=sum(p['type']==9 for p in plants)
    if 8 in cards:
        for z in sorted((z for z in live if z['x']<500),key=lambda z:z['x']):
            col=max(1,min(9,int((z['x']-40)/80)+1))
            for c in (col,max(1,col-1)):
                if not at(z['row'],c) and not grave(z['row'],c) and place(8,z['row'],c):return
    solar_cells=[(r,c) for c in (1,2,3) for r in (1,3,5)]+[(2,1),(4,1)]
    if economy<6 and 9 in cards:
        for r,c in solar_cells:
            if not at(r,c) and place(9,r,c):return
    if 36 in cards:
        for p in sorted((p for p in plants if p['type']==36 and p['hp']<100),key=lambda p:p['hp']):
            shovel(p)
            place(36,p['row'],p['col']);return
        for r in (2,4):
            if not any(p['type']==36 and p['row']==r for p in plants):
                for c in (7,8,6,5):
                    if not at(r,c) and not grave(r,c) and place(36,r,c):return
    if 21 in cards:
        vehicle_rows={z['row'] for z in live if z['type'] in (12,22)}
        for r in sorted(range(1,6),key=lambda r:r not in vehicle_rows):
            if any(p['type']==21 and p['row']==r for p in plants):continue
            if r not in vehicle_rows and sun<250:continue
            for c in (9,8,7):
                if not at(r,c) and not grave(r,c) and place(21,r,c):return
    if 11 in cards:
        critical=[g for g in s['graves'] if g['row'] in (2,4) and g['col'] in (6,7,8) and not any(p['type']==36 and p['row']==g['row'] for p in plants)]
        targets=critical or (s['graves'] if stage>=1 and sun>=200 or sun>=350 else [])
        if targets:
            g=min(targets,key=lambda g:(g['col']!=9,g['col']))
            if place(11,g['row'],g['col']):return
    # A pair of central mushroom bands attacks diverted traffic in rows 1, 3 and 5.
    core=[(r,c) for c in (4,5,6) for r in (2,4)]
    for r,c in core:
        p=at(r,c)
        if p and p['type']==8 and all(k in cards for k in (10,42)) and sun>=225:
            shovel(p)
            tool('place_plant',card_slot=cards[10]['slot'],row=r,col=c,expected_board_epoch=epoch)
            tool('place_plant',card_slot=cards[42]['slot'],row=r,col=c,expected_board_epoch=epoch)
            record('night_funnel_puff_upgraded',row=r,col=c);return
        if p and p['type']==10:
            if place(42,r,c):return
        elif not p and not grave(r,c) and 10 in cards and 42 in cards and sun>=225:
            if place(10,r,c):
                tool('place_plant',card_slot=cards[42]['slot'],row=r,col=c,expected_board_epoch=epoch)
                record('night_funnel_gloom',row=r,col=c);return
    if economy<11 and 9 in cards:
        for r,c in solar_cells:
            old=at(r,c)
            if old and old['type']==8 and not any(z['row']==r and z['x']<250 for z in live):
                shovel(old)
                place(9,r,c);return
            if not at(r,c) and place(9,r,c):return
    if stage>=1 and 37 in cards and economy>=8:
        for r in (2,4):
            if not at(r,2) and place(37,r,2):return
    if stage>=1 and 31 in cards and economy>=8:
        for r in (2,4):
            if not at(r,3) and place(31,r,3):return
    if 30 in cards:
        for p in sorted((p for p in plants if p['type'] in (42,10)),key=lambda p:(p['type']!=42,-p['col'])):
            shell=at(p['row'],p['col'],(30,))
            if (not shell or shell['hp']<1000) and place(30,p['row'],p['col']):return
    if 36 in cards:
        for r in (2,4):
            if not at(r,7) and not grave(r,7) and place(36,r,7):return
            if not at(r,8) and not grave(r,8) and place(36,r,8):return
        for p in plants:
            if p['type']==36 and p['col'] in (5,6) and any(q['type']==36 and q['row']==p['row'] and q['col']>=7 for q in plants):
                shovel(p);return
    if sum(p['type']==42 and p['row'] in (2,4) and p['col'] in (4,5,6) for p in plants)>=6 and economy>=8 and all(k in cards for k in (10,42,30)) and sun>=400:
        for r in (2,4):
            p=at(r,1)
            if p and p['type']==9:
                shovel(p)
                for kind in (10,42,30):tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=1,expected_board_epoch=epoch)
                record('night_funnel_rear_gloom',row=r);return
    if 10 in cards and economy>=8:
        for r in (1,3,5):
            if not at(r,4) and place(10,r,4):return
    if 8 in cards:
        for r in sorted((1,3,5),key=lambda r:min((z['x'] for z in live if z['row']==r),default=1500)):
            for c in (5,6,7,8,9,4):
                if not at(r,c) and not grave(r,c) and place(8,r,c):return


def fog_survival_turn(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    stage=s['status'].get('survival_rounds',0)
    live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['type']!=20]
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    def at(r,c,types=None):return next((p for p in plants if p['row']==r and p['col']==c and (p['type'] not in (16,30) if types is None else p['type'] in types)),None)
    def grave(r,c):return any(g['row']==r and g['col']==c for g in s['graves'])
    def shovel(p):tool('shovel',plant_id=p['id'],row=p['row'],col=p['col'],expected_board_epoch=epoch)
    def place(kind,r,c):
        if kind not in cards or not tool('can_place',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)['allowed']:return False
        tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)
        record('fog_funnel_action',type=kind,row=r,col=c,sun=sun,stage=stage);return True
    if any(c['type']==27 for c in s['cards']) and any(z['type']==16 and z['phase']==73 for z in live):
        if 27 in cards:
            for c in (9,8,7,6,3):
                for r in (1,6):
                    old=at(r,c)
                    if old and old['type']!=8:continue
                    if grave(r,c):continue
                    if old:shovel(old)
                    if place(27,r,c):return
        return
    if 2 in cards:
        targets=[z for z in live if z['type'] in (23,32) and z['x']<650 or z['type'] in (12,22) and z['x']<750 or z['type']==15 and z['x']<620 or z['x']<240]
        for z in sorted(targets,key=lambda z:z['x']):
            for r in sorted((1,2,5,6),key=lambda r:(abs(r-z['row']),r==z['row'])):
                if abs(r-z['row'])>1:continue
                for c in range(1,10):
                    if abs(80+80*(c-1)-(z['x']+50))>100 or grave(r,c):continue
                    old=at(r,c)
                    if old and old['type'] not in (8,9):continue
                    if old:shovel(old)
                    if place(2,r,c):return
    economy=sum(p['type']==9 for p in plants)
    if 8 in cards:
        for z in sorted((z for z in live if z['x']<500 and z['row'] in (1,2,5,6)),key=lambda z:z['x']):
            col=max(1,min(9,int((z['x']-40)/80)+1))
            for c in (col,max(1,col-1)):
                if not at(z['row'],c) and not grave(z['row'],c) and place(8,z['row'],c):return
    solar_cells=[(r,c) for c in (1,2,3,4) for r in (1,6)]+[(2,1),(5,1)]
    if economy<6 and 9 in cards:
        for r,c in solar_cells:
            if not at(r,c) and place(9,r,c):return
    cats=sum(p['type']==43 for p in plants)
    if 43 in cards and cats<4 and (cats<2 or sun>=600):
        for r in (3,4):
            for c in (1,2):
                old=at(r,c)
                if not old and at(r,c,(16,)):
                    if place(43,r,c):return
                elif not old and 16 in cards and sun>=250:
                    if place(16,r,c):
                        tool('place_plant',card_slot=cards[43]['slot'],row=r,col=c,expected_board_epoch=epoch)
                        record('fog_funnel_cattail',row=r,col=c);return
    if 36 in cards:
        for p in sorted((p for p in plants if p['type']==36 and p['hp']<100),key=lambda p:p['hp']):
            shovel(p)
            place(36,p['row'],p['col']);return
        for r in (2,5):
            if not any(p['type']==36 and p['row']==r for p in plants):
                for c in (7,8,6,5):
                    if not at(r,c) and not grave(r,c) and place(36,r,c):return
    if 21 in cards:
        vehicle_rows={z['row'] for z in live if z['type'] in (12,22)}
        for r in sorted((1,2,5,6),key=lambda r:r not in vehicle_rows):
            if any(p['type']==21 and p['row']==r for p in plants):continue
            if r not in vehicle_rows and sun<250:continue
            for c in (9,8,7):
                if not at(r,c) and not grave(r,c) and place(21,r,c):return
    if 11 in cards:
        critical=[g for g in s['graves'] if g['row'] in (2,5) and g['col'] in (6,7,8) and not any(p['type']==36 and p['row']==g['row'] for p in plants)]
        targets=critical or (s['graves'] if stage>=1 and sun>=200 or sun>=350 else [])
        if targets:
            g=min(targets,key=lambda g:(g['col']!=9,g['col']))
            if place(11,g['row'],g['col']):return
    # Two land mushroom bands cover diverted traffic in rows 1 and 6; cattails cover the pool.
    core=[(r,c) for c in (4,5,6) for r in (2,5)]
    for r,c in core:
        p=at(r,c)
        if p and p['type']==8 and all(k in cards for k in (10,42)) and sun>=225:
            shovel(p)
            tool('place_plant',card_slot=cards[10]['slot'],row=r,col=c,expected_board_epoch=epoch)
            tool('place_plant',card_slot=cards[42]['slot'],row=r,col=c,expected_board_epoch=epoch)
            record('fog_funnel_puff_upgraded',row=r,col=c);return
        if p and p['type']==10:
            if place(42,r,c):return
        elif not p and not grave(r,c) and 10 in cards and 42 in cards and sun>=225:
            if place(10,r,c):
                tool('place_plant',card_slot=cards[42]['slot'],row=r,col=c,expected_board_epoch=epoch)
                record('fog_funnel_gloom',row=r,col=c);return
    if economy<11 and 9 in cards:
        for r,c in solar_cells:
            old=at(r,c)
            if old and old['type']==8 and not any(z['row']==r and z['x']<250 for z in live):
                shovel(old)
                place(9,r,c);return
            if not at(r,c) and place(9,r,c):return
    if stage>=1 and 37 in cards and economy>=8:
        for r in (2,5):
            if not at(r,2) and place(37,r,2):return
    if stage>=1 and 31 in cards and economy>=8:
        for r in (2,5):
            if not at(r,3) and place(31,r,3):return
    if 30 in cards:
        for p in sorted((p for p in plants if p['type'] in (42,10)),key=lambda p:(p['type']!=42,-p['col'])):
            shell=at(p['row'],p['col'],(30,))
            if (not shell or shell['hp']<1000) and place(30,p['row'],p['col']):return
    if 36 in cards:
        for r in (2,5):
            if not at(r,7) and not grave(r,7) and place(36,r,7):return
            if not at(r,8) and not grave(r,8) and place(36,r,8):return
        for p in plants:
            if p['type']==36 and p['col'] in (5,6) and any(q['type']==36 and q['row']==p['row'] and q['col']>=7 for q in plants):
                shovel(p);return
    if sum(p['type']==42 and p['row'] in (2,5) and p['col'] in (4,5,6) for p in plants)>=6 and cats>=2 and sun>=400 and all(k in cards for k in (10,42)):
        for r in (3,4):
            old=at(r,4)
            if old and old['type']!=10:continue
            if not old:
                if not at(r,4,(16,)) and not place(16,r,4):continue
                tool('place_plant',card_slot=cards[10]['slot'],row=r,col=4,expected_board_epoch=epoch)
                tool('place_plant',card_slot=cards[42]['slot'],row=r,col=4,expected_board_epoch=epoch)
                record('fog_funnel_water_gloom',row=r,col=4);return
            if old['type']==10 and place(42,r,4):return
    if sum(p['type']==42 and p['row'] in (2,5) and p['col'] in (4,5,6) for p in plants)>=6 and economy>=8 and all(k in cards for k in (10,42,30)) and sun>=400:
        for r in (2,5):
            p=at(r,1)
            if p and p['type']==9:
                shovel(p)
                for kind in (10,42,30):tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=1,expected_board_epoch=epoch)
                record('fog_funnel_rear_gloom',row=r);return
    if 10 in cards and economy>=8:
        for r in (1,6):
            if not at(r,4) and place(10,r,4):return
    if 8 in cards:
        for r in sorted((1,6),key=lambda r:min((z['x'] for z in live if z['row']==r),default=1500)):
            for c in (5,6,7,8,9,4):
                if not at(r,c) and not grave(r,c) and place(8,r,c):return


def roof_survival_emergency(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['type']!=20 and z['x']<850]
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    def upper(r,c):return next((p for p in plants if p['row']==r and p['col']==c and p['type']!=33),None)
    def cast(kind,target,whole_row=False):
        if kind not in cards:return False
        choices=[]
        for r in range(1,6):
            if r!=target['row']:continue
            for col in range(1,10):
                x=80+80*(col-1)
                if not whole_row and abs(x-(target['x']+60))>(100 if kind==17 else 90):continue
                old=upper(r,col)
                pot=next((p for p in plants if p['row']==r and p['col']==col and p['type']==33),None)
                expendable=(32,34,1,23)
                emergency_row=whole_row and (target['x']<250 or target['type'] in (23,32) and target['x']<600)
                if old and old['type'] not in expendable and not emergency_row:continue
                cost=cards[kind]['base_cost']+(0 if pot else 25)
                if sun<cost or not pot and 33 not in cards:continue
                penalty=0 if not old else 100 if old['type']==23 else 200 if old['type'] in (32,34) else 500 if old['type']==1 else 800 if old['type']==37 else 1000
                choices.append((penalty+(0 if pot else 25)+(0 if whole_row else abs(x-(target['x']+60))),r,col,old,pot))
        if not choices:return False
        _,r,col,old,pot=min(choices,key=lambda x:x[0])
        if old:tool('shovel',plant_id=old['id'],row=r,col=col,expected_board_epoch=epoch)
        if not pot:tool('place_plant',card_slot=cards[33]['slot'],row=r,col=col,expected_board_epoch=epoch)
        tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=col,expected_board_epoch=epoch)
        record('roof_reserved_instant',type=kind,row=r,col=col,target_type=target['type'],target_x=target['x'],sun=sun)
        return True
    balloons=[z for z in live if z['type']==16 and z['phase']==73]
    if balloons:
        if 27 in cards:
            target=min(balloons,key=lambda z:z['x'])
            if cast(27,target,True):return True
        return True
    def pending(z):
        return any(p['type']==20 and p['row']==z['row'] or p['type']==2 and abs(p['row']-z['row'])<=1 and abs(p['x']+40-(z['x']+60))<150 or p['type']==17 and p['row']==z['row'] and abs(p['x']-z['x'])<140 for p in plants)
    threats=[z for z in live if not pending(z)]
    urgent=sorted((z for z in threats if z['x']<250),key=lambda z:z['x'])
    for z in urgent:
        row_garg=any(q['type'] in (23,32) and q['row']==z['row'] for q in live)
        if row_garg and cast(20,z,True):return True
        if cast(17,z) or cast(2,z) or cast(20,z,True):return True
    if s['status'].get('survival_rounds',0)<=1:
        for z in sorted((z for z in threats if z['x']<550 and z['type'] in (3,4,7) or z['x']<350 and z['type']==2 and not any(p['type']==23 and p['row']==z['row'] for p in plants)),key=lambda z:z['x']):
            if cast(17,z):return True
    gargs=[z for z in threats if z['type'] in (23,32) and z['x']<700]
    gargs.sort(key=lambda z:(-sum(q['type'] in (23,32) and abs(q['row']-z['row'])<=1 and abs(q['x']-z['x'])<140 for q in threats),z['x']))
    for z in gargs:
        nearby=sum(q['type'] in (23,32) and abs(q['row']-z['row'])<=1 and abs(q['x']-z['x'])<140 for q in threats)
        same=sum(q['type'] in (23,32) and q['row']==z['row'] and q['x']<750 for q in threats)
        if (nearby>=2 or z['x']<520) and cast(2,z):return True
        if (same>=2 or z['x']<550) and cast(20,z,True):return True
        if z['x']<600 and cast(17,z):return True
    vehicles=sorted((z for z in threats if z['type'] in (12,22) and z['x']<720),key=lambda z:z['x'])
    for z in vehicles:
        if cast(17,z) or cast(2,z) or cast(20,z,True):return True
    return False


def last_stand_turn(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    setup=s['status'].get('challenge_state')==0
    stage=s['status'].get('survival_rounds',0)
    def at(r,c,kinds=None):return next((p for p in plants if p['row']==r and p['col']==c and (p['type'] not in (16,30) if kinds is None else p['type'] in kinds)),None)
    waiting=False
    def place(kind,r,c):
        nonlocal waiting
        raw=next((c for c in s['cards'] if c['type']==kind and c['occupied']),None)
        if kind not in cards:
            if raw and raw['base_cost']<=sun and not raw['ready']:waiting=True
            return False
        if not tool('can_place',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)['allowed']:return False
        tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)
        record('last_stand_action',type=kind,row=r,col=c,stage=stage,sun=sun);return True
    if setup:
        obsolete=next((p for p in plants if p['type']==23 and p['row'] in (2,5)),None)
        if obsolete:
            tool('shovel',plant_id=obsolete['id'],row=obsolete['row'],col=obsolete['col'],expected_board_epoch=epoch)
            record('last_stand_front_opened',row=obsolete['row']);return
    if not setup and 2 in cards:
        live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3)]
        for z in sorted(live,key=lambda z:z['x']):
            if z['row'] in (3,4):continue
            cluster=sum(abs(q['row']-z['row'])<=1 and abs(q['x']-z['x'])<120 for q in live)
            if not (z['type']==15 and z['x']<620 or z['x']<220):continue
            col=max(1,min(9,int((z['x']-40)/80)+1))
            for c in (col,max(1,col-1),min(9,col+1)):
                if not at(z['row'],c) and place(2,z['row'],c):return
    gloom=[(r,c) for c in (6,5,4,3) for r in (2,5)]+[(3,4),(4,4)]
    pending=False
    for r,c in gloom:
        if not setup:continue
        inner=at(r,c)
        kind=None
        if r in (3,4) and not at(r,c,(16,)):kind=16
        elif not inner:kind=10
        elif inner['type']==10:kind=42
        elif inner['sleeping']:kind=35
        if kind is not None:
            if not inner and kind==10 and sun<300:continue
            pending=True
            if place(kind,r,c):return
    shells=[(2,6),(5,6),(3,4),(4,4),(1,5),(6,5)]
    for r,c in shells:
        if not at(r,c):continue
        if not at(r,c,(30,)):
            pending=True
            if place(30,r,c):return
    for r in (3,4):
        if not at(r,5,(23,)):
            pending=True
            kind=16 if not at(r,5,(16,)) else 23
            if place(kind,r,5):return
    for col in (7,8,9):
        for r in (2,5):
            garlic=at(r,col,(36,))
            if garlic and garlic['hp']<90 and 36 in cards:
                tool('shovel',plant_id=garlic['id'],row=r,col=col,expected_board_epoch=epoch)
                place(36,r,col);return
            if not garlic:
                pending=True
                if place(36,r,col):return
    for r in (1,6):
        magnet=at(r,5,(31,))
        if not magnet:
            pending=True
            if setup and place(31,r,5):return
        elif magnet['sleeping']:
            pending=True
            if place(35,r,5):return
    for p in sorted(plants,key=lambda p:p['hp']/max(1,p['max_hp'])):
        if p['type']==30 and p['hp']<p['max_hp']/3:
            if place(p['type'],p['row'],p['col']):return
    if setup and (not pending or stage>0 and not waiting):
        record('last_stand_setup_ready',stage=stage,sun=sun,plants=len(plants))
        print(json.dumps({'event':'last_stand_setup_ready','stage':stage,'sun':sun}),flush=True)
        raise SystemExit(0)


def zombotany_turn(s):
    plants=s['plants'];epoch=s['board_epoch'];sun=s['sun']['stored']
    cards={c['type']:c for c in s['cards'] if c['occupied'] and c['ready'] and c['base_cost'] is not None and c['base_cost']<=sun}
    live=[z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3)]
    def at(r,c,kinds=None):return next((p for p in plants if p['row']==r and p['col']==c and (p['type'] not in (16,30) if kinds is None else p['type'] in kinds)),None)
    def place(kind,r,c):
        if kind not in cards:return False
        if not tool('can_place',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)['allowed']:return False
        tool('place_plant',card_slot=cards[kind]['slot'],row=r,col=c,expected_board_epoch=epoch)
        record('zombotany_action',type=kind,row=r,col=c,sun=sun);return True
    economy=sum(p['type']==1 for p in plants)
    # Keep the economy out of the lanes receiving diverted fire heads and shooters.
    if economy<2 and 1 in cards:
        for r in (2,5):
            if not at(r,1) and place(1,r,1):return
    for p in sorted(plants,key=lambda p:p['hp']/max(1,p['max_hp'])):
        if p['type']==3 and p['hp']<p['max_hp']/3 and place(3,p['row'],p['col']):return
        if p['type']==36 and p['hp']<100 and 36 in cards:
            tool('shovel',plant_id=p['id'],row=p['row'],col=p['col'],expected_board_epoch=epoch)
            place(36,p['row'],p['col']);return
    # Mines cover the outer lanes while the permanent crossfire grows.
    if 4 in cards:
        for z in sorted(live,key=lambda z:z['x']):
            if z['row'] not in (1,6) or z['x']<470:continue
            if any(p['type']==4 and p['row']==z['row'] for p in plants):continue
            for col in (4,3):
                if not at(z['row'],col) and place(4,z['row'],col):return
    if 36 in cards:
        for col in (7,8,9):
            for r in (2,5):
                if col>7 and economy<4:continue
                if not at(r,col) and place(36,r,col):return
    if 3 in cards:
        for z in sorted(live,key=lambda z:z['x']):
            row=z['row']
            if row in (2,5):continue
            if z['x']>(790 if z['type'] in (26,29) and row in (3,4) else 520):continue
            if at(row,5):continue
            if row in (3,4) and not at(row,5,(16,)):
                if place(16,row,5):return
            elif place(3,row,5):return
    # Plant a complete, awake Gloom in one paused turn, never feed sleeping bases.
    existing=sum(p['type']==42 for p in plants if p['row'] in (2,5))
    if sun>=300 and all(k in cards for k in (10,42,35)) and economy>=4:
        for col in (6,5):
            if col==5 and sum(p['type']==43 for p in plants)<2:continue
            for r in sorted((2,5),key=lambda r:sum(p['row']==r and p['type']==42 for p in plants)):
                if not at(r,col):
                    if place(10,r,col):
                        place(42,r,col);place(35,r,col);return
    if 43 in cards and sun>=250 and economy>=4:
        for col in (1,2):
            for row in (3,4):
                if at(row,col,(43,)):continue
                if not at(row,col,(16,)):
                    if place(16,row,col):
                        place(43,row,col);return
                elif place(43,row,col):return
    if 1 in cards and economy<8:
        for col in (1,2,3,4):
            for r in (2,5):
                if not at(r,col) and place(1,r,col):return


def boss_turn(s):
    def active(v):return [p for p in v['plants'] if not p.get('squished')]
    def bank(v,k):return next((c for c in v['cards'] if c['occupied'] and c['type']==k and c['ready']),None)
    def amount(v,k):return sum(c['occupied'] and c['type']==k for c in v['cards'])
    def inner(v,r,c):return next((p for p in active(v) if p['row']==r and p['col']==c and p['type']!=33),None)
    def pot(v,r,c):return any(p['row']==r and p['col']==c and p['type']==33 for p in active(v))
    def place(v,k,r,c):
        card=bank(v,k)
        if not card:return None
        if not tool('can_place',card_slot=card['slot'],row=r,col=c,expected_board_epoch=v['board_epoch'])['allowed']:return None
        result=tool('place_plant',card_slot=card['slot'],row=r,col=c,expected_board_epoch=v['board_epoch'],expected_cards_revision=v['cards_revision'])
        record('boss_action',type=k,row=r,col=c)
        return result
    rows=list(range(1,6));plants=active(s)
    live=[z for z in s['zombies'] if z['type'] not in (20,25) and z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['x']<850]
    boss=next((z for z in s['zombies'] if z['type']==25),None)
    mowers={m['row'] for m in s['mowers']}
    def risk(z):return (z['x']+60)/max(.025,abs(z.get('vx',.2))*(.5 if z['chill_countdown']>0 else 1))+z['freeze_countdown']+z['butter_countdown']+(250 if z['row'] in mowers else 0)
    def underserved(z):
        power=sum({32:26.7,34:8.3,39:26.7}.get(p['type'],0) for p in plants if p['row']==z['row'] and p['x']<z['x']+50)
        demand=z['hp']+z['helmet_hp']+z['shield_hp']+.25*sum(q['hp']+q['helmet_hp']+q['shield_hp'] for q in live if q['id']!=z['id'] and q['row']==z['row'] and abs(q['x']-z['x'])<140)
        return power<1 or demand/(power*.7)>risk(z)/100
    live.sort(key=risk)
    pending_ice=any(p['type']==14 for p in plants)
    pending_fire={p['row'] for p in plants if p['type']==20}
    def cast(k,target_rows):
        target_rows=list(dict.fromkeys(target_rows))
        for r in target_rows:
            if k==20 and r in pending_fire:continue
            for c in (4,1,5,2,3,6,7,8):
                if pot(s,r,c) and not inner(s,r,c):
                    result=place(s,k,r,c)
                    if result:return result
        if bank(s,33):
            for r in target_rows:
                if k==20 and r in pending_fire:continue
                for c in (1,4,5,2,3,6,7):
                    if not pot(s,r,c) and not inner(s,r,c):
                        ready=place(s,33,r,c)
                        if ready:
                            result=place(ready,k,r,c)
                            return result or ready
        if s['status']['interaction']['shovel']['available']:
            choices=[p for p in plants if p['type'] in (32,34,39) and p['row'] in target_rows and (k!=20 or p['row'] not in pending_fire)]
            if choices:
                p=min(choices,key=lambda p:(target_rows.index(p['row']),p['type']!=34,p['type']==39,-p['col']))
                ready=tool('shovel',plant_id=p['id'],row=p['row'],col=p['col'],expected_board_epoch=s['board_epoch'])['state']
                result=place(ready,k,p['row'],p['col'])
                record('boss_emergency_tile_freed',removed=p['type'],type=k,row=p['row'],col=p['col'])
                return result or ready
        return None
    def fire(targets):
        if not bank(s,20):return None
        return cast(20,[z['row'] for z in targets if z['row'] not in pending_fire])
    if boss and boss.get('ball_active'):
        kind=14 if boss['ball_is_fire'] else 20
        if bank(s,kind) and (kind!=14 or not pending_ice) and (kind!=20 or boss['ball_row'] not in pending_fire):
            result=cast(kind,rows if kind==14 else [boss['ball_row']])
            if result:return result
    # Preserve the last fire card when the existing lane can finish its target.
    critical=[z for z in live if z['type']==18 and z['x']<790 and underserved(z) or abs(z.get('vx',0))>.6 and z['x']<650 and underserved(z) or z['type']==22 and z['x']<650 or z['type']==12 and z['x']<500 or z['x']<250 and z['row'] not in mowers and underserved(z)]
    if critical and bank(s,20):
        targets=[z for z in critical if amount(s,20)>=2 or risk(z)<850 or z['type'] in (12,22)]
        result=fire(targets)
        if result:return result
    cold_pogos=[z for z in live if z['type']==18 and z['x']<700 and z['chill_countdown']<=35 and underserved(z)]
    if cold_pogos and bank(s,14) and not pending_ice and (amount(s,14)>=2 or any(risk(z)<400 and z['row'] not in mowers for z in cold_pogos)):
        result=cast(14,rows)
        if result:return result
    freezable=[z for z in live if z['type'] not in (3,12,18,22) and z['freeze_countdown']<=35 and z['butter_countdown']<=35 and (z['x']<450 or z['type'] in (23,32) and z['x']<650 or abs(z.get('vx',0))>.6 and z['x']<650)]
    if freezable and bank(s,14) and not pending_ice:
        urgent=any(z['row'] not in mowers and risk(z)<400 for z in freezable)
        if urgent or amount(s,14)>=2 and (len(freezable)>=2 or any(z['type'] in (23,32) for z in freezable)):
            result=cast(14,rows)
            if result:return result
    heavy=[z for z in live if z['type'] in (23,32) and z['hp']>1800 and z['x']<550 or z['type'] in (12,22) and z['hp']>300 and z['x']<650 or z['x']<350 and z['row'] not in mowers and underserved(z)]
    if heavy and bank(s,20) and amount(s,20)>=2:
        result=fire(heavy)
        if result:return result
    head=bool(boss and 87<=boss['phase']<=89)
    if head and boss['freeze_countdown']<=35:
        if bank(s,20) and amount(s,20)>=2 and not pending_fire:
            preferred=sorted(rows,key=lambda r:-sum(z['hp']+z['helmet_hp'] for z in live if z['row']==r))
            result=cast(20,preferred)
            if result:return result
        if bank(s,14) and amount(s,14)>=2 and not pending_ice and not pending_fire and amount(s,20)<2:
            result=cast(14,rows)
            if result:return result
    dps={32:26.7,34:10,39:32}
    power=lambda r:sum(dps.get(p['type'],0) for p in plants if p['row']==r)
    row_order=sorted(rows,key=lambda r:(power(r),min((risk(z) for z in live if z['row']==r),default=99999)))
    for k in (39,32,34):
        if not bank(s,k):continue
        if k==34 and all(any(p['type']==34 and p['row']==r for p in plants) for r in rows) and sum(c['occupied'] for c in s['cards'])<9:continue
        for r in row_order:
            # Diversify RV (columns1..5) and stomp (6+) risks.
            for c in (1,5,6,2,7,3):
                if inner(s,r,c):continue
                if pot(s,r,c):
                    result=place(s,k,r,c)
                    if result:return result
                elif bank(s,33) and amount(s,33)>=2:
                    ready=place(s,33,r,c)
                    if ready:return place(ready,k,r,c) or ready
        # Use a spare weak kernel's pot when all firing positions are occupied.
        if k==39:
            choices=[p for p in plants if p['type']==34 and sum(q['row']==p['row'] and q['type'] in dps for q in plants)>=2]
            if choices and s['status']['interaction']['shovel']['available']:
                p=min(choices,key=lambda p:power(p['row']))
                ready=tool('shovel',plant_id=p['id'],row=p['row'],col=p['col'],expected_board_epoch=s['board_epoch'])['state']
                return place(ready,39,p['row'],p['col']) or ready
    # Hold surplus pots rather than repeatedly planting exposed empty bases.
    # If the bank is blocked, open one slot while retaining emergency reserves.
    if bank(s,33) and sum(c['occupied'] for c in s['cards'])>=9 and amount(s,33)>=4:
        for r in row_order:
            for c in (4,1,5,6,2,7,3):
                if not pot(s,r,c) and not inner(s,r,c):
                    result=place(s,33,r,c)
                    if result:return result
    return s


def whack_turn(s):
    targets=sorted((z for z in s['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3)),key=lambda z:z['x'])
    if targets:
        z=targets[0]
        tool('click_board',x=round(max(5,min(790,z['x']+55))),y=round(max(90,min(550,z['y']+75))),expected_board_epoch=s['board_epoch'])
        record('hammer',zombie=z['id'],armor=z['helmet_hp'])

def column_turn(state):
    def active(s):return [p for p in s['plants'] if not p.get('squished')]
    def bank(s,kind):return next((c for c in s['cards'] if c['occupied'] and c['type']==kind),None)
    def layers(s,row,col):return [p for p in active(s) if p['row']==row and p['col']==col]
    def pot(s,row,col):return any(p['type']==33 for p in layers(s,row,col))
    def clear(s,row,col):return not any(p['type'] not in (33,30) for p in layers(s,row,col))
    def place(kind,col,s=state):
        card=bank(s,kind)
        if not card:return None
        candidates=[]
        for row in range(1,6):
            here=layers(s,row,col)
            if kind==33:
                if pot(s,row,col) or not clear(s,row,col):continue
            elif not pot(s,row,col):continue
            elif kind==30:
                shell=next((p for p in here if p['type']==30),None)
                if shell and shell['hp']>=shell['max_hp']*2/3:continue
            elif kind==35:
                if not any(p['type']==31 and p['sleeping'] for p in here):continue
            elif not clear(s,row,col):continue
            candidates.append(row)
        if kind==30:candidates.sort(key=lambda row:min((p['hp'] for p in layers(s,row,col) if p['type']==30),default=-1))
        for row in candidates:
            if not tool('can_place',card_slot=card['slot'],row=row,col=col,expected_board_epoch=s['board_epoch'])['allowed']:continue
            after=tool('place_plant',card_slot=card['slot'],row=row,col=col,expected_board_epoch=s['board_epoch'],expected_cards_revision=s['cards_revision'])
            record('column_action',type=kind,row=row,col=col,plants_added=len(active(after))-len(active(s)))
            return after
        return None
    live=[z for z in state['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and not z.get('hypnotized')]
    giants=[z for z in live if z['type'] in (23,32)]
    closest=min((z['x'] for z in live),default=1000)
    urgent=closest<400 or any(z['x']<650 for z in giants) or len(giants)>=3
    if bank(state,20) and live and (urgent or sum(c['occupied'] and c['type']==20 for c in state['cards'])>=3 and len(live)>=12):
        options=[]
        for col in (3,5,9):
            usable=[row for row in range(1,6) if pot(state,row,col) and clear(state,row,col)]
            options.append((len(usable),-abs(col-3),col))
        _,_,col=max(options)
        ready=state
        if bank(ready,33) and all(clear(ready,row,col) for row in range(1,6)) and not all(pot(ready,row,col) for row in range(1,6)):
            ready=place(33,col,ready) or ready
        result=place(20,col,ready)
        if result:return result
        if ready is not state:return ready
    if bank(state,39):
        for col in (1,2,4):
            result=place(39,col)
            if result:return result
    # Use the fixed opening cards before the first flag.
    for kind,cols in ((4,(8,)),(23,(7,)),(31,(6,)),(35,(6,))):
        if bank(state,kind):
            for col in cols:
                result=place(kind,col)
                if result:return result
    # A naked front pot is eaten immediately; build its shell in the same turn.
    if bank(state,33) and bank(state,30) and not giants and all(clear(state,row,9) for row in range(1,6)):
        ready=state
        if not all(pot(ready,row,9) for row in range(1,6)):ready=place(33,9,ready) or ready
        result=place(30,9,ready)
        if result:return result
        if ready is not state:return ready
    if bank(state,30):
        cols=(1,2,4,3,7,6,8) if any(z['type']==24 and z['x']<450 for z in live) else (7,1,2,4,6,3,8)
        for col in cols:
            if not any(p['col']==col and p['type'] in (39,23,31,6) for p in active(state)) and col!=3:continue
            result=place(30,col)
            if result:return result
    if bank(state,17) and live and (urgent or len(live)>=6 or sum(c['occupied'] and c['type']==17 for c in state['cards'])>=2):
        for col in (5,8):
            result=place(17,col)
            if result:return result
    if bank(state,6):
        for col in (8,7,6):
            result=place(6,col)
            if result:return result
        if bank(state,33):
            for col in (8,6):
                if all(clear(state,row,col) for row in range(1,6)) and not all(pot(state,row,col) for row in range(1,6)):
                    ready=place(33,col)
                    if ready:return place(6,col,ready) or ready
    if bank(state,33):
        for col in (1,2,3,4,5):
            result=place(33,col)
            if result:return result
    # Keep a few unwanted pots in the tray to reduce their native draw weight,
    # but prevent a full tray from stopping useful cards from arriving.
    if bank(state,33) and sum(c['occupied'] for c in state['cards'])>=9:
        result=place(33,9)
        if result:return result
        empty_pot=next((p for p in active(state) if p['type']==33 and p['col']==9 and len(layers(state,p['row'],9))==1),None)
        if empty_pot:
            ready=tool('shovel',plant_id=empty_pot['id'],row=empty_pot['row'],col=9,expected_board_epoch=state['board_epoch'])['state']
            return place(33,9,ready) or ready
    return state

def conveyor_turn(state):
    if state['mode']==35:return boss_turn(state)
    if state['mode']==27:return column_turn(state)
    plants=state['plants']
    zombies=[z for z in state['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and not z.get('hypnotized',False) and z['x']<850]
    rows=list(range(1,state['terrain']['playable_rows']+1))
    if state['status']['interaction']['bowling'] and not zombies:return state
    def count(row,types):
        return sum(p['row']==row and p['type'] in types for p in plants)
    cells={}
    for plant in plants:cells.setdefault((plant['row'],plant['col']),[]).append(plant)
    roof=state['background_type'] in (4,5)
    pool=state['background_type'] in (2,3)
    def plausible(kind,row,col):
        layers=cells.get((row,col),[])
        kinds={p['type'] for p in layers}
        water=pool and row in (3,4)
        if state['status']['interaction']['bowling']:return True
        if kind==33:return roof and 33 not in kinds
        if kind==16:return water and not kinds
        if roof and 33 not in kinds:return False
        if water and kind not in (19,24) and 16 not in kinds:return False
        if kind==30:return 30 not in kinds
        if kind==35:return any(p.get('sleeping') for p in layers)
        upgrades={40:7,41:1,42:10,43:16,44:39,45:31,46:21}
        if kind in upgrades:return upgrades[kind] in kinds
        return not any(k not in (16,33,30) for k in kinds)
    attack_types=(0,5,6,7,8,10,13,18,26,28,29,32,34,39)
    rows.sort(key=lambda r:(count(r,attack_types),-sum(z['row']==r for z in zombies)))
    boss_level=state['mode']==35 or state['mode']==0 and state['level']==50
    boss=next((z for z in state['zombies'] if z['type']==25 and z['hp']>0),None)
    ball=bool(boss and boss.get('ball_active'))
    head=bool(boss and 87<=boss['phase']<=89)
    instant_counts={kind:sum(c['occupied'] and c['type']==kind for c in state['cards']) for kind in (14,20)}
    mower_rows={m['row'] for m in state['mowers']}
    pending_ice=any(p['type']==14 for p in plants)
    pending_fire_rows={p['row'] for p in plants if p['type']==20}
    boss_urgent=sorted([z for z in zombies if z['type']!=25 and (z['x']<(400 if z['row'] not in mower_rows else 280) or z['type'] in (3,7,18) and z['x']<750 or z['type'] in (23,32) and z['x']<650 or abs(z.get('vx',0))>.6 and z['x']<750)],key=lambda z:(z['row'] in mower_rows,z['x']))
    counter_kind=14 if ball and boss.get('ball_is_fire') else 20
    def card_priority(c):
        if not boss_level:return 1
        if ball and c['type']==counter_kind:return 0
        if c['type'] in (14,20) and (boss_urgent or head):return 1
        if c['type']==33:return 2
        return 3
    ordered_cards=sorted(state['cards'],key=card_priority)
    invisi_emergency=state['mode']==21 and any(z['type']==14 and z['x']<650 or z['x']<350 for z in zombies)
    if invisi_emergency:ordered_cards=sorted(ordered_cards,key=lambda c:c['type']!=14)
    for card in ordered_cards:
        if not card['occupied']:continue
        kind=card['type']
        selected_rows=rows
        cols=(1,2,3,4,6,7,8)
        if kind==6 and state['mode']!=27 and state['status']['interaction']['shovel']['available']:
            tired=[p for p in plants if p['type']==6 and p['state']==13 and any(z['row']==p['row'] and z['type']!=20 and p['x']-40<z['x']<p['x']+190 for z in zombies)]
            if tired:
                target=min(tired,key=lambda p:p['col'])
                after=tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])['state']
                fresh=next(c for c in after['cards'] if c['occupied'] and c['type']==6)
                tool('place_plant',card_slot=fresh['slot'],row=target['row'],col=target['col'],expected_board_epoch=after['board_epoch'],expected_cards_revision=after['cards_revision'])
                record('conveyor_chomper_refreshed',row=target['row'],col=target['col'])
                return
        if state['level']==45 and state['mode']==0 and kind==30:
            targets=[p for p in plants if p['type']==6 and not any(q['type']==30 and q['row']==p['row'] and q['col']==p['col'] for q in plants)]
            for target in sorted(targets,key=lambda p:-p['col']):
                if tool('can_place',card_slot=card['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])['allowed']:
                    after=tool('place_plant',card_slot=card['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'],expected_cards_revision=state['cards_revision'])
                    record('conveyor_chomper_wrapped',row=target['row'],col=target['col'])
                    return after
            continue
        if state['status']['interaction']['bowling']:
            def impact_time(z):return max(0,(z['x']-55)/max(.1,abs(z.get('vx',.3))))+(400 if z['row'] in mower_rows else 0)
            nearest=min(zombies,key=impact_time,default=None)
            def urgency(r):return min((impact_time(z) for z in zombies if z['row']==r),default=100000)
            def blast_score(r):
                x=min((z['x'] for z in zombies if z['row']==r),default=2000)
                return sum(1+z['helmet_hp']/900+z['shield_hp']/400 for z in zombies if abs(z['row']-r)<=1 and abs(z['x']-x)<110)
            if kind==50 and nearest and impact_time(nearest)>600:
                def line_score(r):return sum(z['hp']+z['helmet_hp']+z['shield_hp'] for z in zombies if z['row']==r)
                selected_rows=sorted(rows,key=lambda r:(-line_score(r),urgency(r)))
                if line_score(selected_rows[0])<1000:continue
            elif kind==49 and nearest and impact_time(nearest)>600:
                selected_rows=sorted(rows,key=lambda r:-blast_score(r))
                if blast_score(selected_rows[0])<2:continue
            else:selected_rows=sorted(rows,key=lambda r:(urgency(r),-blast_score(r)))
            cols=(1,2,3) if nearest and nearest['x']<240 else (3,2,1)
        elif state['mode']==27:
            if kind==4:cols=(8,7,6)
            elif kind==23:cols=(7,)
            elif kind==39:cols=(1,2,3,4)
            elif kind==31:cols=(6,)
            elif kind==35:cols=(6,)
            elif kind==6:cols=(8,7,6)
            elif kind==33:cols=(9,5,1,2,3,4,6,7,8)
            elif kind==30:
                cols=tuple(c for c in (1,2,3,4,7,6,8,5,9) if any(p['col']==c and p['type'] in (39,23,31,6) for p in plants))
            elif kind==20:
                if not zombies:continue
                giants=sum(z['type'] in (23,32) for z in zombies)
                if giants<5 and min(z['x'] for z in zombies)>450:continue
                cols=(9,5)
                cols=tuple(c for c in cols if all(any(p['row']==r and p['col']==c and p['type']==33 for p in plants) and not any(p['row']==r and p['col']==c and p['type'] not in (33,30) for p in plants) for r in rows))
            elif kind==17:
                if not any(z['type'] in (23,32) and z['x']<700 or z['x']<450 for z in zombies):continue
                cols=(5,8,7,6)
        elif boss_level and kind in (14,20):
            urgent=[z for z in boss_urgent if z['row'] not in pending_fire_rows]
            if kind==14:
                if pending_ice:continue
                counter=ball and boss.get('ball_is_fire')
                spare=head and not ball and boss['freeze_countdown']<=30 and instant_counts[14]>=2 and instant_counts[20]<2 and not pending_fire_rows
                freezable=[z for z in urgent if z['type'] not in (12,22) and (z['type']!=18 or z['chill_countdown']<=30)]
                emergency=any(z['freeze_countdown']<=30 and z['butter_countdown']<=30 for z in freezable) and (instant_counts[14]>=2 or any(z['row'] not in mower_rows and z['x']<350 for z in freezable))
                if not counter and not spare and not emergency:continue
            else:
                counter=ball and not boss.get('ball_is_fire')
                if counter:
                    if boss['ball_row'] in pending_fire_rows:continue
                    selected_rows=[boss['ball_row']]
                elif urgent:
                    must=[z for z in urgent if z['type']==18 or instant_counts[20]>=2 or z['x']<180 and z['row'] not in mower_rows]
                    if not must:continue
                    selected_rows=list(dict.fromkeys(z['row'] for z in sorted(must,key=lambda z:(z['type']!=18,z['x']))))
                elif head and not ball and boss['freeze_countdown']<=30 and instant_counts[20]>=2 and not pending_fire_rows:pass
                else:continue
            cols=(4,5,3,2,1,6,7,8,9)
        elif boss_level and kind==33:
            cols=(4,1,5,2,3,6,7)
            priorities=([boss['ball_row']] if ball else [])+[z['row'] for z in boss_urgent]
            selected_rows=list(dict.fromkeys(priorities+rows))
        elif boss_level and kind in (32,34,39):
            cols=(1,5,2,3,6,7,4)
            if kind==39:selected_rows=sorted(rows,key=lambda r:(count(r,(39,)),count(r,attack_types)))
        elif state['mode']==21 and kind==14:
            ice_count=sum(c['occupied'] and c['type']==14 for c in state['cards'])
            if not invisi_emergency and ice_count<=1:continue
            if not zombies:continue
            selected_rows=[1,2,5,6]
            cols=(9,8,7,6,4,3,2,1)
        elif state['mode']==21 and kind==17:
            targets=sorted(zombies,key=lambda z:(z['type'] not in (14,12,4,7),z['x']))
            if not targets:continue
            target=targets[0]
            if target['x']>600 and sum(c['occupied'] and c['type']==17 for c in state['cards'])<=1:continue
            selected_rows=[target['row']]
            col=max(1,min(9,int((target['x']-40)/80)+1))
            cols=tuple(dict.fromkeys((col,max(1,col-1),5,4,3,2,1)))
        elif kind==27:
            if not any(z['type']==16 for z in zombies):continue
            selected_rows=[r for r in rows if state['background_type'] not in (2,3) or r not in (3,4)]
            cols=(9,8,7,6,5,4,3,2,1)
        elif kind==26:
            selected_rows=sorted(rows,key=lambda r:(not any(z['type']==16 and z['row']==r for z in zombies),count(r,(26,)),count(r,attack_types)))
            cols=(2,1,3,4,6,7,8)
        elif kind==24:
            selected_rows=sorted([r for r in rows if r in (3,4)],key=lambda r:count(r,(24,)))
            cols=(6,7,8,4,3,2,1,9)
        elif kind==6:
            cols=(4,3,2,1,6,7,8) if state['mode']==27 else (4,3,5,2,1,6,7,8)
        elif kind==16:
            selected_rows=[r for r in rows if r in (3,4)]
            if state['mode']==21:
                selected_rows.sort(key=lambda r:count(r,(16,)))
                cols=(5,1,2,3,4,6,7,8)
            else:cols=(1,2,3,4,5,6,7,8)
        elif kind==21:
            selected_rows=[r for r in rows if r not in (3,4) or state['background_type'] not in (2,3)]
            cols=(8,7,6,9)
        elif kind==19:
            selected_rows=[r for r in rows if r in (3,4)]
            cols=(7,6,8,9)
        elif kind==33:
            cols=(2,3,1,4,5,6,7,8)
        elif kind==22:
            selected_rows=sorted(rows,key=lambda r:count(r,(22,)))
            cols=(4,3,6,7)
        elif kind in (3,23,30):
            worn=next((p for p in plants if p['type']==kind and p['hp']<p['max_hp']/3),None)
            if worn and state['status']['interaction']['shovel']['available']:
                cleared=tool('shovel',plant_id=worn['id'],row=worn['row'],col=worn['col'],expected_board_epoch=state['board_epoch'])['state']
                after=tool('place_plant',card_slot=card['slot'],row=worn['row'],col=worn['col'],expected_board_epoch=cleared['board_epoch'],expected_cards_revision=cleared['cards_revision'])
                record('conveyor_barrier_replaced',type=kind,row=worn['row'],col=worn['col'])
                return after
            selected_rows=sorted(rows,key=lambda r:count(r,(3,23,30)))
            cols=(5,6,7,4,8)
            if state['status']['interaction']['bowling']:
                selected_rows=sorted(rows,key=lambda r:-sum(z['row']==r for z in zombies))
                cols=(1,2,3)
        elif kind in (2,14,15,17,19,20,49):
            threats=sorted(zombies,key=lambda z:z['x'])
            if not threats:continue
            selected_rows=list(dict.fromkeys(z['row'] for z in threats))
            if kind in (2,14,15):
                selected_rows=list(dict.fromkeys(r for z in threats for r in (z['row'],z['row']-1,z['row']+1) if r in rows))
            target=max(1,min(9,int((threats[0]['x']-40)/80)+1))
            cols=tuple(dict.fromkeys((target,max(1,target-1),min(9,target+1),4,5)))
        if boss_level and kind in (14,20):
            legal=any(plausible(kind,r,c) for r in selected_rows for c in cols)
            if not legal and state['status']['interaction']['shovel']['available']:
                expendable=[p for p in plants if p['type'] in (32,34,39) and p['row'] in selected_rows]
                if expendable:
                    target=min(expendable,key=lambda p:(selected_rows.index(p['row']),p['type']!=34,p['type']==39,-p['col']))
                    cleared=tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])['state']
                    fresh=next(c for c in cleared['cards'] if c['occupied'] and c['type']==kind)
                    after=tool('place_plant',card_slot=fresh['slot'],row=target['row'],col=target['col'],expected_board_epoch=cleared['board_epoch'],expected_cards_revision=cleared['cards_revision'])
                    record('boss_emergency_tile_freed',removed=target['type'],type=kind,row=target['row'],col=target['col'])
                    return after
        for row in selected_rows:
            for col in cols:
                if boss_level and kind in (32,34,39) and col==4 and count(row,attack_types)>=2:continue
                if boss_level and kind in (32,34,39) and col==3 and not any(p['row']==row and p['col']==4 and p['type']==33 for p in plants):continue
                if not plausible(kind,row,col):
                    perf_stats['filtered']+=1
                    continue
                allowed=tool('can_place',card_slot=card['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                if not allowed['allowed']:continue
                after=tool('place_plant',card_slot=card['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'],expected_cards_revision=state['cards_revision'])
                record('conveyor_plant',type=kind,row=row,col=col)
                if state['status']['interaction']['bowling']:
                    record('bowling_decision',type=kind,row=row,target_updates=round(urgency(row)),blast_score=round(blast_score(row),2))
                return after
    return state

def match_turn(state):
    if state['status'].get('challenge_state',0) in (1,2):return
    board={(p['row'],p['col']):p['type'] for p in state['plants'] if 1<=p['row']<=5 and 1<=p['col']<=8}
    def score(grid):
        matched=set()
        for (r,c),kind in grid.items():
            for dr,dc in ((1,0),(0,1)):
                chain=[]
                rr,cc=r,c
                while grid.get((rr,cc))==kind:
                    chain.append((rr,cc));rr+=dr;cc+=dc
                if len(chain)>=3:matched.update(chain)
        return len(matched)
    moves=[]
    if state['mode']==20:
        for r,c in board:
            for dr,dc in ((1,0),(0,1)):
                other=(r+dr,c+dc)
                if other not in board:continue
                swapped=dict(board);swapped[r,c],swapped[other]=swapped[other],swapped[r,c]
                value=score(swapped)
                if value:moves.append((value,(r,c),other))
        if moves:
            value,a,b=max(moves)
            tool('drag_board',from_x=80+80*(a[1]-1),from_y=130+100*(a[0]-1),to_x=80+80*(b[1]-1),to_y=130+100*(b[0]-1),expected_board_epoch=state['board_epoch'])
            record('match_swapped',from_cell=a,to_cell=b,matched=value,score=state['status'].get('challenge_score'))
    else:
        for r in range(1,5):
            for c in range(1,8):
                cells=((r,c),(r,c+1),(r+1,c+1),(r+1,c))
                if any(cell not in board for cell in cells):continue
                rotated=dict(board)
                for i,cell in enumerate(cells):rotated[cells[(i+1)%4]]=board[cell]
                value=score(rotated)
                if value:moves.append((value,r,c))
        if moves:
            value,r,c=max(moves)
            tool('click_board',x=120+80*(c-1),y=180+100*(r-1),expected_board_epoch=state['board_epoch'])
            record('match_rotated',row=r,col=c,matched=value,score=state['status'].get('challenge_score'))

def last_puzzle_turn(state):
    plants=state['plants']
    units=[z for z in state['zombies'] if z['hp']>0]
    brains={g['row'] for g in state['grid_items'] if g['type']==12 and g['state']==0}
    cards={c['type']:c for c in state['cards'] if c['ready'] and c['base_cost'] is not None and c['base_cost']<=state['sun']['stored']}
    def deploy(kind,row,col=7):
        if kind not in cards:return False
        after=tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
        old={z['id'] for z in state['zombies']}
        created=[(z['type'],z['hp'],z['phase'],round(z['x'])) for z in after.get('zombies',[]) if z['id'] not in old]
        record('last_puzzle_deployed',type=kind,row=row,col=col,sun=state['sun']['stored'],created=created)
        return True
    def alive(row,kind=None):return any(z['row']==row and (kind is None or z['type']==kind) for z in units)
    def plant(kind,row=None):return next((p for p in plants if p['type']==kind and (row is None or p['row']==row)),None)
    bungee=any(z['type']==20 for z in units)
    def fund():
        if bungee:return
        if any(z['type']!=20 and any(p['type']==1 and p['row']==z['row'] for p in plants) for z in units):return
        flowers=[p for p in plants if p['type']==1 and p['row'] in (1,2) and p['hp']>=200 and not any(q['row']==p['row'] and q['type'] in (6,17) and abs(q['col']-p['col'])<=2 for q in plants)]
        if flowers and 66 in cards:
            target=min(flowers,key=lambda p:(p['row']!=1,p['col']))
            deploy(66,target['row'],target['col'])
            return
        for row in (1,3,4,5):
            lane=[p for p in plants if p['row']==row]
            if lane and not alive(row) and max(lane,key=lambda p:p['col'])['type']==1:
                deploy(74,row)
                return
    if bungee:return
    magnet=plant(31)
    if magnet:
        if state['sun']['stored']<375:fund()
        else:deploy(66,magnet['row'],magnet['col'])
        return
    star=plant(29)
    if star:
        if not deploy(66,star['row'],star['col']):fund()
        return
    if any(p['row']==4 for p in plants) and not alive(4):
        if not deploy(65,4):fund()
        return
    split=plant(28,2)
    if split:
        if not deploy(66,2,split['col']):fund()
        return
    if any(p['row']==2 for p in plants) and not alive(2):
        if not deploy(65,2):fund()
        return
    if plant(18,2):return
    for row in (3,1):
        if row in brains:
            if not alive(row):deploy(74,row)
            return
    split=plant(28,5)
    if split:
        if not deploy(66,5,split['col']):fund()
        return
    if 5 in brains and any(p['row']==5 for p in plants):
        if not alive(5):
            if not deploy(65,5):fund()
        return
    for row in (2,4,5):
        if row in brains and not any(p['row']==row for p in plants) and not alive(row,24):
            deploy(74,row)
            return

def izombie_turn(state):
    if state['mode']==69:return last_puzzle_turn(state)
    brains=[g for g in state['grid_items'] if g['type']==12 and g['state']==0]
    active=[z for z in state['zombies'] if z['hp']>0 and z['x']>-160]
    rows=[g['row'] for g in brains if not any(z['row']==g['row'] and (z['type']!=17 or any(p['row']==g['row'] for p in state['plants'])) for z in active)]
    cards={c['type']:c for c in state['cards'] if c['ready'] and c['base_cost'] is not None and c['base_cost']<=state['sun']['stored']}
    if not cards:return
    plants=state['plants']
    magnets=[p for p in plants if p['type']==31 and not any(q['type']==37 and abs(q['row']-p['row'])<=1 and abs(q['col']-p['col'])<=1 for q in plants)]
    if magnets and any(z['type']==20 for z in active):return
    if magnets and 66 in cards and state['sun']['stored']>=175:
        target=magnets[0]
        tool('place_plant',card_slot=cards[66]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
        record('magnet_removed_by_bungee',row=target['row'],col=target['col'])
        return
    if magnets and state['sun']['stored']<175:
        if any(any(p['type']==1 and p['row']==z['row'] for p in plants) for z in active):return
        farms=[]
        for row in rows:
            lane=[p for p in plants if p['row']==row]
            if lane and max(lane,key=lambda p:p['col'])['type']==1:farms.append(row)
        if farms and 60 in cards:
            row=max(farms,key=lambda r:sum(p['row']==r and p['type']==1 for p in plants))
            col=5 if state['mode']<=65 else 6 if state['mode']<=68 or state['mode']==70 else 7
            tool('place_plant',card_slot=cards[60]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
            record('izombie_sunflower_farm',row=row,sun=state['sun']['stored'])
            return
    if 72 in cards and not any(z['type']==8 for z in active):
        targets=[]
        for row in (2,3,4):
            if not any(g['row']==row for g in brains):continue
            lane=[p for p in plants if p['row']==row]
            if any(p['type'] in (12,17,36) for p in lane):continue
            area=[p for p in plants if abs(p['row']-row)<=1]
            gain=sum(25*(p['hp']//40+1) for p in area if p['type']==1)
            hazards=sum(p['type'] in (4,6,17) for p in area)
            danger=sum(p['type'] in (0,5,7,10,18,26,28,29,32,34,39) for p in lane)
            if gain+100*hazards>=700 and danger<=1:targets.append((gain+100*hazards-150*danger,row))
        if targets:
            _,row=max(targets)
            col=5 if state['mode']<=65 else 6 if state['mode']<=68 or state['mode']==70 else 7
            tool('place_plant',card_slot=cards[72]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
            record('dancer_multirow_attack',row=row,sun=state['sun']['stored'])
            return
    if not rows:return
    dps={0:13.3,5:13.3,7:26.7,8:13.3,10:13.3,13:13.3,18:13.3,21:20,26:13.3,28:13.3,29:13.3,32:13.3,34:8.3,39:26.7,40:53.3,43:26.7,44:26.7}
    health={60:270,61:640,62:500,63:1370,64:1000,65:370,67:1670,69:1370,73:3000,74:70}
    choices=[]
    bungee_targets={}
    spawn_col=5 if state['mode']<=65 else 6 if state['mode']<=68 or state['mode']==70 else 7
    for row in rows:
        lane=[p for p in plants if p['row']==row]
        shooters=[p for p in plants if p['type'] in dps and (p['row']==row or p['type']==18 and abs(p['row']-row)==1)]
        hazards=[p for p in lane if p['type'] in (4,6,12,17)]
        gain=sum(25*(p['hp']//40+1) for p in lane if p['type']==1)
        if lane and max(lane,key=lambda p:p['col'])['type']==36:
            if 62 in cards:
                choices.append((cards[62]['base_cost']-gain-400,cards[62]['base_cost'],row,62))
            elif 73 in cards:
                choices.append((cards[73]['base_cost']-gain-300,cards[73]['base_cost'],row,73))
            continue
        if 65 in cards and shooters and not any(p['type'] in (28,29) or p['type'] in (4,6,17) and p['col']<=2 for p in lane) and not any(p['type']==31 and abs(p['row']-row)<=2 or p['type']==29 and abs(p['row']-row)<=1 for p in plants):
            choices.append((cards[65]['base_cost']-gain-50,cards[65]['base_cost'],row,65))
        if 68 in cards and not any(p['type']==26 for p in lane) and not any(p['type'] in (27,43) for p in plants):
            choices.append((cards[68]['base_cost']+100,cards[68]['base_cost'],row,68))
        for kind,card in cards.items():
            if kind not in health:continue
            if kind in (64,69) and any(p['type'] in (10,21) for p in lane):continue
            damage=0
            speed=3.9 if kind==74 else 2.9 if kind==67 else 3.45 if kind==64 else 1
            for shooter in shooters:
                climbing={g['col'] for g in state['grid_items'] if g['type']==3 and g['row']==row}
                vault=max(lane,key=lambda p:p['col']) if kind==62 and lane else None
                if vault and vault['type']==23:vault=None
                chewing=sum(p['hp']/100 for p in lane if p['col']>=shooter['col'] and p is not vault and not (p['type'] in (3,23) and (kind==64 or p['col'] in climbing)))
                walking=3.5*max(0,spawn_col-shooter['col'])/speed
                if vault:walking=3.5*(max(0,spawn_col-vault['col'])/2.9+max(0,vault['col']-shooter['col']-1))
                seconds=chewing+walking
                if shooter['type']==21:seconds=3.5/speed if kind!=62 else 3.5
                if any(p['type'] in (5,44) for p in lane):seconds*=1.7
                damage+=dps[shooter['type']]*seconds
            effective=health[kind]-(20 if kind==74 else 90)
            if kind in (61,63,64,67,69) and any(p['type']==31 and abs(p['row']-row)<=2 for p in plants):effective=180
            safe_hazards=not hazards or kind==73 and sum(p['type'] in (4,17) for p in hazards)<=1 or kind==62 and len(hazards)==1 and max(lane,key=lambda p:p['col']) in hazards
            if effective>damage and safe_hazards:
                gain=sum(25*(p['hp']//40+1) for p in lane if p['type']==1)
                choices.append((card['base_cost']-gain,card['base_cost'],row,kind))
        if hazards:
            first=max(p['col'] for p in hazards)
            bait=None
            for candidate in (74,60,61,62,63,67):
                if candidate not in cards:continue
                speed=3.9 if candidate==74 else 2.9 if candidate==67 else 1
                seconds=3.5*max(0,spawn_col-first)/speed+sum(p['hp']/100 for p in lane if p['col']>first)
                if any(p['type'] in (5,44) for p in lane):seconds*=1.7
                before=sum(dps[p['type']] for p in shooters)*seconds
                hp=health[candidate]-(20 if candidate==74 else 90)
                if candidate in (61,63,67) and any(p['type']==31 and abs(p['row']-row)<=2 for p in plants):hp=180
                if before<hp:
                    bait=candidate
                    break
            if bait is not None:choices.append((cards[bait]['base_cost']+100,cards[bait]['base_cost'],row,bait))
    if 66 in cards and not any(z['type']==20 for z in active):
        for row in range(1,6):
            if any(z['row']==row for z in active):continue
            targets=[]
            for plant in plants:
                if plant['row']!=row:continue
                if any(q['type']==37 and abs(q['row']-row)<=1 and abs(q['col']-plant['col'])<=1 for q in plants):continue
                if any(q['row']==row and q['type'] in (6,17) and abs(q['col']-plant['col'])<=2 for q in plants):continue
                if plant['type']==1 and plant['hp']>=200 and (state['sun']['stored']<250 or not choices or min(choices)[0]>=0):
                    targets.append((125-25*(plant['hp']//40+1),plant['col']))
                if plant['type']==18 and state['sun']['stored']>=300:
                    targets.append((125-100*sum(abs(g['row']-row)<=1 for g in brains),plant['col']))
                if plant['type'] in (28,29) and state['sun']['stored']>=300:
                    threats=sum(p['row']==row and p['type'] in dps for p in plants)
                    blockers=[p for p in plants if p['row']==row and p is not plant and (p['type'] in (28,29) or p['type'] in (4,6,17) and p['col']<=2)]
                    if threats>=3 and not blockers:targets.append((125-60*threats,plant['col']))
            if targets:
                score,col=min(targets)
                bungee_targets[row]=col
                choices.append((score,125,row,66))
    if not choices:
        if active:return
        for row in rows:
            available=[k for k in (67,63,61,60,74) if k in cards]
            if available:
                kind=max(available,key=lambda k:health[k]/cards[k]['base_cost'])
                choices.append((999-sum(25*(p['hp']//40+1) for p in plants if p['row']==row and p['type']==1),cards[kind]['base_cost'],row,kind))
    if not choices:return
    _,_,row,kind=min(choices)
    col=5 if state['mode']<=65 else 6 if state['mode']<=68 or state['mode']==70 else 7
    if kind==66:col=bungee_targets[row]
    tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
    record('izombie_deployed',type=kind,row=row,col=col,sun=state['sun']['stored'])

STAR_TARGETS={(1,4),(2,4),(2,5),(3,2),(3,3),(3,4),(3,5),(3,6),(3,7),(4,4),(4,5),(4,6),(5,4),(5,7)}

def seeing_stars_turn(state):
    plants=state['plants']
    live=sorted((z for z in state['zombies'] if z['hp']>0 and z['phase'] not in (1,2,3)),key=lambda z:z['x'])
    cards={c['type']:c for c in state['cards'] if c['ready'] and c['base_cost'] is not None and c['base_cost']<=state['sun']['stored']}
    occupied={(p['row'],p['col']):p for p in plants}
    def deploy(kind,row,col):
        tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
        record('seeing_stars_plant',type=kind,row=row,col=col,completed=sum(p['type']==29 and (p['row'],p['col']) in STAR_TARGETS for p in plants))
    for kind in (2,17):
        if kind not in cards:continue
        enemy=next((z for z in live if z['x']<(330 if kind==17 else 260)),None)
        if enemy:
            col=max(1,min(9,int((enemy['x']-40)/80)+1))
            cells=[(r,c) for r in range(max(1,enemy['row']-int(kind==2)),min(5,enemy['row']+int(kind==2))+1) for c in (col,max(1,col-1),min(9,col+1)) if (r,c) not in STAR_TARGETS and (r,c) not in occupied]
            if cells:
                row,col=min(cells,key=lambda q:abs(q[0]-enemy['row'])*100+abs(40+80*(q[1]-1)-enemy['x']))
                deploy(kind,row,col);return
    if 0 in cards:
        for enemy in live:
            if enemy['x']>700 or any(p['row']==enemy['row'] and p['type'] in (0,5) for p in plants):continue
            cell=next(((enemy['row'],c) for c in (3,2,1,6,8) if (enemy['row'],c) not in STAR_TARGETS and (enemy['row'],c) not in occupied),None)
            if cell:deploy(0,*cell);return
    economy=sum(p['type']==1 for p in plants)
    if 1 in cards and economy<8:
        cell=next(((r,c) for c in (1,2) for r in range(1,6) if (r,c) not in STAR_TARGETS and (r,c) not in occupied),None)
        if cell:deploy(1,*cell);return
    if 29 in cards and economy>=4:
        missing=[cell for cell in STAR_TARGETS if cell not in occupied]
        if missing:
            def order(cell):
                row,col=cell
                return (sum(p['type']==29 and p['row']==row for p in plants),min((z['x'] for z in live if z['row']==row),default=1000),abs(row-3),col)
            deploy(29,*min(missing,key=order));return
    if 3 in cards:
        for enemy in live:
            row=enemy['row']
            if any(p['type']==3 and p['row']==row for p in plants):continue
            cols=(8,7,6,5) if enemy['x']>600 else (max(1,min(9,int(enemy['x']/80)+1)),5,6,7,8)
            cell=next(((row,c) for c in cols if (row,c) not in STAR_TARGETS and (row,c) not in occupied),None)
            if cell:deploy(3,*cell);return

def slot_seed_turn(state):
    plants=state['plants']
    live=[z for z in state['zombies'] if z['hp']>0 and z['phase'] not in (1,2,3)]
    attackers=(0,5,7,18,26,28,29)
    occupied={(p['row'],p['col']) for p in plants}
    for coin in state['coins']:
        if coin['type']!=16 or coin['collecting']:continue
        kind=coin['seed_type']
        rows=list(range(1,6))
        def count(row,kinds):return sum(p['row']==row and p['type'] in kinds for p in plants)
        def nearest(row):return min((z['x'] for z in live if z['row']==row),default=1000)
        if kind==1:
            rows.sort(key=lambda r:(count(r,(1,)),-nearest(r)))
            cols=(1,2,3)
        elif kind in (3,23):
            rows.sort(key=lambda r:(count(r,(3,23)),nearest(r)))
            cols=(5,4,6,3,7)
        else:
            rows.sort(key=lambda r:(0 if nearest(r)<850 and count(r,attackers)==0 else 1 if nearest(r)<400 else 2 if count(r,attackers)==0 else 3,count(r,attackers),nearest(r)))
            cols=(3,4,2,1,6,7,8)
        for row in rows:
            for col in cols:
                if (row,col) in occupied:continue
                if not tool('use_seed_packet',coin_id=coin['id'],row=row,col=col,expected_board_epoch=state['board_epoch'],check_only=True)['allowed']:continue
                tool('use_seed_packet',coin_id=coin['id'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                record('slot_prize_planted',type=kind,row=row,col=col)
                return True
    return False

def aquarium_turn(state):
    fish=[z for z in state['zombies'] if z['type']==11 and z['hp']>0 and z['phase'] not in (1,2,3)]
    brains=[g for g in state['grid_items'] if g['type']==6]
    if state['sun']['stored']>=1000:
        card=next(c for c in state['cards'] if c['type']==59)
        tool('activate_card',card_slot=card['slot'],expected_board_epoch=state['board_epoch'])
        record('aquarium_trophy_bought');return
    for target in sorted(fish,key=lambda z:z['hp']):
        if target['hp']>140 or state['sun']['stored']<5 or len(brains)>=3:break
        x=max(85,min(715,round(target['x']+50)))
        y=max(95,min(425,round(target['y']+40)))
        if any((g['x']+15-x)**2+(g['y']+15-y)**2<100**2 for g in brains):continue
        tool('click_board',x=x,y=y,expected_board_epoch=state['board_epoch'])
        record('aquarium_fed',fish=target['id'],hp=target['hp'])
        return
    if len(fish)<5 and state['sun']['stored']>=160:
        card=next(c for c in state['cards'] if c['type']==58)
        after=tool('activate_card',card_slot=card['slot'],expected_board_epoch=state['board_epoch'])
        record('aquarium_fish_bought',count=len(after.get('zombies',[])),sun=after.get('sun',{}).get('stored'))

def vase_turn(state):
    epoch=state['board_epoch']
    plants=state['plants']
    zombies=[z for z in state['zombies'] if z['hp']>0 and not z.get('hypnotized',False) and z['x']<850]
    vases=[g for g in state['grid_items'] if g['type']==7]
    packets=[c for c in state['coins'] if c['type']==16 and not c['collecting']]
    if state['status'].get('challenge_state')==9:return
    if state['mode']==58:
        jack_pots=[v for v in vases if v['vase_type']==2 and v['zombie_type']==15]
        jacks=[z for z in zombies if z['type']==15]
        if jack_pots:
            target=max(jack_pots,key=lambda v:v['col'])
            tool('click_board',x=0,y=0,button='right',expected_board_epoch=epoch)
            tool('click_board',x=80+80*(target['col']-1),y=130+100*(target['row']-1),expected_board_epoch=epoch)
            record('jack_vase_opened_first',row=target['row'],col=target['col'])
            return
        if jacks:
            if any(z['type']!=15 and z['x']<220 for z in zombies):
                packets=[c for c in packets if c['seed_type'] in (17,23)]
            else:return

    def attackers(row):return sum(p['row']==row and p['type'] in (0,5,7,8,10,13,18,26,28,29,32,34,39,40,42,43,44,52) for p in plants)
    def pogo_need(row):
        if any(p['row']==row and p['type']==23 for p in plants):return 0
        return max(0,sum(v['row']==row and v.get('zombie_type')==18 for v in vases)+sum(z['row']==row and z['type']==18 for z in zombies)-sum(p['row']==row and p['type']==17 for p in plants))
    for coin in packets:
        kind=coin['seed_type']
        rows=list(range(1,state['terrain']['playable_rows']+1))
        rows.sort(key=lambda r:(attackers(r),-sum(v['row']==r for v in vases)))
        if state['mode']==19:
            rows.sort(key=lambda r:(attackers(r)>0,min((z['x'] for z in zombies if z['row']==r),default=1000),attackers(r)))
        cols=(1,2,3,4,5,6,7,8,9)
        if kind in (0,5,18):cols=(1,2,3)
        if kind==25:cols=(6,7,5,4,8,9,3)
        if kind in (28,52):cols=(9,8,7,6,5,4,3,2,1)
        if kind==8:cols=(2,1,3)
        if kind==21:
            cols=(7,6,5,8,4,3,9)
            rows.sort(key=lambda r:sum(p['type']==21 and p['row']==r for p in plants)/(2 if any(p['type'] in (3,23) and p['row']==r for p in plants) else 3))
        if kind==22:cols=(5,4,6,3,7,2,8,1,9)
        if kind==18:
            rows.sort(key=lambda r:(sum(p['type']==18 and p['row']==r for p in plants),r not in (2,4),r))
        if kind in (3,23,30,12):cols=(4,5,3,6,7,2,8,1,9)
        if kind in (3,23):
            cols=(3,2,1)
            rows.sort(key=lambda r:(sum(p['type'] in (3,23) and p['row']==r for p in plants),attackers(r)))
            if state['mode']==57:rows.sort(key=lambda r:(sum(p['type']==3 and p['row']==r for p in plants),sum(p['type']==17 and p['row']==r for p in plants),sum(p['type']==21 and p['row']==r for p in plants)))
        if kind==23 and state['mode']==58:
            rows.sort(key=lambda r:(-pogo_need(r),sum(p['row']==r and p['type']==23 for p in plants)))
            rows=[r for r in rows if pogo_need(r)>0] or rows
        if kind==22:
            rows.sort(key=lambda r:(sum(p['type']==22 and p['row']==r for p in plants),-attackers(r)))
        if kind==4:
            rows.sort(key=lambda r:(sum(p['type']==4 and p['row']==r for p in plants)-sum(v['row']==r and v['vase_type']==2 and v['zombie_type'] in (4,7,23) for v in vases),attackers(r)))
        if kind==12:
            rows.sort(key=lambda r:(sum(p['type']==12 and p['row']==r for p in plants)-sum(v['row']==r and v['vase_type']==2 and v['zombie_type'] in (4,7,8) for v in vases),attackers(r)))
            cols=(5,4,6,3,7,2,8,1,9)
        if kind==4:cols=(3,4,5,6,7,2,1,8,9)
        if kind==17 and not zombies:
            rows.sort(key=lambda r:(sum(p['row']==r and p['type']==17 for p in plants)-sum(v['row']==r and v['vase_type']==2 and v['zombie_type'] in (4,7,8,15,18,23) for v in vases),-max((v['zombie_type'] for v in vases if v['row']==r and v['vase_type']==2),default=-1)))
            cols=(6,5,4,3,7,8,2,1,9)
        elif kind in (2,17,20):
            if not zombies:continue
            enemy=min(zombies,key=lambda z:z['x'])
            rows=sorted(rows,key=lambda r:abs(r-enemy['row']))
            target=max(1,min(9,int((enemy['x']-40)/80)+1))
            cols=tuple(dict.fromkeys((target,max(1,target-1),min(9,target+1),4,5)))
        cells=[(r,c) for c in cols for r in rows] if kind in (28,52) else [(r,c) for r in rows for c in cols]
        if kind==30:
            protected=sorted((p for p in plants if p['type'] in (0,5,8,18,31,52)),key=lambda p:(p['type']!=52,-p['col']))
            cells=[(p['row'],p['col']) for p in protected]+cells
        if kind==17 and not zombies:
            heavy=[v for v in vases if v['vase_type']==2 and v['zombie_type'] in (4,7,8,15,18,23)]
            if state['mode']==58:heavy=[v for v in heavy if v['zombie_type']==18]
            if heavy:
                def squash_count(row):return sum(p['row']==row and p['type']==17 for p in plants)
                def need(row):
                    if any(v['row']==row and v['zombie_type']==23 for v in heavy) and squash_count(row)<2:return 100+2-squash_count(row)
                    return sum(2 if v['zombie_type']==23 else 1 for v in heavy if v['row']==row)-squash_count(row)
                cells.sort(key=lambda cell:(-max(need(cell[0]),0),squash_count(cell[0]),min((abs(cell[1]-v['col']) for v in heavy if v['row']==cell[0]),default=20)))
        if kind==17 and state['mode']==57 and not zombies:
            cells.sort(key=lambda cell:(sum(p['type']==17 and p['row']==cell[0] for p in plants),sum(p['type']==3 and p['row']==cell[0] for p in plants),cell[1]))
        if state['mode']==19:
            if kind==16:
                rows=sorted((3,4),key=lambda r:sum(p['type']==16 and p['row']==r for p in plants))
                cells=[(r,c) for r in rows for c in (3,4,5,1,2,6,7,8,9)]
            elif kind in (3,23):cells=[(r,c) for r in rows for c in (5,6,4,7,3)]
            elif kind==19:
                water_rows=sorted((3,4),key=lambda r:min((z['x'] for z in zombies if z['row']==r),default=1000))
                cells=[(r,c) for r in water_rows for c in (7,6,8,5,4,3,2,1)]
        by_cell={}
        for plant in plants:by_cell.setdefault((plant['row'],plant['col']),[]).append(plant)
        for row,col in cells:
            layers=by_cell.get((row,col),[])
            if kind==16 and layers:continue
            if kind not in (16,30,33,35,40,41,42,43,44,45,46,47) and any(p['type'] not in (16,33,30) for p in layers):continue
            if state['background_type'] in (2,3) and row in (3,4) and kind not in (16,19,24,43) and not any(p['type']==16 for p in layers):continue
            if any(v['row']==row and v['col']==col for v in vases):continue
            if kind in (17,20) and zombies and row!=enemy['row']:continue
            if kind==52 and col<8:continue
            if kind==30 and any(p['row']==row and p['col']==col and p['type']==12 for p in plants):continue
            if tool('use_seed_packet',coin_id=coin['id'],row=row,col=col,expected_board_epoch=epoch,check_only=True)['allowed']:
                tool('use_seed_packet',coin_id=coin['id'],row=row,col=col,expected_board_epoch=epoch)
                record('vase_seed_planted',type=kind,row=row,col=col)
                return
    if state['status']['interaction']['shovel']['available']:
        wall_coin=next((c for c in packets if c['seed_type'] in (3,23)),None)
        if wall_coin:
            candidates=[p for p in plants if p['type']==8 and p['col'] in (1,2) and not any(q['type'] in (3,23) and q['row']==p['row'] for q in plants)]
            if candidates:
                candidate=max(candidates,key=lambda p:(pogo_need(p['row']),p['col']))
                tool('click_board',x=0,y=0,button='right',expected_board_epoch=epoch)
                tool('shovel',plant_id=candidate['id'],row=candidate['row'],col=candidate['col'],expected_board_epoch=epoch)
                tool('use_seed_packet',coin_id=wall_coin['id'],row=candidate['row'],col=candidate['col'],expected_board_epoch=epoch)
                record('vase_wall_replaced_puff',row=candidate['row'],col=candidate['col'],type=wall_coin['seed_type'])
                return
    useful=[v for v in vases if v['vase_type'] in (1,3)]
    target=None
    if useful:
        target=min(useful,key=lambda v:(v['vase_type']!=1,-v['col']))
    elif vases:
        eligible=[v for v in vases if not any(z['row']==v['row'] and z['x']<750 for z in zombies) or state['mode']==57 and v['zombie_type']==0 and any(z['row']==v['row'] and abs(z['x']-(40+80*(v['col']-1)))<50 for z in zombies)]
        if eligible:target=max(eligible,key=lambda v:(int(v['zombie_type'] in (4,7,8,15,18,23) and any(p['type'] in (12,17) and p['row']==v['row'] for p in plants)),{23:10,18:9,7:8,8:7,15:6,4:5}.get(v['zombie_type'],0),attackers(v['row']),v['col']))
    if target:
        tool('click_board',x=0,y=0,button='right',expected_board_epoch=epoch)
        tool('click_board',x=80+80*(target['col']-1),y=130+100*(target['row']-1),expected_board_epoch=epoch)
        record('vase_opened',row=target['row'],col=target['col'],contents=target['vase_type'])

try:
    request('initialize',dict(protocolVersion='2024-11-05',capabilities={},clientInfo=dict(name='completion-driver',version='1')))
    process.stdin.write(json.dumps(dict(jsonrpc='2.0',method='notifications/initialized'))+'\n')
    process.stdin.flush()
    record('connected',tools=len(request('tools/list',{})['tools']))
    tool('set_presentation',speed=play_speed)
    if '--retry' in sys.argv and tool('status').get('board'):tool('return_to_menu')
    if args.mode is not None:
        current=tool('status')
        if current.get('board') and current['mode']!=args.mode:
            raise RuntimeError('Existing board is another mode; preserve it or explicitly choose --retry')
        if current['scene']==1:tool('start_game',mode=str(args.mode))
    prepare()

    if '--inspect-start' in sys.argv:
        initial=tool('get_state')
        record('initial_mode_snapshot',state=initial)
        print(json.dumps({'mode':initial['mode'],'plants':[(p['type'],p['row'],p['col']) for p in initial['plants']],'cards':[c['type'] for c in initial['cards'] if c['occupied']]}),flush=True)
        raise SystemExit(0)

    last_wave=None
    last_iz=None
    last_boss_log=0
    while True:
        if pause_request.exists():
            record('pause_requested')
            raise SystemExit(0)
        if cached_advance is None:state=tool("get_state")
        else:
            state=cached_advance
            cached_advance=None
            perf_stats['snapshot_cache_hits']+=1
        if time.monotonic()-perf_since>=15:
            record('performance_sample',elapsed=round(time.monotonic()-perf_since,2),**{k:round(v,3) if isinstance(v,float) else v for k,v in perf_stats.items()})
            perf_since=time.monotonic()
            perf_stats.update(calls=0,can_place=0,filtered=0,seconds=0.0,snapshot_cache_hits=0)
        state['plants']=[p for p in state.get('plants',[]) if not p.get('squished')]
        if state.get("scene")!=3:
            record("battle_boundary",state=state)
            prepare(state)
            continue
        last_battle_summary[state['mode']]={'mowers':[m['row'] for m in state['mowers']]}
        wave_key=(state['board_epoch'],state['waves']['spawned_count'])
        if wave_key!=last_wave:
            record('wave',mode=state['mode'],level=state['level'],stage=state['status'].get('survival_rounds',0),wave=state['waves']['spawned_count'],total=state['waves']['total'],sun=state['sun']['stored'],plants=len(state['plants']),zombies=len(state['zombies']),mowers=len(state['mowers']),formation={str(t):sum(p['type']==t for p in state['plants']) for t in sorted({p['type'] for p in state['plants']})},nearest=[{'type':z['type'],'row':z['row'],'x':round(z['x'])} for z in sorted((z for z in state['zombies'] if z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['type']!=20),key=lambda z:z['x'])[:5]])
            last_wave=wave_key
        if 61<=state['mode']<=70:
            iz_key=(state['board_epoch'],state['mode'],state['status'].get('survival_rounds'),state['status'].get('challenge_score'))
            if iz_key!=last_iz:
                record('izombie_progress',mode=state['mode'],round_native=state['status'].get('survival_rounds'),brains=state['status'].get('challenge_score'),sun=state['sun']['stored'],best=state['status']['records'][state['mode']-1])
                last_iz=iz_key
        if state['mode']==35 and time.monotonic()-last_boss_log>=10:
            b=next((z for z in state['zombies'] if z['type']==25),None)
            record('boss_status',hp=b['hp'] if b else None,mowers=len(state['mowers']),shooters=[sum(p['row']==r and p['type'] in (32,34,39) for p in state['plants']) for r in range(1,6)],hand={str(k):sum(c['occupied'] and c['type']==k for c in state['cards']) for k in (33,14,20)},nearest=[(z['type'],z['row'],round(z['x'])) for z in state['zombies'] if z['type'] not in (20,25) and z['hp']>0 and z['has_head'] and z['phase'] not in (1,2,3) and z['x']<350])
            last_boss_log=time.monotonic()
        message=state['status'].get('dialogue_index',-1)
        if message>=0:
            tool('continue_dialogue',expected_message_index=message,expected_board_epoch=state['board_epoch'])
            tool('advance',duration_ms=500,expected_board_epoch=state['board_epoch'])
            continue
        if state['status'].get('pause_dialog'):
            tool('resume')
            record('native_pause_dialog_resumed')
            continue
        if state['status'].get('modal_count',0):
            record('modal_review_required',mode=state['mode'],count=state['status']['modal_count'])
            print(json.dumps({'event':'modal_review_required','mode':state['mode']}),flush=True)
            raise SystemExit(2)
        plants=state["plants"]
        resources=[c for c in state['coins'] if 1<=c['type']<=6 and not c['collecting']]
        if resources:
            for coin in resources:
                tool('collect',coin_id=coin['id'],expected_board_epoch=state['board_epoch'])
            record('resources_collected',types=[c['type'] for c in resources],sun=sum(c['sun_value'] for c in resources))
            if state.get('seed_bank',{}).get('kind')=='conveyor':continue
            urgent=0<=state['mode']<=35 and any(z['hp']>0 and z['phase'] not in (1,2,3) and (z.get('ball_active') or z['type']!=25 and (z['x']<450 or abs(z.get('vx',0))>.6)) for z in state['zombies'])
            tool('advance',duration_ms=200 if urgent else 300 if 51<=state['mode']<=59 else 1200,expected_board_epoch=state['board_epoch'])
            continue
        rewards=[c for c in state['coins'] if 7<=c['type']<=27 and c['type']!=16 and not c['collecting']]
        if rewards:
            tool('collect',coin_id=rewards[0]['id'],expected_board_epoch=state['board_epoch'])
            record('reward_collected',type=rewards[0]['type'])
            tool('resume')
            time.sleep(3)
            continue
        if state.get('seed_bank',{}).get('kind')=='conveyor':
            try:conveyor_turn(state)
            except RuntimeError as error:
                if not any(reason in str(error) for reason in ('Stale conveyor cards','Stale board','Card unavailable','Pause the active board first')):raise
                record('conveyor_snapshot_refreshed',reason=str(error)[:200])
                continue
            quick=any(z['hp']>0 and z['phase'] not in (1,2,3) and (abs(z.get('vx',0))>.6 or z['type']!=25 and z['x']<350 or z.get('ball_active')) for z in state['zombies'])
            boss_head=state['mode']==35 and any(z['type']==25 and (86<=z['phase']<=90 or z.get('ball_active')) for z in state['zombies'])
            tool('advance',duration_ms=100 if boss_head else 250 if quick else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==18:
            if slot_seed_turn(state):
                tool('advance',duration_ms=250,expected_board_epoch=state['board_epoch'])
                continue
            covered=all(any(p['row']==r and p['type'] in (0,5,7,18,26,28,29) for p in plants) for r in range(1,6))
            if state['status'].get('challenge_state')==0 and state['sun']['stored']>=25 and (state['sun']['stored']<1700 or not covered):
                tool('click_board',x=0,y=0,button='right',expected_board_epoch=state['board_epoch'])
                tool('click_board',x=500,y=40,expected_board_epoch=state['board_epoch'])
                record('slot_machine_pulled',sun=state['sun']['stored'])
            tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==19:
            vase_turn(state)
            tool('advance',duration_ms=250 if any(z['x']<400 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode'] in (20,24):
            match_turn(state)
            tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==22:
            seeing_stars_turn(state)
            tool('advance',duration_ms=300 if any(z['x']<400 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==32:
            zombotany_turn(state)
            tool('advance',duration_ms=250 if any(z['x']<400 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==31:
            last_stand_turn(state)
            tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode'] in (28,30):
            (bobsled_turn if state['mode']==28 else whack_turn)(state)
            tool('advance',duration_ms=100 if state['mode']==30 else 250 if any(z['x']<450 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==23:
            aquarium_turn(state)
            tool('advance',duration_ms=500,expected_board_epoch=state['board_epoch'])
            continue
        if 61<=state['mode']<=70:
            izombie_turn(state)
            tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
            continue
        if state['level']==35 or 51<=state['mode']<=60 or any(g['type']==7 for g in state.get('grid_items',[])) or any(c['type']==16 for c in state['coins']):
            vase_turn(state)
            tool('advance',duration_ms=100,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==10 and roof_survival_emergency(state):
            tool('advance',duration_ms=250,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==9:
            fog_survival_turn(state)
            tool('advance',duration_ms=250 if any(z['has_head'] and z['hp']>0 and z['x']<350 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        if state['mode']==7:
            night_survival_turn(state)
            tool('advance',duration_ms=250 if any(z['has_head'] and z['hp']>0 and z['x']<350 for z in state['zombies']) else 750,expected_board_epoch=state['board_epoch'])
            continue
        pool=state['background_type'] in (2,3)
        roof=state['background_type'] in (4,5)
        rows=list(range(1,state['terrain']['playable_rows']+1))
        land_rows=[r for r in rows if not pool or r not in (3,4)]
        deck_types={c['type'] for c in state['cards']}
        economy_type=9 if 9 in deck_types else 1
        economy_kinds=(economy_type,41) if economy_type==1 else (economy_type,)
        primary=next(t for t in (32,7,26,10,0,34,39) if t in deck_types)
        secondary=next((t for t in (5,28,34,39) if t in deck_types),primary)
        if state['mode']==10 and state['status'].get('survival_rounds',0)==0:secondary=32
        barrier=23 if 23 in deck_types else 3
        attack_types=tuple(dict.fromkeys(t for t in (primary,secondary,32,34,39,44,42) if t in deck_types or any(p['type']==t for p in plants)))
        zombies=[z for z in state["zombies"] if z["hp"]>0 and z["has_head"] and z["phase"] not in (1,2,3) and z["x"]<850 and z['type']!=20]
        cards={c["type"]:c for c in state["cards"] if c["ready"] and c["base_cost"] is not None and c["base_cost"]<=state["sun"]["stored"]}
        if 27 in deck_types and any(z['type']==16 and z['phase']==73 for z in zombies):
            cards={k:c for k,c in cards.items() if k==27 or c['base_cost']==0}
        if state['mode']==10:
            cards={k:c for k,c in cards.items() if k not in (2,17,20)}
        if state['mode']==7 and economy_type in cards and sum(p['type'] in economy_kinds for p in plants)<6:
            target=next(((r,c) for c in (1,2) for r in rows if not any(p['row']==r and p['col']==c and p['type']!=8 for p in plants) and not any(z['row']==r and z['x']<250 for z in zombies)),None)
            if target:
                old=next((p for p in plants if p['row']==target[0] and p['col']==target[1]),None)
                if old:tool('shovel',plant_id=old['id'],row=target[0],col=target[1],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[economy_type]['slot'],row=target[0],col=target[1],expected_board_epoch=state['board_epoch'])
                record('night_income_priority',row=target[0],col=target[1])
                continue
        if state['mode']==7 and 37 in cards and sum(p['type'] in economy_kinds for p in plants)>=6:
            target=next((r for r in (2,4) if not any(p['row']==r and p['col']==2 and p['type']==37 for p in plants)),None)
            if target:
                old=next((p for p in plants if p['row']==target and p['col']==2),None)
                if old:tool('shovel',plant_id=old['id'],row=target,col=2,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[37]['slot'],row=target,col=2,expected_board_epoch=state['board_epoch'])
                record('night_umbrella_protection',row=target,col=2)
                continue
        if state['mode']==7 and 21 in cards and any(z['type'] in (12,22) for z in zombies):
            target=None
            for row in sorted(rows,key=lambda r:min((z['x'] for z in zombies if z['row']==r and z['type'] in (12,22)),default=2000)):
                if not any(z['row']==row and z['type'] in (12,22) for z in zombies) or any(p['row']==row and p['type']==21 for p in plants):continue
                for col in (9,8,7,6):
                    old=next((p for p in plants if p['row']==row and p['col']==col),None)
                    if old and old['type']!=8 or any(g['row']==row and g['col']==col for g in state['graves']):continue
                    if old:tool('shovel',plant_id=old['id'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                    if tool('can_place',card_slot=cards[21]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])['allowed']:
                        target=(row,col);break
                if target:break
            if target:
                tool('place_plant',card_slot=cards[21]['slot'],row=target[0],col=target[1],expected_board_epoch=state['board_epoch'])
                record('night_vehicle_spike',row=target[0],col=target[1])
                continue
        if state['mode']==7 and 2 in cards:
            vehicle=min((z for z in zombies if z['type']==22 and z['x']<750),key=lambda z:z['x'],default=None)
            if vehicle:
                cells=[(r,c) for r in rows for c in (9,8,7,6) if abs(r-vehicle['row'])<=1 and abs(80+80*(c-1)-(vehicle['x']+50))<100 and not any(p['row']==r and p['col']==c for p in plants) and not any(g['row']==r and g['col']==c for g in state['graves'])]
                if cells:
                    row,col=min(cells,key=lambda cell:cell[0]==vehicle['row'])
                    tool('place_plant',card_slot=cards[2]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                    record('night_vehicle_cherry',row=row,col=col,vehicle_x=vehicle['x'])
                    tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                    continue
        if state['mode']==7 and 14 in cards and any(z['type'] in (23,32) and z['x']<650 or z['x']<420 and sum(abs(q['row']-z['row'])<=1 and abs(q['x']-z['x'])<160 for q in zombies)>=3 for z in zombies) and not any(p['type']==14 for p in plants):
            empty=next(((r,c) for c in (9,8,7,6) for r in rows if not any(p['row']==r and p['col']==c for p in plants) and not any(g['row']==r and g['col']==c for g in state['graves'])),None)
            if empty:
                tool('place_plant',card_slot=cards[14]['slot'],row=empty[0],col=empty[1],expected_board_epoch=state['board_epoch'])
                record('night_defensive_ice')
                tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                continue
        if state['mode']==7 and 30 in cards:
            target=min((p for p in plants if p['type']==42 and (not any(q['type']==30 and q['row']==p['row'] and q['col']==p['col'] for q in plants) or any(q['type']==30 and q['row']==p['row'] and q['col']==p['col'] and q['hp']<1000 for q in plants))),key=lambda p:(p['hp']>=250,min((z['x'] for z in zombies if abs(z['row']-p['row'])<=1),default=1500),p['hp']),default=None)
            if target:
                tool('place_plant',card_slot=cards[30]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('night_gloom_pumpkin',row=target['row'],col=target['col'])
                continue
        if state['mode']==7 and all(k in cards for k in (10,42,30)) and state['sun']['stored']>=350:
            for row in (2,4):
                if any(p['row']==row and p['col']==5 and p['type'] not in (8,23) for p in plants) or any(g['row']==row and g['col']==5 for g in state['graves']):continue
                old=next((p for p in plants if p['row']==row and p['col']==5),None)
                if old:tool('shovel',plant_id=old['id'],row=row,col=5,expected_board_epoch=state['board_epoch'])
                for kind in (10,42,30):tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=5,expected_board_epoch=state['board_epoch'])
                record('night_front_gloom',row=row,col=5)
                break
            else:row=None
            if row is not None:continue
        if state['mode']==34:
            uncovered=[r for r in rows if not any(p['row']==r and p['type']==23 for p in plants)]
            tall_card=next((c for c in state['cards'] if c['type']==23),None)
            if uncovered and tall_card and tall_card['ready'] and sum(p['type']==1 for p in plants)>=4:
                mower_rows={m['row'] for m in state['mowers']}
                target=min(uncovered,key=lambda r:(r in mower_rows,min((z['x'] for z in zombies if z['row']==r),default=1500)))
                base=any(p['row']==target and p['col']==5 and p['type']==33 for p in plants)
                budget=125 if base else 150
                if state['sun']['stored']>=budget and (base or 33 in cards):
                    if not base:tool('place_plant',card_slot=cards[33]['slot'],row=target,col=5,expected_board_epoch=state['board_epoch'])
                    tool('place_plant',card_slot=tall_card['slot'],row=target,col=5,expected_board_epoch=state['board_epoch'])
                    record('pogo_tallnut_priority',row=target,sun=state['sun']['stored'])
                    tool('advance',duration_ms=250,expected_board_epoch=state['board_epoch'])
                    continue
                if state['sun']['stored']<budget:
                    cards={k:c for k,c in cards.items() if k==17 and any(z['x']<220 and z['row'] in uncovered for z in zombies)}
        if state['mode']==32:
            resolved=False
            for z in sorted((z for z in zombies if z['type']==28 and z['x']<820),key=lambda z:z['x']):
                row=z['row'];water=row in (3,4)
                kind=17 if not water and 17 in cards else 2 if 2 in cards else None
                if kind is None:continue
                if water:row=2 if row==3 else 5
                col=max(1,min(9,int((z['x']-40)/80)+1))
                for c in (col,min(9,col+1),max(1,col-1)):
                    if any(p['row']==row and p['col']==c for p in plants):continue
                    if not tool('can_place',card_slot=cards[kind]['slot'],row=row,col=c,expected_board_epoch=state['board_epoch'])['allowed']:continue
                    tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=c,expected_board_epoch=state['board_epoch'])
                    record('jalapeno_head_countered',type=kind,row=row,col=c,zombie_x=z['x'])
                    resolved=True;break
                if resolved:break
            if resolved:
                tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                continue
        reserve_barrier=any(z['row'] in (3,4) and z['x']<600 and
            any(p['type']==16 and p['row']==z['row'] and p['col']==5 for p in plants) and
            not any(p['type']==barrier and p['row']==z['row'] for p in plants)
            for z in zombies) if pool else False
        barrier_card=next((c for c in state['cards'] if c['type']==barrier),None)
        if reserve_barrier and barrier_card and barrier_card['ready'] and state['sun']['stored']<barrier_card['base_cost']:
            cards={k:c for k,c in cards.items() if c['base_cost']==0}
        danger=sorted((z for z in zombies if z['hp']>0 and z['x']<280),key=lambda z:z['x'])
        free_save=None
        for enemy in sorted(zombies,key=lambda z:z['x']):
            if enemy['x']>=450:break
            kind=24 if pool and enemy['row'] in (3,4) else 8
            if kind not in cards:continue
            col=max(1,min(9,int((enemy['x']-40)/80)))
            for candidate in (col,max(1,col-1)):
                if not any(p['row']==enemy['row'] and p['col']==candidate for p in plants):
                    free_save=(kind,enemy['row'],candidate)
                    break
            if free_save:break
        if free_save:
            kind,row,col=free_save
            tool('place_plant',card_slot=cards[kind]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
            record('free_emergency_defence',type=kind,row=row,col=col)
            tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
            continue
        if danger and 2 in cards:
            enemy=danger[0]
            col=max(1,min(9,int((enemy['x']-40)/80)+1))
            cells=[(r,c) for r in land_rows if abs(r-enemy['row'])<=1
                   for c in (col,max(1,col-1),min(9,col+1))
                   if not roof or any(p['type']==33 and p['row']==r and p['col']==c for p in plants)]
            if cells:
                row,col=min(cells,key=lambda cell:abs((80+80*(cell[1]-1))-(enemy['x']+40))+85*abs(cell[0]-enemy['row']))
                upper=next((p for p in plants if p['row']==row and p['col']==col and p['type'] not in (16,33)),None)
                if upper:tool('shovel',plant_id=upper['id'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[2]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                record('emergency_cherry',row=row,col=col,enemy_x=enemy['x'])
                tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                continue
        if 20 in cards:
            enemy=next((z for z in sorted(zombies,key=lambda z:z['x']) if z['x']<(740 if state['mode']==28 and z['type'] in (12,13) else 400)),None)
            if enemy:
                row=enemy['row']
                water=pool and row in (3,4)
                cells=[c for c in (range(1,4) if state['mode']==28 else range(1,10)) if (not water or any(p['type']==16 and p['row']==row and p['col']==c for p in plants)) and (not roof or any(p['type']==33 and p['row']==row and p['col']==c for p in plants))]
                if cells:
                    col=min(cells,key=lambda c:sum(p['row']==row and p['col']==c and p['type'] not in (16,33) for p in plants))
                    upper=next((p for p in plants if p['row']==row and p['col']==col and p['type'] not in (16,33)),None)
                    if upper:tool('shovel',plant_id=upper['id'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                    tool('place_plant',card_slot=cards[20]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])
                    record('emergency_jalapeno',row=row,col=col)
                    tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                    continue
        if state['mode']==28 and 21 in cards:
            spike_target=None
            for row in sorted(land_rows,key=lambda r:min((z['x'] for z in zombies if z['row']==r and z['type'] in (12,13)),default=2000)):
                if any(p['type']==21 and p['row']==row for p in plants):continue
                for col in (4,3,8,7,6):
                    if any(p['row']==row and p['col']==col for p in plants):continue
                    if tool('can_place',card_slot=cards[21]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])['allowed']:
                        spike_target=(row,col);break
                if spike_target:break
            if spike_target:
                tool('place_plant',card_slot=cards[21]['slot'],row=spike_target[0],col=spike_target[1],expected_board_epoch=state['board_epoch'])
                record('bobsled_spike',row=spike_target[0],col=spike_target[1])
                continue
        if state['mode']==28 and any(z['type'] in (12,13) and z['x']<500 and not any(p['type']==21 and p['row']==z['row'] for p in plants) for z in zombies):
            jalapeno=next((c for c in state['cards'] if c['type']==20),None)
            if jalapeno and not jalapeno.get('refreshing') and state['sun']['stored']<125:
                cards={k:c for k,c in cards.items() if c['base_cost']==0 or k==17 or k==1 and sum(p['type']==1 for p in plants)<4}
        if state['mode'] in (7,9) and 10 in cards:
            targets=[p for p in plants if p['type']==8 and p['col'] in (3,4)]
            target=min(targets,key=lambda p:min((z['x'] for z in zombies if z['row']==p['row']),default=1500),default=None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[10]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('puff_replaced_with_fume',row=target['row'],col=target['col'])
                continue
        if state['mode'] in (7,9) and economy_type in cards and sum(p['type'] in economy_kinds for p in plants)<8:
            target=next((p for p in plants if p['type']==8 and p['col']<=2 and not any(z['row']==p['row'] and z['x']<300 for z in zombies)),None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[economy_type]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('rear_puff_replaced_with_income',row=target['row'],col=target['col'])
                continue
        if 1<=state['mode']<=10 and 11 in cards and state['graves'] and (min(g['col'] for g in state['graves'])<=4 or state['sun']['stored']>=300 and sum(p['type'] in economy_kinds for p in plants)>=6):
            target=min(state['graves'],key=lambda g:g['col'])
            if tool('can_place',card_slot=cards[11]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])['allowed']:
                tool('place_plant',card_slot=cards[11]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('grave_eaten',row=target['row'],col=target['col'])
                tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                continue
        if 27 in cards and any(z['type']==16 for z in zombies):
            empty=None
            for col in (8,9,7,6,2,1):
                for row in land_rows:
                    if any(p['row']==row and p['col']==col for p in plants):continue
                    if tool('can_place',card_slot=cards[27]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])['allowed']:
                        empty=(row,col);break
                if empty:break
            if not empty:
                disposable=next((p for p in plants if p['type'] in (8,24,economy_type) and p['row'] in land_rows and p['col']<=2),None)
                if disposable:
                    tool('shovel',plant_id=disposable['id'],row=disposable['row'],col=disposable['col'],expected_board_epoch=state['board_epoch'])
                    empty=(disposable['row'],disposable['col'])
            if empty:
                tool('place_plant',card_slot=cards[27]['slot'],row=empty[0],col=empty[1],expected_board_epoch=state['board_epoch'])
                record('balloons_blown_away')
                tool('advance',duration_ms=1000,expected_board_epoch=state['board_epoch'])
                continue
        if state['mode'] in (2,7) and 31 in cards and sum(p['type'] in economy_kinds for p in plants)>=6 and state['sun']['stored']>=200 and (state['mode']!=7 or state['status'].get('survival_rounds',0)>=1):
            mag_col=3 if state['mode']==7 else 2
            for row in (2,4):
                if any(p['row']==row and p['col']==mag_col and p['type']==31 for p in plants):continue
                if any(p['row']==row and p['col']==mag_col and p['type'] not in (economy_type,8,10) for p in plants):continue
                old=next((p for p in plants if p['row']==row and p['col']==mag_col and p['type'] in (economy_type,8,10)),None)
                if old:tool('shovel',plant_id=old['id'],row=row,col=mag_col,expected_board_epoch=state['board_epoch'])
                if not tool('can_place',card_slot=cards[31]['slot'],row=row,col=mag_col,expected_board_epoch=state['board_epoch'])['allowed']:continue
                tool('place_plant',card_slot=cards[31]['slot'],row=row,col=mag_col,expected_board_epoch=state['board_epoch'])
                record('survival_magnet',row=row,col=mag_col)
                break
            else:row=None
            if row is not None:continue
        if state['mode'] in (4,7,9) and 10 in cards and 42 in cards and state['sun']['stored']>=350 and sum(p['type'] in economy_kinds for p in plants)>=6:
            rear_rows=(2,4) if state['mode']==7 else (2,5)
            target=min((p for p in plants if p['type'] in (economy_type,8) and p['col']==1 and p['row'] in rear_rows),key=lambda p:p['type']!=8,default=None)
            if target:
                row=target['row']
                tool('shovel',plant_id=target['id'],row=row,col=1,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[10]['slot'],row=row,col=1,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[42]['slot'],row=row,col=1,expected_board_epoch=state['board_epoch'])
                record('survival_rear_gloom',row=row,col=1)
                continue
        if 1<=state['mode']<=10 and 44 in cards:
            target=next((p for p in plants if p['type']==39 and not any(q['type']==44 and q['row']==p['row'] for q in plants)),None)
            if target:
                tool('place_plant',card_slot=cards[44]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('winter_melon_upgraded',row=target['row'],col=target['col'])
                continue
        if 1<=state['mode']<=10 and 42 in cards:
            target=next((p for p in plants if p['type']==10 and p['col']==4),None)
            if target:
                tool('place_plant',card_slot=cards[42]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('gloom_upgraded',row=target['row'],col=target['col'])
                continue
        if 1<=state['mode']<=10 and 21 in cards and sum(p['type'] in economy_kinds for p in plants)>=6 and (any(z['type']==12 for z in zombies) or state['status'].get('survival_rounds',0)>=1 and state['sun']['stored']>=300 and all(sum(p['type'] in attack_types and p['row']==r for p in plants)>=2 for r in land_rows)):
            target=None
            for row in sorted(land_rows,key=lambda r:min((z['x'] for z in zombies if z['type']==12 and z['row']==r),default=2000)):
                if any(p['row']==row and p['type']==21 for p in plants):continue
                for col in (6,7,8):
                    if any(p['row']==row and p['col']==col for p in plants):continue
                    if tool('can_place',card_slot=cards[21]['slot'],row=row,col=col,expected_board_epoch=state['board_epoch'])['allowed']:
                        target=(row,col);break
                if target:break
            if target:
                tool('place_plant',card_slot=cards[21]['slot'],row=target[0],col=target[1],expected_board_epoch=state['board_epoch'])
                record('survival_spike',row=target[0],col=target[1])
                continue
        if pool and 43 in cards and sum(p['type'] in economy_kinds for p in plants)>=4 and sum(p['type']==43 for p in plants)<(4 if state['sun']['stored']>=500 else 2):
            cattail_cols=(1,2) if primary==10 else (3,4)
            target=next((p for p in plants if p['type']==16 and p['col'] in cattail_cols and not any(q['row']==p['row'] and q['col']==p['col'] and q['type'] not in (16,30) for q in plants)),None)
            if target:
                tool('place_plant',card_slot=cards[43]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('cattail_upgraded',row=target['row'],col=target['col'])
                continue
            if 16 in cards and state['sun']['stored']>=250:
                empty=next(((r,c) for c in cattail_cols for r in (3,4) if not any(p['row']==r and p['col']==c for p in plants)),None)
                if empty:
                    tool('place_plant',card_slot=cards[16]['slot'],row=empty[0],col=empty[1],expected_board_epoch=state['board_epoch'])
                    record('cattail_base_prepared',row=empty[0],col=empty[1])
                    continue
        if roof and 37 in cards and sum(p['type'] in economy_kinds for p in plants)>=4 and (state['mode']!=10 or state['status'].get('survival_rounds',0)>=1 or any(z['type'] in (20,22) for z in state['zombies'])) and (state['mode'] not in (5,10) or all(sum(p['type'] in attack_types and p['row']==r for p in plants)>=2 for r in rows) or any(z['type'] in (20,22) for z in state['zombies'])) and (state['mode']!=34 or all(any(p['type']==23 and p['row']==r for p in plants) for r in rows)):
            target=next((r for r in (2,4) if not any(p['row']==r and p['col']==2 and p['type']==37 for p in plants)),None)
            if target:
                if not any(p['type']==33 and p['row']==target and p['col']==2 for p in plants):
                    if 33 in cards:
                        tool('place_plant',card_slot=cards[33]['slot'],row=target,col=2,expected_board_epoch=state['board_epoch'])
                        record('umbrella_base_restored',row=target,col=2)
                        continue
                    target=None
            if target:
                upper=next((p for p in plants if p['row']==target and p['col']==2 and p['type']!=33),None)
                if upper:tool('shovel',plant_id=upper['id'],row=target,col=2,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[37]['slot'],row=target,col=2,expected_board_epoch=state['board_epoch'])
                record('umbrella_protection',row=target,col=2)
                continue
        if state['mode']==10 and 41 in cards:
            target=next((p for p in plants if p['type']==1 and p['col']==1),None)
            if target:
                tool('place_plant',card_slot=cards[41]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('roof_twin_sunflower',row=target['row'],col=target['col'])
                continue
        if state['mode']==10 and 39 in cards and state['sun']['stored']>=600 and all(sum(p['type'] in attack_types and p['row']==r for p in plants)>=2 for r in rows):
            target=next((p for p in plants if p['type']==32 and not any(q['type'] in (39,44) and q['row']==p['row'] for q in plants)),None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[39]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('roof_first_melon_replaces_cabbage',row=target['row'],col=target['col'])
                continue
        if state['mode']==10 and 39 in cards and state['sun']['stored']>=700 and all(any(p['type']==44 and p['row']==r for p in plants) for r in rows):
            target=min((p for p in plants if p['type']==32 and sum(q['row']==p['row'] and q['type'] in (39,44) for q in plants)<2),key=lambda p:p['row'] not in (2,4),default=None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[39]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('roof_cabbage_replaced_with_melon',row=target['row'],col=target['col'])
                continue
        if state['mode'] in (5,10) and 39 in cards and state['sun']['stored']>=500 and sum(p['type'] in economy_kinds for p in plants)>=6 and all(sum(p['type'] in attack_types and p['row']==r for p in plants)>=2 for r in rows):
            target=next((p for p in plants if p['type']==34 and not any(q['type'] in (39,44) and q['row']==p['row'] for q in plants)),None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[39]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('roof_kernel_replaced_with_melon',row=target['row'],col=target['col'])
                continue
        if 1<=state['mode']<=10 and 39 in cards and state['sun']['stored']>=600 and (state['mode']!=10 or not any(p['type']==1 and p['col']==1 for p in plants)):
            economy=sum(p['type'] in economy_kinds for p in plants)
            target=next((p for p in plants if p['type'] in economy_kinds and p['col']==2 and economy>=6 and sum(q['type'] in attack_types and q['row']==p['row'] for q in plants)<3),None)
            if target:
                tool('shovel',plant_id=target['id'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[39]['slot'],row=target['row'],col=target['col'],expected_board_epoch=state['board_epoch'])
                record('survival_extra_melon',row=target['row'],col=target['col'])
                continue
        if secondary in (5,28) and secondary in cards and state['waves']['spawned_count']>=8:
            economy=sum(p['type'] in economy_kinds for p in plants)
            candidate=next((p for p in plants if p['type'] in economy_kinds and p['col']==2 and not any(q['type']==secondary and q['row']==p['row'] for q in plants)),None)
            if candidate and economy>=8:
                tool('shovel',plant_id=candidate['id'],row=candidate['row'],col=candidate['col'],expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[secondary]['slot'],row=candidate['row'],col=candidate['col'],expected_board_epoch=state['board_epoch'])
                record('economy_replaced_with_attacker',type=secondary,row=candidate['row'],col=candidate['col'])
                continue
        if roof and state['mode']!=10 and secondary in cards and state['sun']['stored']>=400 and state['waves']['spawned_count']>=12:
            economy=sum(p['type'] in economy_kinds for p in plants)
            candidate=next((p for p in plants if p['type'] in economy_kinds and p['col']==2 and 2<=sum(q['row']==p['row'] and q['type'] in attack_types for q in plants)<3),None)
            if candidate and economy>=8:
                growth=39 if 39 in cards and state['sun']['stored']>=500 else secondary
                tool('shovel',plant_id=candidate['id'],row=candidate['row'],col=2,expected_board_epoch=state['board_epoch'])
                tool('place_plant',card_slot=cards[growth]['slot'],row=candidate['row'],col=2,expected_board_epoch=state['board_epoch'])
                record('roof_third_attacker',type=growth,row=candidate['row'])
                continue
        worn_nut=next((p for p in plants if p['type']==barrier and p['hp']<p['max_hp']/4),None)
        if worn_nut and barrier in cards:
            tool('place_plant',card_slot=cards[barrier]['slot'],row=worn_nut['row'],col=worn_nut['col'],expected_board_epoch=state['board_epoch'])
            record('wallnut_replaced',row=worn_nut['row'],col=worn_nut['col'],old_hp=worn_nut['hp'])
            tool('advance',duration_ms=2000,expected_board_epoch=state['board_epoch'])
            continue
        def at(row,col,kind=None):
            return any(p['row']==row and p['col']==col and (p['type'] not in (16,30,33) if kind is None else p['type']==kind) for p in plants) or kind is None and any(g['row']==row and g['col']==col for g in state['graves'])
        move=None
        threats=sorted(zombies,key=lambda z:z["x"])
        if 17 in cards:
            for zombie in sorted(threats,key=lambda z:(z['type'] not in (23,32),z['x'])):
                row=zombie['row']
                if zombie['x']>500 or (pool and row in (3,4)):continue
                if zombie['type'] not in (23,32) and zombie['x']>270:
                    guarded=any(p['row']==row and p['type']==barrier and p['hp']>1000 for p in plants)
                    firepower=sum(p['row']==row and p['type'] in attack_types for p in plants)
                    if any(z['type'] in (23,32) for z in threats) or guarded and firepower>=2:continue
                col=max(1,min(9,int((zombie['x']-40)/80)+1))
                empty=next((c for c in (col,max(1,col-1),min(9,col+1)) if not at(row,c)),None)
                if empty:
                    move=(17,row,empty)
                    break
        if 2 in cards:
            for zombie in threats:
                if zombie['type'] not in (23,32) and zombie['x']>300 and any(z['type'] in (23,32) for z in threats):continue
                cluster=sum(abs(z['x']-zombie['x'])<140 and abs(z['row']-zombie['row'])<=1 for z in threats)
                if zombie['x']>450 and (cluster<3 or state['mode'] in (7,9) and zombie['x']>600):continue
                target_col=max(1,min(9,int((zombie['x']-40)/80)+1))
                cells=[(r,c) for r in range(max(1,zombie['row']-1),min(len(rows),zombie['row']+1)+1)
                       for c in range(max(1,target_col-1),min(9,target_col+1)+1)]
                empty=next(((r,c) for r,c in cells if (not pool or r not in (3,4)) and not at(r,c)),None)
                if empty:
                    move=(2,*empty)
                    break
        for z in threats:
            if move:break
            row=z["row"]
            if row not in rows:continue
            water=pool and row in (3,4)
            attack=sum(p['type'] in attack_types and p['row']==row and (not water or p['col']<=(4 if primary==10 else 2)) for p in plants)
            if water and z['x']<600 and not any(p['type']==barrier and p['row']==row for p in plants):
                if not at(row,5) and not at(row,5,16) and 16 in cards:
                    move=(16,row,5)
                elif at(row,5,16) and not at(row,5,barrier) and barrier in cards:
                    move=(barrier,row,5)
            if move:break
            attack_cols=((4,3) if primary==10 else (1,2)) if water else (3,4)
            candidates=[c for c in attack_cols if not at(row,c)]
            col=candidates[0] if candidates else 8
            if attack<2:
                if water and not at(row,col,16) and 16 in cards and not at(row,col):
                    move=(16,row,col)
                elif candidates and (not water or at(row,col,16)):
                    if attack==1 and secondary in cards:move=(secondary,row,col)
                    elif primary in cards and (attack==0 or secondary==primary or z['x']<450):move=(primary,row,col)
            if move:break
            if not water and attack==0 and 4 in cards and not at(row,4) and z["x"]>450:
                move=(4,row,4)
                break
            if z["x"]<(750 if z['type'] in (3,18,26,29) else 410) and barrier in cards and not at(row,5) and not water:
                move=(barrier,row,5)
                break
        economy=sum(p['type'] in economy_kinds for p in plants)
        if not move and economy_type in cards and economy<8:
            for col in (1,2):
                for row in land_rows:
                    if not at(row,col):
                        move=(economy_type,row,col)
                        break
                if move:break
        if not move and roof and barrier in cards and economy>=(5 if state['mode']==10 else 6) and state['sun']['stored']>=250:
            target=next((r for r in rows if not at(r,5)),None)
            if target is not None:move=(barrier,target,5)
        if not move and economy>=4:
            for row in land_rows+[r for r in rows if r not in land_rows]:
                water=pool and row in (3,4)
                attack=sum(p['row']==row and p['type'] in attack_types and (not water or p['col']<=(4 if primary==10 else 2)) for p in plants)
                if attack>=2:continue
                for col in (((4,3) if primary==10 else (1,2)) if water else (3,4)):
                    if not at(row,col):
                        if water and not at(row,col,16):
                            if 16 in cards:move=(16,row,col)
                        elif attack==1 and secondary in cards:move=(secondary,row,col)
                        elif primary in cards and (attack==0 or secondary==primary):move=(primary,row,col)
                        break
                if move:break
        if not move and 8 in cards:
            targets=sorted(land_rows,key=lambda r:sum(p['type']==8 and p['row']==r for p in plants))
            empty=next(((r,c) for r in targets for c in (6,7,8,9) if not at(r,c)),None)
            if empty:move=(8,*empty)
        if not move and 24 in cards and pool:
            sea_cols=(6,7,8,9) if primary==10 else (4,3,6,7)
            empty=next(((r,c) for r in (3,4) for c in sea_cols if not at(r,c)),None)
            if empty:move=(24,*empty)
        if move and roof and move[0]!=33 and not at(move[1],move[2],33):
            move=(33,move[1],move[2]) if 33 in cards else None
        if move:
            kind,row,col=move
            try:
                tool("place_plant",card_slot=cards[kind]["slot"],row=row,col=col,expected_board_epoch=state["board_epoch"])
                record("plant",type=kind,row=row,col=col,sun_before=state["sun"]["stored"])
            except RuntimeError as e:
                record("plant_error",type=kind,row=row,col=col,message=str(e))
        tick=250 if any(z['x']<350 or z['type'] in (3,18) for z in zombies) else 750 if any(z['x']<550 for z in zombies) else 1000
        tool("advance",duration_ms=tick,expected_board_epoch=state["board_epoch"])

finally:
    try:
        if tool('status').get('board'):tool('pause')
    except Exception:
        pass
    process.stdin.close()
    process.wait(timeout=20)
    log.close()
