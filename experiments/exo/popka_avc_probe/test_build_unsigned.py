import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from build_unsigned import ANDROID, validate_manifest

MANIFEST = Path(__file__).with_name("AndroidManifest.xml")


class ManifestTest(unittest.TestCase):
    def assert_rejected(self, change):
        root = ET.parse(MANIFEST).getroot()
        change(root)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "AndroidManifest.xml"
            ET.ElementTree(root).write(p)
            with self.assertRaises(ValueError):
                validate_manifest(p)

    def test_exact_manifest(self):
        validate_manifest(MANIFEST)

    def test_internet_rejected(self):
        self.assert_rejected(lambda r: ET.SubElement(r, "uses-permission", {ANDROID+"name": "android.permission.INTERNET"}))

    def test_admin_receiver_rejected(self):
        self.assert_rejected(lambda r: ET.SubElement(r[0], "receiver"))

    def test_home_intent_rejected(self):
        self.assert_rejected(lambda r: r[0][0][0][1].set(ANDROID+"name", "android.intent.category.HOME"))

    def test_usb_intent_rejected(self):
        self.assert_rejected(lambda r: r[0][0][0][0].set(ANDROID+"name", "android.hardware.usb.action.USB_ACCESSORY_ATTACHED"))

    def test_cleartext_rejected(self):
        self.assert_rejected(lambda r: r[0].set(ANDROID+"usesCleartextTraffic", "true"))

    def test_backup_rejected(self):
        self.assert_rejected(lambda r: r[0].set(ANDROID+"allowBackup", "true"))

    def test_debuggable_rejected(self):
        self.assert_rejected(lambda r: r[0].set(ANDROID+"debuggable", "true"))

    def test_extra_activity_rejected(self):
        self.assert_rejected(lambda r: ET.SubElement(r[0], "activity"))


if __name__ == "__main__":
    unittest.main()
