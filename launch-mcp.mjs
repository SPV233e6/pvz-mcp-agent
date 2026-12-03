// Portable stdio MCP entrypoint. No stdout except the child MCP protocol.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
const root=path.dirname(fileURLToPath(import.meta.url));
const local=path.join(root,'config.local.json');
const cfg=fs.existsSync(local)?JSON.parse(fs.readFileSync(local,'utf8')):{};
const game=process.env.PVZ_GAME_PATH||cfg.game||'../pvz-game-runtime/PlantsVsZombies-GOTY/PlantsVsZombies.exe';
const bundledPython=path.join(root,'runtime/python/python.exe');
const python=process.env.PVZ_PYTHON||(fs.existsSync(bundledPython)?bundledPython:'python.exe');
const env={...process.env,PVZ_GAME_PATH:path.resolve(root,game),PVZ_LEGACY_PID:String(process.env.PVZ_LEGACY_PID||cfg.pid||'auto'),
 PVZ_BACKEND_PATH:path.join(root,'app/legacy_native.py'),PVZ_PYTHON:python,
 PVZ_SDK_ROOT:path.join(root,'node_modules'),PVZ_DATA_DIR:path.join(root,'state/backend'),PVZ_UPDATE_CHECK:'0',PYTHONUTF8:'1',PYTHONIOENCODING:'utf-8'};
const child=spawn(process.execPath,[path.join(root,'app/mcp-server.mjs')],{cwd:root,env,stdio:'inherit',windowsHide:true});
child.on('error',error=>{process.stderr.write(error.message+'\n');process.exitCode=1;});
child.on('exit',code=>{process.exitCode=code??1;});
