"""Build the isolated Popka AVC decoder probe. No signing or device access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ANDROID = "{http://schemas.android.com/apk/res/android}"
PACKAGE = "com.skeleton.exo.popka.avcprobe"
ACTIVITY = "com.popka.display.LocalProbeActivity"


def validate_manifest(path):
    root = ET.parse(path).getroot()
    if root.tag != "manifest" or root.get("package") != PACKAGE:
        raise ValueError("unexpected package")
    if len(root) != 1 or root[0].tag != "application":
        raise ValueError("unexpected permission or component")
    app = root[0]
    if app.get(ANDROID + "allowBackup") != "false" or app.get(ANDROID + "usesCleartextTraffic") != "false":
        raise ValueError("backup or cleartext policy mismatch")
    if app.get(ANDROID + "debuggable", "false") != "false":
        raise ValueError("debug mode is not needed")
    if len(app) != 1 or app[0].tag != "activity":
        raise ValueError("unexpected component")
    act = app[0]
    if act.get(ANDROID + "name") != ACTIVITY or act.get(ANDROID + "exported") != "true":
        raise ValueError("unexpected activity")
    if len(act) != 1 or act[0].tag != "intent-filter":
        raise ValueError("unexpected filter")
    filters = [(n.tag, n.get(ANDROID + "name")) for n in act[0]]
    if filters != [("action", "android.intent.action.MAIN"), ("category", "android.intent.category.LAUNCHER")]:
        raise ValueError("only a standard launcher intent is allowed")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(sample, expected_sha, output, sdk, jdk):
    root = Path(__file__).resolve().parent
    validate_manifest(root / "AndroidManifest.xml")
    if digest(sample) != expected_sha:
        raise ValueError("sample digest mismatch")
    if not 0 < sample.stat().st_size <= 64 * 1024 * 1024:
        raise ValueError("sample size outside bounds")
    output.mkdir(parents=True, exist_ok=False)
    bt = sdk / "build-tools/34.0.0"
    jar = sdk / "platforms/android-34/android.jar"
    env = dict(os.environ, JAVA_HOME=str(jdk), PATH=str(jdk / "bin") + ":" + os.environ["PATH"])
    def run(*args, capture=False):
        return subprocess.run([str(x) for x in args], env=env, check=True, timeout=60, text=True, capture_output=capture)
    assets = output / "assets"
    assets.mkdir()
    shutil.copyfile(sample, assets / "sample.h264")
    classes = output / "classes"
    classes.mkdir()
    dex = output / "dex"
    dex.mkdir()
    base = output / "base.apk"
    run(bt / "aapt2", "link", "-o", base, "-I", jar, "--manifest", root / "AndroidManifest.xml", "--min-sdk-version", "25", "--target-sdk-version", "34", "--version-code", "1", "--version-name", "0.1-local-avc", "-A", assets)
    run(jdk / "bin/javac", "-source", "8", "-target", "8", "-bootclasspath", jar, "-classpath", bt / "core-lambda-stubs.jar", "-encoding", "UTF-8", "-d", classes, *sorted((root / "src").rglob("*.java")))
    tests = output / "tests"
    tests.mkdir()
    run(jdk / "bin/javac", "-classpath", str(classes) + ":" + str(jar), "-d", tests, root / "SplitTest.java")
    run(jdk / "bin/java", "-classpath", str(tests) + ":" + str(classes) + ":" + str(jar), "com.popka.display.SplitTest", assets / "sample.h264")
    run(bt / "d8", "--release", "--min-api", "25", "--lib", jar, "--output", dex, *sorted(classes.rglob("*.class")))
    with zipfile.ZipFile(base, "a") as z:
        info = zipfile.ZipInfo("classes.dex", (2000, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, (dex / "classes.dex").read_bytes())
    apk = output / "Popka-AVC-local-probe-unsigned.apk"
    run(bt / "zipalign", "-f", "4", base, apk)
    run(bt / "zipalign", "-c", "4", apk)
    permissions = run(bt / "aapt2", "dump", "permissions", apk, capture=True).stdout
    if "uses-permission" in permissions:
        raise ValueError("unexpected Android permission in output")
    tree = run(bt / "aapt2", "dump", "xmltree", apk, "--file", "AndroidManifest.xml", capture=True).stdout
    if "minSdkVersion(0x0101020c)=25" not in tree or any(x in tree for x in ("android.intent.category.HOME", "USB_ACCESSORY_ATTACHED", "DEVICE_ADMIN_ENABLED")):
        raise ValueError("unexpected binary manifest")
    evidence = {"unsigned_apk_sha256": digest(apk), "bytes": apk.stat().st_size, "sample_sha256": expected_sha, "min_sdk": 25, "permissions": [], "split_test": "90 contiguous access units PASS", "runtime": "not tested"}
    (output / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample", required=True, type=Path)
    p.add_argument("--sample-sha256", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--android-sdk", required=True, type=Path)
    p.add_argument("--java-home", required=True, type=Path)
    a = p.parse_args()
    build(a.sample.resolve(), a.sample_sha256, a.output.resolve(), a.android_sdk.resolve(), a.java_home.resolve())
