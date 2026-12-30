"""4.0.20: csak PC. A képernyő kizárólag ezen a gépen érhető el, telefonos és órás végpont nincs."""
import sys, unittest
from pathlib import Path
from unittest.mock import Mock, patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc"))
import pitwall


class CsakPC(unittest.TestCase):
    def test_csak_helyben_figyel(self):
        with patch.object(pitwall, "CsendesSzerver", return_value=Mock()) as sz:
            pitwall.szerver_inditas(8765, Mock(), {})
        self.assertEqual(sz.call_args[0][0], ("127.0.0.1", 8765))

    def test_nincs_telefonos_resz(self):
        prog = (ROOT / "pc/pitwall.py").read_text("utf8") + (ROOT / "pc/web/index.html").read_text("utf8")
        for szo in ("/pulzus", "pulzus_allapot", "RaceDeskRadio", "messageHandlers", "hrBlk"):
            self.assertNotIn(szo, prog)


if __name__ == "__main__":
    unittest.main()
