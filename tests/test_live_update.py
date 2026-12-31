import hashlib, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pc"))
import frissites

class PatchTests(unittest.TestCase):
    def test_auto_stages_only_on_opt_in(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"RACEDESK_TELEPITES":d,"RACEDESK_ADAT":d,"RACEDESK_PREVIEW":"","LOCALAPPDATA":d}),patch.object(frissites.threading.Thread,"start"):
            f=frissites.Frissito("4.0.22")
            sha="7"*40
            f.jegyzek={"commit":sha,"forras":"https://raw.githubusercontent.com/snorbertsipos83-ux/RaceDesk-Engineer/"+sha+"/pc/","verzio":"4.0.23","fajlok":{"demo.py":{"sha256":hashlib.sha256(b"ok").hexdigest()}}}
            f.terv=(["demo.py"],[])
            with patch.object(frissites,"_letolt",return_value=b"ok") as download:
                self.assertFalse(f.frissit(False,True))
                download.assert_not_called()
                frissites.set_auto(True)
                self.assertTrue(f.frissit(False,True))
                self.assertTrue((Path(d)/"frissites_var/kesz.json").exists())
                self.assertFalse((Path(d)/"app/demo.py").exists())
                frissites.set_auto(False)
                self.assertFalse(frissites.auto_enabled())
if __name__=="__main__":unittest.main()
