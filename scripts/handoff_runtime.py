"""Shared portable paths and an MCP stdio client (standard library only)."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading

GAME_SHA256='c04c524c6a3720bce00b7f2900c61d5810534dabf9926641c12921f53ac29f8d'

def runtime_paths(root):
    bundled_node=root/'runtime/node/node.exe'
    bundled_python=root/'runtime/python/python.exe'
    node=os.environ.get('PVZ_NODE') or (str(bundled_node) if bundled_node.is_file() else shutil.which('node.exe') or shutil.which('node'))
    python=os.environ.get('PVZ_PYTHON') or (str(bundled_python) if bundled_python.is_file() else sys.executable)
    if not node:raise ValueError('Node.js is missing; install Node >=20.3 or set PVZ_NODE to node.exe')
    return Path(node),Path(python)

def load_config(root, game=None, pid=None, speed=None):
    config={'game':'../pvz-game-runtime/PlantsVsZombies-GOTY/PlantsVsZombies.exe','pid':'auto','speed':1}
    path=root/'config.local.json'
    if path.exists():config.update(json.loads(path.read_text(encoding='utf-8')))
    if game:config['game']=str(Path(game).expanduser().resolve())
    elif os.environ.get('PVZ_GAME_PATH'):config['game']=os.environ['PVZ_GAME_PATH']
    path=Path(config['game']).expanduser()
    config['game']=str((path if path.is_absolute() else root/path).resolve())
    if pid is not None:config['pid']=str(pid)
    if speed is not None:config['speed']=speed
    if not (config['pid']=='auto' or str(config['pid']).isdigit()):raise ValueError('pid must be auto or a current PID')
    if type(config['speed']) is not int or not 1<=config['speed']<=32:raise ValueError('speed must be an integer 1..32')
    (root/'state').mkdir(exist_ok=True)
    return config

def environment(root,config):
    _,python=runtime_paths(root)
    env=os.environ.copy()
    env.update(PVZ_GAME_PATH=config['game'],PVZ_LEGACY_PID=str(config['pid']),
        PVZ_BACKEND_PATH=str(root/'app/legacy_native.py'),PVZ_PYTHON=str(python),
        PVZ_DATA_DIR=str(root/'state/backend'),PVZ_SDK_ROOT=str(root/'node_modules'),
        PVZ_UPDATE_CHECK='0',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    return env

class MCP:
    def __init__(self,root,config):
        self.root=root;self.config=config;self.sequence=0;self.lines=queue.Queue()
    def __enter__(self):
        node,_=runtime_paths(self.root)
        self.err=open(self.root/'state/probe-errors.log','a',encoding='utf-8')
        self.process=subprocess.Popen([str(node),str(self.root/'app/mcp-server.mjs')],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.err,text=True,encoding='utf-8',
            env=environment(self.root,self.config),cwd=str(self.root))
        def reader():
            for line in self.process.stdout:self.lines.put(line)
            self.lines.put(None)
        threading.Thread(target=reader,daemon=True).start()
        self.request('initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'pvz-agent-cli','version':'1.0.0'}})
        self.process.stdin.write(json.dumps({'jsonrpc':'2.0','method':'notifications/initialized'})+'\n');self.process.stdin.flush()
        return self
    def request(self,method,params):
        self.sequence+=1;wanted=self.sequence
        self.process.stdin.write(json.dumps({'jsonrpc':'2.0','id':wanted,'method':method,'params':params})+'\n');self.process.stdin.flush()
        while True:
            try:line=self.lines.get(timeout=65)
            except queue.Empty:raise RuntimeError('MCP timed out; inspect state/probe-errors.log')
            if line is None:raise RuntimeError('MCP exited; inspect state/probe-errors.log')
            value=json.loads(line)
            if value.get('id')!=wanted:continue
            if 'error' in value:raise RuntimeError(value['error'])
            return value['result']
    def call(self,name,args=None):
        result=self.request('tools/call',{'name':name,'arguments':args or {}})
        if result.get('isError'):raise RuntimeError(result)
        return result.get('structuredContent',result)
    def __exit__(self,*exc):
        try:
            self.process.stdin.close()
            try:self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        finally:self.err.close()
