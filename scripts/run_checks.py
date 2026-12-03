"""Source checks: no game attachment, actions or profile writes."""
import ast
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def main():
    files=list((ROOT/'app').glob('*.py'))+[ROOT/'normal_play.py',ROOT/'agent_cli.py']+list((ROOT/'scripts').glob('*.py'))
    for path in files:ast.parse(path.read_text(encoding='utf-8'),filename=str(path))
    print('Python syntax: %d files'%len(files),flush=True)
    env=os.environ.copy()
    env['PYTHONPATH']=os.pathsep.join([str(ROOT/'app'),str(ROOT/'tests')])
    subprocess.run([sys.executable,'-m','unittest','test_state','test_conveyor_visibility','test_portability'],cwd=str(ROOT),env=env,check=True)
    subprocess.run([sys.executable,str(ROOT/'normal_play.py'),'--help'],cwd=str(ROOT),check=True,stdout=subprocess.DEVNULL)

if __name__=='__main__':main()
