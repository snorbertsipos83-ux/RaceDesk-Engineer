import sys,os,time,zipfile,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pc'))
import lmu_telemetria as lmu

class ExportTest(unittest.TestCase):
    def test_export(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'UserData/Telemetry'
            d.mkdir(parents=True)
            a,b=[d/f'Spa_P_2026-12-15T10_12_{s}Z.duckdb' for s in ('01','55')]
            wal=Path(str(a)+'.wal')
            def export(f):
                return lmu.export(f.name,{'lmu_mappa':t},t)
            def old(f):
                os.utime(f,(time.time()-80,)*2)
            for f in (a,b,wal):
                f.write_bytes(f.name.encode())
            self.assertEqual(export(a)['err'],'fut')
            old(a)
            self.assertEqual(export(a)['err'],'fut')
            old(wal)
            old(b)
            files=[a,b,a,b,a,b]
            with ThreadPoolExecutor(4) as pool:
                results=list(pool.map(export,files))
            self.assertEqual(len(set(z['fajl'] for z in results)),len(files))
            for f,z in zip(files,results):
                with zipfile.ZipFile(z['fajl']) as archive:
                    self.assertEqual(archive.read(f.name),f.read_bytes())
                    self.assertEqual(wal.name in archive.namelist(), f==a)
            self.assertFalse(list(Path(t).glob('*.resz')))
            with patch.dict(sys.modules,{'zipfile':None}):
                first,second=export(a),export(a)
                self.assertNotEqual(first['fajl'],second['fajl'])
                self.assertTrue((Path(first['fajl'])/wal.name).exists())

if __name__=='__main__':
    unittest.main()
