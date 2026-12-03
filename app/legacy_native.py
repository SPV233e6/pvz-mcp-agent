"""Local native-call adapter for the Chinese GOTY executable in this workspace.

Addresses verified against PE timestamp 4c563de1 and the toolkit address table.
Commands run on the game thread through a dispatcher in its update loop.
"""
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import os
from pathlib import Path
import struct
import time

from pvz import Memory, k

GAME = Path(os.environ.get('PVZ_GAME_PATH', str(Path(__file__).resolve().parents[2] / 'pvz-game-runtime' / 'PlantsVsZombies-GOTY' / 'PlantsVsZombies.exe'))).expanduser().resolve()
HASH = 'c04c524c6a3720bce00b7f2900c61d5810534dabf9926641c12921f53ac29f8d'
LAWN = 0x7794f8
k.VirtualAllocEx.argtypes = [W.HANDLE, W.LPVOID, C.c_size_t, W.DWORD, W.DWORD]
k.VirtualAllocEx.restype = W.LPVOID
k.VirtualProtectEx.argtypes = [W.HANDLE,W.LPVOID,C.c_size_t,W.DWORD,C.POINTER(W.DWORD)]
k.FlushInstructionCache.argtypes=[W.HANDLE,W.LPCVOID,C.c_size_t]


class Legacy:
    def __init__(self, pid):
        if hashlib.sha256(GAME.read_bytes()).hexdigest() != HASH:
            raise ValueError('Unexpected game executable')
        self.h = k.OpenProcess(0x1fffff, False, pid)
        if not self.h:
            raise C.WinError()
        actual=C.create_unicode_buffer(32768)
        length=W.DWORD(len(actual))
        if not k.QueryFullProcessImageNameW(self.h,0,actual,C.byref(length)) or Path(actual.value)!=GAME:
            k.CloseHandle(self.h)
            raise ValueError('The PID does not belong to the workspace game')
        self.mem = Memory(self.h)
        self.pid = pid
        self.app = self.mem.u32(LAWN)
        self.mail = None

    def dialog(self, identifier):
        # MSVC debug std::map<int, Dialog*> at SexyAppBase+0x324.
        count=self.mem.u32(self.app+0x340)
        if not count:return 0
        if count>128:raise ValueError('Invalid native dialog map')
        head=self.mem.u32(self.app+0x33c)
        node=self.mem.u32(head+4)
        seen=set()
        while node!=head and node not in seen and len(seen)<=count:
            seen.add(node)
            value=self.mem.read(node,24)
            key=struct.unpack_from('<i',value,0xc)[0]
            if key==identifier:return struct.unpack_from('<I',value,0x10)[0]
            node=struct.unpack_from('<I',value,0 if identifier<key else 8)[0]
        return 0

    def status(self):
        self.app = self.mem.u32(LAWN)
        a = self.app
        board = self.mem.u32(a + 0x868)
        profile = self.mem.u32(a + 0x950)
        result = dict(pid=self.pid, scene=self.mem.i32(a+0x920),
                      mode=self.mem.i32(a+0x91c), board=board, profile=profile,
                      chooser=self.mem.u32(a+0x874))
        result['native_scene']=result['scene']
        result['game_over_dialog']=self.dialog(17)
        result['pause_dialog']=self.dialog(19)
        result['modal_count']=self.mem.u32(a+0x340)
        if result['game_over_dialog']:result['scene']=4
        result['chooser_ready']=bool(result['chooser'] and self.mem.read(result['chooser']+0x65,1)[0])
        result['dialogue_index']=self.mem.i32(a+0x974)
        receipt=GAME.parent/('bridge-session-%d.json'%self.pid)
        if receipt.exists():result['speed']=self.mem.u32(json.loads(receipt.read_text())['mail']+8) or 1
        if profile:
            result.update(level=self.mem.i32(profile+0x4c),
                          playthrough=self.mem.i32(profile+0x54),
                          records=list(struct.unpack('<100i',self.mem.read(profile+0x58,400))))
        if board:
            bank=self.mem.u32(board+0x15c)
            if bank:result['required_cards']=self.mem.i32(bank+0x24)
            result.update(background_type=self.mem.i32(board+0x5564),board_level=self.mem.i32(board+0x5568),
                          sun=self.mem.i32(board+0x5578),
                          paused=bool(self.mem.read(board+0x17c,1)[0]))
            challenge=self.mem.u32(board+0x178)
            if challenge:
                result.update(survival_rounds=self.mem.i32(challenge+0x6c),challenge_state=self.mem.i32(challenge+0x54),challenge_counter=self.mem.i32(challenge+0x58),challenge_score=self.mem.i32(challenge+0x60))
            from interaction import read
            result['interaction']=read(self.mem,a,board)
            result['interaction']['shovel']['available']=result['interaction']['shovel']['available'] or (result['scene']==3 and bool(self.mem.read(board+0x5609,1)[0]) and not result['interaction']['bowling'])
        return result

    def patch(self, address, data):
        old = W.DWORD()
        if not k.VirtualProtectEx(self.h,address,len(data),0x40,C.byref(old)):
            raise C.WinError()
        try:
            self.mem.write(address,data)
            k.FlushInstructionCache(self.h,address,len(data))
        finally:
            restored = W.DWORD()
            k.VirtualProtectEx(self.h,address,len(data),old.value,C.byref(restored))

    def native(self, setup, address, settle=.15, expected_board=None):
        hook=0x5cfd3d
        receipt=GAME.parent / ('bridge-session-%d.json' % self.pid)
        if self.mail is None:
            original=bytes.fromhex('8b55fc8b02')
            if self.mem.read(hook,5)==original:
                self.mail=k.VirtualAllocEx(self.h,None,16384,0x3000,0x40)
                if not self.mail:raise C.WinError()
                stub=self.mail+128
                # A command runs on the game thread between two UpdateApp calls.
                body=b'\x9c\x60\xa1'+struct.pack('<I',self.mail)+b'\x85\xc0\x74\x11'
                body+=b'\xff\xd0\xc7\x05'+struct.pack('<I',self.mail)+struct.pack('<I',0)
                body+=b'\xeb\x03\x90\x90\x90'
                body+=b'\x61\x9d'+original
                body+=b'\xe9'+struct.pack('<i',hook+5-(stub+len(body)+5))
                self.mem.write(stub,body)
                from attach import api, frozen
                with frozen(api(),self.pid,[(hook,hook+5)]):
                    self.patch(hook,b'\xe9'+struct.pack('<i',stub-hook-5))
                receipt.write_text(json.dumps(dict(mail=self.mail,stub=stub)))
            else:
                saved=json.loads(receipt.read_text())
                self.mail=saved['mail']
                expected=b'\xe9'+struct.pack('<i',saved['stub']-hook-5)
                if self.mem.read(hook,5)!=expected:raise ValueError('Unexpected dispatcher hook')
        memory=self.mail+1024
        code = bytearray(b'\x60')
        guard=None
        if expected_board is not None:
            code+=b'\xa1'+struct.pack('<I',LAWN)+b'\x81\xb8'+struct.pack('<II',0x868,expected_board)
            code+=b'\x0f\x85'
            guard=len(code)
            code+=b'\x00'*4
        code+=setup
        if address is not None:
            code += b'\xe8' + struct.pack('<i',address-(memory+len(code)+5))
        code += b'\xa3'+struct.pack('<I',self.mail+4)+b'\x61\xc3'
        if guard is not None:
            failure=len(code)
            code+=b'\xc7\x05'+struct.pack('<II',self.mail+4,0x80000000)+b'\x61\xc3'
            struct.pack_into('<i',code,guard,failure-(guard+4))
        if self.mem.u32(self.mail):raise ValueError('A native command is still pending')
        self.mem.write(memory,bytes(code))
        k.FlushInstructionCache(self.h,memory,len(code))
        self.mem.put(self.mail,memory)
        deadline=time.monotonic()+20
        while self.mem.u32(self.mail):
            if time.monotonic()>deadline:raise RuntimeError('Game-thread command timed out')
            time.sleep(.01)
        if settle:time.sleep(settle)
        result=self.status()
        result['native_result']=self.mem.i32(self.mail+4)
        if result['native_result']==-2147483648:
            raise ValueError('Board changed before the command; read fresh state')
        return result

    def call(self,method,params):
        state=self.status()
        if method in ('resume','advance','pause','continue_dialogue') and 'expected_board_epoch' in params:
            if params['expected_board_epoch']!=state['board']:
                raise ValueError('Board changed before the command; read fresh state')
        if method in ('status','get_save_info'):
            return state
        if method in ('get_state','pause','observe'):
            if not state['board']:return state
            if method!='observe':
                body=b'\xc6\x05'+struct.pack('<I',state['board']+0x17c)+b'\x01'
                self.native(body,None,settle=0,expected_board=state['board'])
                fresh=self.status()
                if fresh['board']!=state['board']:return fresh
            from state import snapshot
            conveyor=state['interaction']['conveyor']
            result=self.read_snapshot(state['board'],conveyor)
            result['board_epoch']=state['board']
            result['seed_bank']=dict(kind='conveyor' if conveyor else 'normal')
            result['status']=self.status()
            if result['status'].get('game_over_dialog'):
                result['native_scene']=result['scene']
                result['scene']=4
                result['scene_name']='game_over'
            return result
        if method in ('resume','advance'):
            if 'speed' in params:self.set_speed(params['speed'])
            self.mem.put(self.app+0x4b4,10)
            if not state['board']:return self.status()
            body=b''
            if self.dialog(19):
                # Same DIALOG_PAUSED dismissal used by the native Continue button.
                body+=b'\x6a\x13\xb9'+struct.pack('<I',self.app)+b'\xb8'+struct.pack('<I',0x4741a0)+b'\xff\xd0'
            body+=b'\xc6\x05'+struct.pack('<I',state['board']+0x17c)+b'\x00'
            body+=b'\xa1'+struct.pack('<I',state['board']+0x5580)
            resumed=self.native(body,None,settle=0,expected_board=state['board'])
            if method=='advance':
                board=state['board']
                initial=resumed['native_result']&0xffffffff
                ticks=params.get('ticks',params.get('duration_ms',2000)//10)
                deadline=time.monotonic()+40
                while self.mem.u32(self.app+0x868)==board and self.mem.i32(self.app+0x920)==3:
                    if self.dialog(19):
                        self.call('resume',dict(expected_board_epoch=board))
                        continue
                    if self.mem.u32(self.app+0x340):break
                    if self.mem.read(board+0x17c,1)[0] or self.dialog(17):break
                    if (self.mem.u32(board+0x5580)-initial)&0xffffffff>=ticks:break
                    if time.monotonic()>deadline:raise RuntimeError('Game updates stopped during advance')
                    time.sleep(.005)
                return self.call('get_state',{})
            return self.status()
        if method=='set_presentation':
            if 'speed' in params:self.set_speed(params['speed'])
            return self.status()
        if method=='place_plant':
            return self.place(params)
        if method=='activate_card':
            current=self.call('get_state',{})
            if current['mode']!=23 or current['scene']!=3:raise ValueError('Only Zombiquarium purchase buttons are supported')
            board=current['board_epoch']
            if str(params['expected_board_epoch'])!=str(board):raise ValueError('Stale board')
            card=next(c for c in current['cards'] if c['slot']==params['card_slot'])
            if card['type'] not in (58,59) or not card['ready'] or card['base_cost']>current['sun']['stored']:raise ValueError('Purchase unavailable')
            packet=self.mem.u32(board+0x15c)+0x28+(card['slot']-1)*0x50
            body=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x00'
            body+=b'\x68'+struct.pack('<I',packet)+b'\xb8'+struct.pack('<I',0x4b4320)+b'\xff\xd0'
            body+=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x01'
            self.native(body,None,settle=0,expected_board=board)
            return self.call('get_state',{})
        if method=='continue_dialogue':
            if params['expected_message_index']!=state['dialogue_index']:raise ValueError('Dialogue changed')
            if state.get('interaction',{}).get('dialogue',{}).get('kind')=='purchase_offer':
                raise ValueError('Use the visible purchase dialog for this offer')
            if state['dialogue_index']<0:raise ValueError('No active dialogue')
            return self.call('click_board',dict(x=400,y=150,expected_board_epoch=state['board']))
        if method=='shovel':
            current=self.call('get_state',{})
            if params['expected_board_epoch']!=current['board_epoch']:raise ValueError('Stale board')
            if not current['status']['interaction']['shovel']['available']:raise ValueError('Shovel unavailable')
            plant=next(p for p in current['plants'] if p['id']==params['plant_id'] and p['row']==params['row'] and p['col']==params['col'])
            layers=[p for p in current['plants'] if p['row']==plant['row'] and p['col']==plant['col']]
            if len(layers)>1 and plant['type'] in (16,33):raise ValueError('Remove the upper layer first')
            board=current['board_epoch']
            body=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x00'
            body+=b'\xbb'+struct.pack('<I',board)+b'\xba'+struct.pack('<I',5)
            body+=b'\xb8'+struct.pack('<I',0x4277d0)+b'\xff\xd0'
            body+=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x01'
            self.native(body,None,settle=0,expected_board=board)
            if self.mem.i32(self.mem.u32(board+0x150)+0x30)!=6:raise ValueError('Native shovel selection failed')
            # The native hit test selects the pumpkin at radius 25..50,
            # and selects its inner plant at the center.
            self.call('click_board',dict(x=plant['x']+40,y=plant['y']+(70 if plant['type']==30 else 40),expected_board_epoch=board))
            after=self.call('get_state',{})
            if any(p['id']==plant['id'] for p in after.get('plants',[])):raise ValueError('Native shovel did not remove the requested plant')
            return dict(removed=True,plant_id=plant['id'],state=after)
        if method=='can_place':
            from state import snapshot
            if state['scene']!=3 or not state.get('paused'):raise ValueError('Pause the active board first')
            board=state['board']
            if params['expected_board_epoch']!=board:raise ValueError('Stale board')
            current=self.read_snapshot(board,state['interaction']['conveyor'])
            card=next(c for c in current['cards'] if c['slot']==params['card_slot'])
            if not card['occupied'] or not card['ready'] or not (0<=card['type']<=52 or state['mode'] in range(61,71) and 60<=card['type']<=74):
                return dict(allowed=False,reason='Card unavailable')
            row,col=params['row'],params['col']
            if not 1<=row<=current['terrain']['playable_rows'] or not 1<=col<=9:raise ValueError('Invalid cell')
            setup=b'\x68'+struct.pack('<I',card['type'])+b'\x68'+struct.pack('<I',row-1)
            setup+=b'\x68'+struct.pack('<I',board)+b'\xb8'+struct.pack('<I',col-1)
            result=self.native(setup,0x4239a0,settle=0,expected_board=board)['native_result']
            return dict(allowed=result==0,native_result=result)
        if method=='use_seed_packet':
            current=self.call('get_state',{})
            board=state['board']
            if params['expected_board_epoch']!=board:raise ValueError('Stale board')
            coin=next(c for c in current['coins'] if c['id']==params['coin_id'] and c['type']==16 and not c['collecting'])
            row,col=params['row'],params['col']
            if not 1<=row<=current['terrain']['playable_rows'] or not 1<=col<=9:raise ValueError('Invalid cell')
            check=b'\x68'+struct.pack('<I',coin['seed_type'])+b'\x68'+struct.pack('<I',row-1)
            check+=b'\x68'+struct.pack('<I',board)+b'\xb8'+struct.pack('<I',col-1)
            reason=self.native(check,0x4239a0,settle=0,expected_board=board)['native_result']
            if params.get('check_only'):return dict(allowed=reason==0,native_result=reason)
            if reason:raise ValueError('Native placement rejected, reason %d'%reason)
            self.call('collect',dict(coin_id=coin['id'],expected_board_epoch=board))
            y=120+85*(row-1) if current['background_type'] in (2,3) else 130+100*(row-1)
            if current['background_type'] in (4,5):y=120+85*(row-1)+max(0,5-col)*20
            self.call('click_board',dict(x=80+80*(col-1),y=y,expected_board_epoch=board))
            after=self.call('get_state',{})
            previous={p['id'] for p in current['plants']}
            if not any(p['id'] not in previous for p in after.get('plants',[])):
                self.call('click_board',dict(x=0,y=0,button='right',expected_board_epoch=board))
                raise ValueError('Native seed pickup did not create a plant')
            return after
        if method=='drag_board':
            board=state['board']
            if not board or params['expected_board_epoch']!=board:raise ValueError('Stale board')
            coords=[int(params[key]) for key in ('from_x','from_y','to_x','to_y')]
            if any(not 0<=value<(800 if i%2==0 else 600) for i,value in enumerate(coords)):raise ValueError('Invalid coordinate')
            x,y,tx,ty=coords
            body=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x00'
            for address,args in ((0x427a90,(1,y,x)),(0x4240c0,(ty,tx)),(0x4280b0,(1,ty,tx))):
                for arg in args:body+=b'\x68'+struct.pack('<I',arg)
                body+=b'\xb9'+struct.pack('<I',board)+b'\xb8'+struct.pack('<I',address)+b'\xff\xd0'
            body+=b'\xc6\x05'+struct.pack('<I',board+0x17c)+bytes([int(state.get('paused',False))])
            return self.native(body,None,settle=0,expected_board=board)
        if method=='click_board':
            board=state['board']
            if not board or params['expected_board_epoch']!=board:raise ValueError('Stale board')
            x,y=int(params['x']),int(params['y'])
            if not 0<=x<800 or not 0<=y<600:raise ValueError('Invalid coordinate')
            click_count=-1 if params.get('button')=='right' else 1
            body=b'\xc6\x05'+struct.pack('<I',board+0x17c)+b'\x00'
            for address in (0x427a90,0x4280b0):
                body+=b'\x68'+struct.pack('<i',click_count)+b'\x68'+struct.pack('<I',y)+b'\x68'+struct.pack('<I',x)
                body+=b'\xb9'+struct.pack('<I',board)+b'\xb8'+struct.pack('<I',address)+b'\xff\xd0'
            body+=b'\xc6\x05'+struct.pack('<I',board+0x17c)+bytes([int(state.get('paused',False))])
            return self.native(body,None,settle=0 if state.get('paused') else .15,expected_board=board)
        if method=='collect':
            board=state['board']
            if params['expected_board_epoch']!=board:raise ValueError('Stale board')
            if not params['coin_id'].startswith(str(board)+':coins:'):raise ValueError('Stale coin identifier')
            handle=int(params['coin_id'].split(':')[-1],16)
            head=self.mem.u32(board+0xfc)
            size=self.mem.u32(board+0xfc+4)
            if handle&0xffff>=size:raise ValueError('Stale coin')
            coin=head+(handle&0xffff)*0xd8
            if self.mem.u32(coin+0xd0)!=handle or self.mem.read(coin+0x38,1)[0]:raise ValueError('Stale coin')
            self.native(b'\xba'+struct.pack('<I',coin),0x44db30,settle=0,expected_board=board)
            return self.native(b'\xb9'+struct.pack('<I',coin),0x44d070,settle=0,expected_board=board)
        if method=='select_seeds':
            chooser=state['chooser']
            seeds=params['seeds']
            if state['scene']!=2 or not chooser or not self.mem.read(chooser+0x65,1)[0]:raise ValueError('No visible chooser')
            count=self.mem.i32(self.mem.u32(state['board']+0x15c)+0x24)
            if len(seeds)!=count or len(set(seeds))!=count:raise ValueError('Wrong deck size')
            selected=[kind for kind in range(48) if self.mem.i32(chooser+0xbc+kind*0x3c+0x24)==1]
            if self.mem.i32(chooser+0xd38):raise ValueError('Seed animation still running')
            if len(selected)!=self.mem.i32(chooser+0xd3c):raise ValueError('Inconsistent native selected-card count')
            for kind in seeds:
                if not 0<=kind<48 or kind not in selected and self.mem.i32(chooser+0xbc+kind*0x3c+0x24)!=3:
                    raise ValueError('Unavailable seed')
            removed=[kind for kind in selected if kind not in seeds]
            if any(self.mem.read(chooser+0xbc+kind*0x3c+0x38,1)[0] for kind in removed):
                raise ValueError('Cannot remove Crazy Dave locked cards')
            for kind in removed:
                entry=chooser+0xbc+kind*0x3c
                # SeedChooserScreen::ClickedSeedInBank, same native path as clicking a selected card.
                self.native(b'\x68'+struct.pack('<I',entry)+b'\xb8'+struct.pack('<I',chooser),0x4b1b50,expected_board=state['board'])
                deadline=time.monotonic()+3
                while self.mem.i32(chooser+0xd38) and time.monotonic()<deadline:time.sleep(.02)
                if self.mem.i32(chooser+0xd38) or self.mem.i32(entry+0x24)!=3:
                    raise ValueError('Native card removal animation did not finish')
            selected=[kind for kind in selected if kind not in removed]
            for kind in seeds:
                if kind in selected:continue
                entry=chooser+0xbc+kind*0x3c
                self.native(b'\x68'+struct.pack('<I',entry)+b'\xb8'+struct.pack('<I',chooser),0x4b1cf0)
                time.sleep(.3)
            if self.mem.i32(chooser+0xd38):raise ValueError('Seed animation still running')
            return self.native(b'\x68'+struct.pack('<I',chooser),0x4b29e0)
        if method=='start_game':
            if not state['profile']:raise ValueError('Create a profile first')
            if state['scene']!=1:raise ValueError('Return to menu first')
            self.native(b'\xbe'+struct.pack('<I',self.app),0x471fc0)
            mode=0 if params.get('mode','adventure')=='adventure' else int(params['mode'])
            if not 0<=mode<=70:raise ValueError('Bad mode')
            return self.native(b'\xbe'+struct.pack('<I',self.app)+b'\x6a\x00\x68'+struct.pack('<I',mode),0x471b70)
        if method=='continue_screen':
            widget=self.mem.u32(self.app+0x884)
            if state['scene']!=8 or not widget or self.mem.u32(widget)!=0x714fe0:
                raise ValueError('No supported native continue screen')
            # AdScreen::Continue handles its music fade, disposal, and destination.
            body=b'\x81\x3d'+struct.pack('<II',self.app+0x884,widget)+b'\x75\x0a'
            body+=b'\xbf'+struct.pack('<I',widget)
            return self.native(body,0x407c30,expected_board=0)
        if method=='return_to_menu':
            if state.get('game_over_dialog'):
                body=b'\x6a\x11\xb9'+struct.pack('<I',self.app)
                body+=b'\xb8'+struct.pack('<I',0x4741a0)+b'\xff\xd0'
                body+=b'\xb8'+struct.pack('<I',self.app)
                return self.native(body,0x4725c0,expected_board=state['board'])
            if state['scene']==8:self.call('continue_screen',{})
            for offset,address in ((0x878,0x4720d0),(0x87c,0x4722b0),(0x880,0x4723c0)):
                if self.mem.u32(self.app+offset):
                    self.native(b'\xbe'+struct.pack('<I',self.app),address)
            return self.native(b'\xb8'+struct.pack('<I',self.app),0x4725c0)
        if method=='finish_level':
            if state['scene'] not in (2,3):raise ValueError('A loaded board is required')
            if state['scene']==2:
                self.native(b'\xbe'+struct.pack('<I',self.app),0x471cc0)
            return self.native(b'\x68'+struct.pack('<I',state['board']),0x421a20)
        raise ValueError('Unknown method '+method)

    def set_speed(self,speed):
        if type(speed) is not int or not 1<=speed<=32:raise ValueError('Speed must be an integer from 1 to 32')
        if self.mail is None:self.native(b'',None)
        board_update=0x725a30+0x58
        previous=self.mem.u32(board_update)
        if previous==self.mail+8192:self.patch(board_update,struct.pack('<I',0x42bc10))
        elif previous!=0x42bc10:raise ValueError('Unexpected board update virtual method')
        # Repeat full LawnApp frames only while a board remains active and no
        # dialog exists. Each frame performs native deletion and modal handling.
        pointer=0x72cb80+0x20
        stub=self.mail+8192
        if self.mem.u32(pointer)==0x475350:
            code=bytearray(bytes.fromhex('5657538bf18b9e68080000bf01000000'))
            to_loop=[]
            code+=bytes.fromhex('83be2009000003');to_loop.append(len(code));code+=b'\x75\x00'
            code+=bytes.fromhex('83be4003000000');to_loop.append(len(code));code+=b'\x75\x00'
            code+=bytes.fromhex('85db');to_loop.append(len(code));code+=b'\x74\x00'
            code+=b'\x8b\x3d'+struct.pack('<I',self.mail+8)
            code+=bytes.fromhex('85ff750147')
            loop=len(code)
            for branch in to_loop:code[branch+1]=loop-(branch+2)
            code+=bytes.fromhex('8bce')
            code+=b'\xe8'+struct.pack('<i',0x475350-(stub+len(code)+5))
            code+=b'\x4f'
            endings=[len(code)];code+=b'\x7e\x00'
            code+=bytes.fromhex('399e68080000');endings.append(len(code));code+=b'\x75\x00'
            code+=bytes.fromhex('83be2009000003');endings.append(len(code));code+=b'\x75\x00'
            code+=bytes.fromhex('83be4003000000');endings.append(len(code));code+=b'\x75\x00'
            code+=b'\xeb'+struct.pack('b',loop-(len(code)+2))
            end=len(code)
            for branch in endings:code[branch+1]=end-(branch+2)
            code+=bytes.fromhex('5b5f5ec3')
            self.mem.write(stub,bytes(code))
            k.FlushInstructionCache(self.h,stub,len(code))
            self.patch(pointer,struct.pack('<I',stub))
        elif self.mem.u32(pointer)!=stub:raise ValueError('Unexpected application update virtual method')
        self.mem.write(0x7794e2,b'\x00')
        self.mem.write(0x7794e3,b'\x00')
        self.patch(0x4753da,struct.pack('<I',20))
        self.mem.put(self.mail+8,speed)
        self.mem.put(self.app+0x4b4,10)
        return self.status()

    def read_snapshot(self,board,conveyor=False):
        from state import snapshot,StateError
        for attempt in range(5):
            if self.mem.u32(self.app+0x868)!=board:raise ValueError('Stale board')
            try:
                return snapshot(self.mem,board,str(board),conveyor=conveyor)
            except StateError as error:
                if 'pool changed or has inconsistent occupied count' not in str(error) or attempt==4:raise
                time.sleep(.01)

    def place(self,params):
        from state import snapshot
        s=self.status()
        if not s.get('paused') or s['scene']!=3:raise ValueError('Pause the active board first')
        b=s['board']
        conveyor=s['interaction']['conveyor']
        current=self.read_snapshot(b,conveyor)
        if str(params['expected_board_epoch'])!=str(b):raise ValueError('Stale board')
        row,col=int(params['row']),int(params['col'])
        if not 1<=row<=current['terrain']['playable_rows'] or not 1<=col<=9:raise ValueError('Invalid grid')
        card=next(c for c in current['cards'] if c['slot']==params['card_slot'])
        if not card['occupied'] or not card['ready']:raise ValueError('Card unavailable')
        if conveyor and params.get('expected_cards_revision')!=current['cards_revision']:
            raise ValueError('Stale conveyor cards')
        if not conveyor:
            check=b'\x68'+struct.pack('<I',card['type'])+b'\x68'+struct.pack('<I',row-1)
            check+=b'\x68'+struct.pack('<I',b)+b'\xb8'+struct.pack('<I',col-1)
            reason=self.native(check,0x4239a0,settle=0,expected_board=b)['native_result']
            if reason!=0:
                raise ValueError('Native placement rejected, reason %d'%reason)
        bank=self.mem.u32(b+0x15c)
        packet=bank+0x28+(card['slot']-1)*0x50
        body=b'\xc6\x05'+struct.pack('<I',b+0x17c)+b'\x00'
        body+=b'\x68'+struct.pack('<I',packet)+b'\xb8'+struct.pack('<I',0x4b4320)+b'\xff\xd0'
        body+=b'\xc6\x05'+struct.pack('<I',b+0x17c)+b'\x01'
        self.native(body,None,settle=0,expected_board=b)
        if self.mem.i32(self.mem.u32(b+0x150)+0x30)!=1:raise ValueError('Native card selection failed')
        x=80+(col-1)*80
        background=current['background_type']
        y=120+(row-1)*85 if background in (2,3) else 130+(row-1)*100
        if background in (4,5):y=120+(row-1)*85+max(0,5-col)*20
        self.call('click_board',dict(x=x,y=y,expected_board_epoch=b))
        after=self.call('get_state',{})
        pool_name='zombies' if s['mode'] in range(61,71) else 'plants'
        previous={p['id'] for p in current[pool_name]}
        old_health={p['id']:p['hp'] for p in current['plants'] if p['type'] in (3,23,30) and p['type']==card['type']}
        repaired=pool_name=='plants' and any(p['id'] in old_health and p['hp']>old_health[p['id']] for p in after.get('plants',[]))
        if not repaired and not any(p['id'] not in previous for p in after.get(pool_name,[])):
            self.call('click_board',dict(x=0,y=0,button='right',expected_board_epoch=b))
            raise ValueError('Native planting input did not create a plant')
        return after


if __name__=='__main__':
    import sys
    from discovery import enumerate_games
    pid=os.environ['PVZ_LEGACY_PID']
    if pid=='auto':
        games=[g for g in enumerate_games() if Path(g['game'])==GAME]
        if len(games)!=1:raise ValueError('Open exactly one game matching PVZ_GAME_PATH; run agent_cli.py doctor')
        pid=games[0]['pid']
    ctl=Legacy(int(pid))
    for line in sys.stdin:
        try:
            request=json.loads(line)
            from pvz import exclusive
            with exclusive():
                result=ctl.call(request['method'],request.get('params',{}))
            print(json.dumps(dict(id=request['id'],result=result)),flush=True)
        except Exception as error:
            print(json.dumps(dict(id=request.get('id'),error=dict(code='LEGACY_ERROR',message=str(error)))),flush=True)
