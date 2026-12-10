import http.client
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ambilight-dashboard'))
import ambilight_settings as settings
import server

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'settings.json'

    def test_defaults(self):
        self.assertEqual(settings.validate(settings.DEFAULTS), settings.DEFAULTS)
        self.assertEqual(settings.load(self.path)['revision'], 0)

    def test_validation(self):
        for key, value in [('CROP_WIDTH',1280),('EMA_ALPHA',0),('HUE_SHIFT',1.5),('SMART_DARK_MODE',1),('DARK_BRIGHTNESS_THRESHOLD',255),('SATURATION_BOOST',float('nan')),('video.algorithm','bad'),('YEELIGHT_BRIGHTNESS_MIN',101),('SYNC_TOKEN','no')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                settings.validate({**settings.DEFAULTS,key:value})

    def test_save_reset_rollback(self):
        changed = {**settings.DEFAULTS,'SATURATION_BOOST':1.3}
        first=settings.save('save',0,changed,self.path)
        self.assertEqual(first['revision'],1)
        self.assertEqual(settings.load(self.path)['current'],changed)
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError): settings.save('reset',0,path=self.path)
        self.assertEqual(settings.save('reset',1,path=self.path)['current'],settings.DEFAULTS)
        self.assertEqual(settings.save('rollback',2,path=self.path)['current'],changed)

    def test_symlink(self):
        self.path.symlink_to('/dev/null')
        with self.assertRaises(OSError): settings.load(self.path)

    def test_invalid_document(self):
        self.path.write_text('{}');self.path.chmod(0o600)
        with self.assertRaises(ValueError): settings.load(self.path)

    def test_engine_config_without_main(self):
        changed={**settings.DEFAULTS,'CROP_WIDTH':400,'video.ema':0.5,'PROCESS_FPS':20,'CAMERA_COLOR_CALIBRATION':True,'YEELIGHT_BLUE_PROTECTION':True}
        settings.save('save',0,changed,self.path)
        with patch.object(settings,'PATH',self.path),patch.dict(os.environ,{'SYNC_TOKEN':'test-fixture'}):
            engine=runpy.run_path(str(ROOT/'tv-yeelight-sync.py'),run_name='settings_test')
        self.assertEqual(engine['CROP'],(slice(60,155),slice(20,420)))
        self.assertEqual(engine['FRAME_INTERVAL'],1/20)
        self.assertTrue(engine['CAMERA_COLOR_CALIBRATION'])
        self.assertTrue(engine['YEELIGHT_BLUE_PROTECTION'])
        self.assertEqual(engine['HUE_COLOR_PROFILES']['video']['ema'],0.5)

    def test_http_auth_and_save(self):
        secret=Path(self.temp.name)/'token';secret.write_text('a'*40);secret.chmod(0o600)
        with patch.object(settings,'PATH',self.path),patch.object(server,'RESTART_SECRET_PATH',secret),patch.object(server,'HOST','127.0.0.1'):
            httpd=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            port=httpd.server_address[1]
            worker=threading.Thread(target=httpd.serve_forever,daemon=True);worker.start()
            try:
                with patch.object(server,'PORT',port):
                    def req(method,path,body=None,cookie=None,origin=True):
                        c=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
                        headers={'Content-Type':'application/json','X-Ambilight-Action':'1'}
                        if origin: headers['Origin']=f'http://127.0.0.1:{port}'
                        if cookie: headers['Cookie']=cookie
                        c.request(method,path,json.dumps(body) if body is not None else None,headers)
                        r=c.getresponse(); result=(r.status,json.loads(r.read()),r.getheader('Set-Cookie'));c.close();return result
                    endpoint='/api/maintenance/settings'
                    self.assertEqual(req('GET',endpoint)[0],403)
                    self.assertEqual(req('POST',endpoint,{'action':'reset','revision':0})[0],403)
                    status,_,cookie=req('POST','/api/maintenance/login',{'token':'a'*40})
                    self.assertEqual(status,200); cookie=cookie.split(';')[0]
                    self.assertEqual(req('GET',endpoint,cookie=cookie)[1]['document']['revision'],0)
                    self.assertEqual(req('POST',endpoint,{'action':'reset','revision':0},cookie,False)[0],403)
                    self.assertEqual(req('POST',endpoint,{'action':'save','revision':0,'values':settings.DEFAULTS},cookie)[0],200)
                    self.assertEqual(req('POST',endpoint,{'action':'reset','revision':0},cookie)[0],400)
            finally:
                httpd.shutdown();httpd.server_close();worker.join()

if __name__=='__main__': unittest.main(verbosity=2)
