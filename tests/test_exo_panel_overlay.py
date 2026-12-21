import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.exo_panel_overlay import OverlayError, remove_overlay, transform


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/exo_panel_overlay"
MANIFEST = FIXTURE / "manifest.json"


class ExoPanelOverlayTest(unittest.TestCase):
    def stage(self, manifest=MANIFEST):
        temporary = tempfile.TemporaryDirectory()
        results = transform(manifest, temporary.name)
        return temporary, results

    def test_guarded_transform_and_final_css_order(self):
        temporary, results = self.stage()
        self.addCleanup(temporary.cleanup)
        panel = Path(results[0]["output"]).read_text()
        server = Path(results[1]["output"]).read_text()
        self.assertEqual(panel.count('data-exo-style="metro"'), 1)
        self.assertEqual(panel.count("theme.addEventListener('click'"), 1)
        self.assertEqual(panel.count("window.ExoAppearance.saveTheme(dark)"), 1)
        self.assertLess(server.index("server-final-css"), server.index("exo-appearance-overlay-css"))
        self.assertNotIn("fetch(", panel)
        self.assertNotIn("XMLHttpRequest", panel)

    def test_removal_is_byte_exact_and_idempotent_transform_rejected(self):
        temporary, results = self.stage()
        self.addCleanup(temporary.cleanup)
        for result, source in zip(results, (FIXTURE / "panel.html", FIXTURE / "server.py.txt")):
            candidate = Path(result["output"]).read_bytes()
            self.assertEqual(remove_overlay(candidate), source.read_bytes())
            with self.assertRaises(OverlayError):
                remove_overlay(candidate.replace(b"EXO_APPEARANCE_OVERLAY_END", b"BROKEN_END", 1))

    def test_hash_anchor_schema_and_duplicate_guards(self):
        data = json.loads(MANIFEST.read_text())
        cases = []
        bad_hash = json.loads(json.dumps(data)); bad_hash["inputs"][0]["sha256"] = "0" * 64; cases.append(bad_hash)
        bad_anchor = json.loads(json.dumps(data)); bad_anchor["operations"][0]["anchor"] = "missing"; cases.append(bad_anchor)
        bad_schema = json.loads(json.dumps(data)); bad_schema["schema"] = "unknown"; cases.append(bad_schema)
        for case in cases:
            with self.subTest(case=case.get("schema")):
                with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as stage:
                    path = Path(work) / "manifest.json"
                    case["fragments_dir"] = str(ROOT / "web/exo-appearance-overlay/fragments")
                    path.write_text(json.dumps(case))
                    with self.assertRaises(OverlayError): transform(path, stage)

    def test_duplicate_overlay_is_rejected_without_partial_output(self):
        data = json.loads(MANIFEST.read_text())
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as stage:
            duplicate = Path(work) / "panel.html"
            duplicate.write_bytes((FIXTURE / "panel.html").read_bytes() + b"<!-- EXO_APPEARANCE_OVERLAY_BEGIN:x -->\n")
            data["fragments_dir"] = str(ROOT / "web/exo-appearance-overlay/fragments")
            data["inputs"][0]["source"] = str(duplicate)
            data["inputs"][0]["sha256"] = hashlib.sha256(duplicate.read_bytes()).hexdigest()
            path = Path(work) / "manifest.json"; path.write_text(json.dumps(data))
            with self.assertRaises(OverlayError): transform(path, stage)
            self.assertEqual(list(Path(stage).iterdir()), [])

    def test_staging_must_be_empty_and_outputs_cannot_escape(self):
        with tempfile.TemporaryDirectory() as stage:
            (Path(stage) / "occupied").write_text("x")
            with self.assertRaises(OverlayError): transform(MANIFEST, stage)
        data = json.loads(MANIFEST.read_text()); data["inputs"][0]["output"] = "../escape"
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as stage:
            path = Path(work) / "manifest.json"; data["fragments_dir"] = str(ROOT / "web/exo-appearance-overlay/fragments"); path.write_text(json.dumps(data))
            with self.assertRaises(OverlayError): transform(path, stage)

    @unittest.skipUnless(shutil.which("node"), "Node is unavailable")
    def test_four_combinations_reload_storage_denial_and_one_listener(self):
        script = (ROOT / "web/exo-appearance-overlay/fragments/appearance.js").read_text().replace("<script>", "").replace("</script>", "")
        harness = r"""
const vm=require('vm'), code=process.argv[1];
function run(saved, denied) {
  let writes={}, listeners=0, root={className:'screen'}, buttons=['metro','glass'].map(x=>({v:x,a:{},getAttribute(k){return k==='data-exo-style'?this.v:null},setAttribute(k,v){this.a[k]=v}}));
  let store={getItem(k){if(denied)throw Error('denied');return saved[k]===undefined?null:saved[k]},setItem(k,v){if(denied)throw Error('denied');writes[k]=v;saved[k]=v}};
  let document={getElementById(){return root},querySelectorAll(){return buttons},addEventListener(n,f){if(n==='click')listeners++;this.click=f}};
  let context={window:{localStorage:store},document:document,RegExp:RegExp}; vm.runInNewContext(code,context);
  return {root:root,buttons:buttons,listeners:listeners,document:document,window:context.window,writes:writes};
}
for (const style of ['metro','glass']) for (const theme of ['light','dark']) { let saved={'exo.panel.style.v1':style,'exo.panel.theme.v1':theme}, r=run(saved,false); if((r.root.className.indexOf('exo-glass')>=0)!==(style==='glass'))throw Error('style'); if((r.root.className.indexOf('dark')>=0)!==(theme==='dark'))throw Error('theme'); if(r.listeners!==1)throw Error('listener'); let again=run(saved,false); if(again.listeners!==1)throw Error('reload listener'); }
let denied=run({},true); if(denied.root.className.indexOf('exo-glass')>=0||denied.root.className.indexOf('dark')>=0)throw Error('fallback');
"""
        subprocess.run(["node", "-e", harness, script], check=True, cwd=ROOT)

    def test_css_has_required_adaptive_and_legacy_contract(self):
        css = (ROOT / "web/exo-appearance-overlay/fragments/final.css").read_text()
        for forbidden in ("backdrop-filter", "display:grid", "var(", "min-width:560px"):
            self.assertNotIn(forbidden, css.replace("min-width:0", ""))
        self.assertIn("@media (max-width:767px)", css)
        self.assertIn("overflow-x:hidden", css)
        self.assertIn("transform:none", css)


if __name__ == "__main__":
    unittest.main()
