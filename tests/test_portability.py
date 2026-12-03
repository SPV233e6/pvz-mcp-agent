"""Source checkout configuration works without bundled runtime binaries."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('handoff_runtime',ROOT/'scripts/handoff_runtime.py')
runtime=importlib.util.module_from_spec(spec);spec.loader.exec_module(runtime)

class PortabilityTests(unittest.TestCase):
    def test_defaults_are_relative_to_root_not_cwd(self):
        with tempfile.TemporaryDirectory(prefix='pvz source with spaces ') as tmp,patch.dict(os.environ,{},clear=True):
            root=Path(tmp);cfg=runtime.load_config(root)
            self.assertEqual(Path(cfg['game']),root.parent/'pvz-game-runtime/PlantsVsZombies-GOTY/PlantsVsZombies.exe')
            self.assertEqual(cfg['speed'],1)

    def test_explicit_settings_override_local_and_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config.local.json').write_text(json.dumps({'game':'local.exe','speed':2}),encoding='utf-8')
            with patch.dict(os.environ,{'PVZ_GAME_PATH':str(root/'env.exe')}):
                cfg=runtime.load_config(root,game=str(root/'explicit.exe'),speed=3,pid='123')
            self.assertEqual(Path(cfg['game']),root/'explicit.exe');self.assertEqual(cfg['speed'],3);self.assertEqual(cfg['pid'],'123')

    def test_installed_runtime_fallback_and_environment_override(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{},clear=True),patch.object(runtime.shutil,'which',return_value='C:/Node/node.exe'):
            node,python=runtime.runtime_paths(Path(tmp))
            self.assertEqual(node,Path('C:/Node/node.exe'));self.assertEqual(python,Path(runtime.sys.executable))
            with patch.dict(os.environ,{'PVZ_NODE':'C:/Custom/node.exe','PVZ_PYTHON':'C:/Custom/python.exe'}):
                node,python=runtime.runtime_paths(Path(tmp))
                self.assertEqual(node,Path('C:/Custom/node.exe'));self.assertEqual(python,Path('C:/Custom/python.exe'))

    def test_invalid_speed_and_pid_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for speed in (0,33,True,1.5):
                with self.assertRaises(ValueError):runtime.load_config(Path(tmp),speed=speed)
            with self.assertRaises(ValueError):runtime.load_config(Path(tmp),pid='old pid')

if __name__=='__main__':unittest.main()
