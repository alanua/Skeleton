import hashlib

import pytest

from scripts.exo_panel_footer_version_v15 import TransformError, rollback, stage, transform


LIVE_SHAPE = b"""<!doctype html>
<html><body>
<footer id="exo-footer-signature">Metro - updated 0m ago</footer>
<script>
(function () {
  var started = Date.now();
  function updateFooter() {
    var minutes = Math.floor((Date.now() - started) / 60000);
    document.getElementById('exo-footer-signature').textContent = 'Metro - updated ' + minutes + 'm ago';
  }
  window.setInterval(updateFooter, 60000);
}());
</script>
</body></html>
"""


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def rendered_text(value: bytes, elapsed_ms: int) -> str:
    text = value.decode()
    minutes = elapsed_ms // 60000
    if elapsed_ms == 0:
        return text.split('<footer id="exo-footer-signature">', 1)[1].split("</footer>", 1)[0]
    timer_prefix = ".textContent = '"
    expression = text.split(timer_prefix, 1)[1].split(";", 1)[0]
    literal_prefix, literal_suffix = expression.split("' + minutes + '")
    return literal_prefix + str(minutes) + literal_suffix.rstrip("'")


def test_initial_and_dynamic_footer_text_after_60_seconds():
    result = transform(LIVE_SHAPE, digest(LIVE_SHAPE))

    assert rendered_text(result, 0) == "Metro v1.5 - updated 0m ago"
    assert rendered_text(result, 60000) == "Metro v1.5 - updated 1m ago"
    assert b"const " not in result and b"let " not in result and b"=>" not in result


def test_rejects_hash_mismatch_and_ambiguous_anchor():
    with pytest.raises(TransformError, match="SHA-256 mismatch"):
        transform(LIVE_SHAPE, "0" * 64)
    ambiguous = LIVE_SHAPE.replace(b"</body>", b'<div id="exo-footer-signature">Metro</div></body>')
    with pytest.raises(TransformError, match="expected one footer element"):
        transform(ambiguous, digest(ambiguous))


def test_separate_stage_is_idempotent_and_source_is_unchanged(tmp_path):
    source = tmp_path / "live.html"
    output = tmp_path / "staged.html"
    source.write_bytes(LIVE_SHAPE)

    assert stage(source, output, digest(LIVE_SHAPE)) == "staged"
    assert stage(source, output, digest(LIVE_SHAPE)) == "unchanged"
    assert source.read_bytes() == LIVE_SHAPE


def test_refuses_to_overwrite_a_different_staged_output(tmp_path):
    source = tmp_path / "live.html"
    output = tmp_path / "staged.html"
    source.write_bytes(LIVE_SHAPE)
    output.write_text("operator data")

    with pytest.raises(TransformError, match="different content"):
        stage(source, output, digest(LIVE_SHAPE))
    assert output.read_text() == "operator data"


def test_refuses_a_staged_output_symlink(tmp_path):
    source = tmp_path / "live.html"
    target = tmp_path / "operator-data.html"
    output = tmp_path / "staged.html"
    source.write_bytes(LIVE_SHAPE)
    target.write_text("operator data")
    output.symlink_to(target)

    with pytest.raises(TransformError, match="symlink"):
        stage(source, output, digest(LIVE_SHAPE))
    assert target.read_text() == "operator data"


def test_rollback_is_hash_guarded_and_idempotent(tmp_path):
    output = tmp_path / "staged.html"
    output.write_bytes(b"staged output")

    with pytest.raises(TransformError, match="SHA-256 mismatch"):
        rollback(output, "0" * 64)
    assert rollback(output, digest(b"staged output")) == "removed"
    assert rollback(output, digest(b"staged output")) == "absent"
