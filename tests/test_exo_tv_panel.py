"""Synthetic only: never imports private Media or contacts Home Edge."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from integrations.exo_tv.adapter import Dispatch, OPERATION, PanelAdapter, Rejected, command, worker
from integrations.exo_tv.transform import Refused, clone_route, sha, transform

ROOT = Path(__file__).resolve().parents[1]
CLIENT = (ROOT / 'integrations/exo_tv/client.js').read_bytes()

GET = '''        if path == "/api/exo/metro/ha/state":
            token, csrf = self.ha_session()
            return runtime.ha.state()
'''
POST = '''        if path == "/api/exo/metro/ha/operations":
            token, csrf = self.ha_session()
            if not self.ha_origin_ok() or self.headers.get("X-EXO-CSRF") != csrf:
                raise ValueError("csrf")
            if self.headers.get("Content-Type") != "application/json":
                raise ValueError("type")
            if int(self.headers.get("Content-Length")) > 8192:
                raise ValueError("size")
            body = self.body
            return runtime.ha.mutate(body)
'''


def fixture():
    server = ('from ha_light_controls import LightControl,ControlError\n# unrelated π\nruntime = make_runtime()\nclass Handler:\n    def get(self, path):\n' + GET + '    def post(self, path):\n' + POST).encode()
    html = b'<div>unchanged\x00</div><script id="exo-tv-panel-client">old()</script><!--keep-->'
    manifest = dict(server_sha256=sha(server), html_sha256=sha(html),
                    lifecycle={'before': 'runtime = make_runtime()', 'after': 'runtime = make_runtime()\nruntime.tv = make_tv()'})
    for method, block, call in [('GET', GET, 'runtime.ha.state()'), ('POST', POST, 'runtime.ha.mutate(body)')]:
        manifest[method] = dict(block=block, call=call, token='token', csrf='csrf', body='body')
    expected = server
    for method in ('GET', 'POST'):
        spec = manifest[method]
        expected = expected.replace(spec['block'].encode(), clone_route(spec['block'], spec, method).encode())
    expected = expected.replace(b'runtime = make_runtime()', manifest['lifecycle']['after'].encode())
    expected_html = html.replace(b'old()', b'\n' + CLIENT + b'\n')
    manifest.update(output_server_sha256=sha(expected), output_html_sha256=sha(expected_html))
    return server, html, manifest


def test_transform_preserves_unrelated_bytes_and_refuses_drift():
    server, html, manifest = fixture()
    result, page = transform(server, html, manifest, CLIENT)
    assert GET.encode() in result and POST.encode() in result
    assert '# unrelated π'.encode() in result
    assert page.startswith(b'<div>unchanged\x00</div>') and page.endswith(b'<!--keep-->')
    for s, h in [(server + b' ', html), (server, html + b' ')]:
        with pytest.raises(Refused): transform(s, h, manifest, CLIENT)
    broken = copy.deepcopy(manifest)
    broken['GET']['block'] = 'missing'
    with pytest.raises(Refused): transform(server, html, broken, CLIENT)
    broken = copy.deepcopy(manifest)
    broken['output_html_sha256'] = '0' * 64
    with pytest.raises(Refused): transform(server, html, broken, CLIENT)
    with pytest.raises(Refused): transform(result, page, manifest, CLIENT)


def handler():
    server, html, manifest = fixture()
    result, _ = transform(server, html, manifest, CLIENT)
    # Synthetic import removed only in test; nothing private is loaded.
    source = result.decode().split('\n', 1)[1]
    calls = []
    tv = SimpleNamespace(state=lambda *a: calls.append(a), mutate=lambda *a: calls.append(a))
    namespace = dict(make_runtime=lambda: SimpleNamespace(tv=None), make_tv=lambda: tv,
                     session_key=lambda token: 'a' * 64)
    exec(source, namespace)
    h = namespace['Handler']()
    h.ha_session = lambda: ('approved', 'csrf')
    h.ha_origin_ok = lambda: True
    h.headers = {'X-EXO-CSRF': 'csrf', 'Content-Length': '2', 'Content-Type': 'application/json'}
    h.body = {}
    return h, calls


def test_cloned_auth_guards():
    h, calls = handler()
    def denied(): raise ValueError('session')
    h.ha_session = denied
    for method, path in [(h.get, 'state'), (h.post, 'operations')]:
        with pytest.raises(ValueError): method('/api/exo/metro/tv/' + path)
    assert not calls
    for key, value in [('X-EXO-CSRF', 'wrong'), ('Content-Length', '8193'), ('Content-Type', 'text/plain')]:
        h, calls = handler(); h.headers[key] = value
        with pytest.raises(ValueError): h.post('/api/exo/metro/tv/operations')
        assert not calls
    h, calls = handler(); h.ha_origin_ok = lambda: False
    with pytest.raises(ValueError): h.post('/api/exo/metro/tv/operations')
    assert not calls
    h, calls = handler(); h.get('/api/exo/metro/tv/state'); h.post('/api/exo/metro/tv/operations')
    assert calls == [('a' * 64, 'csrf'), ('a' * 64, 'csrf', {})]


def payload(): return dict(action='playpause', media_context='opaque', request_id='synthetic_request_001')


def test_dispatch_exact_gateway_and_receipt_filter():
    calls, saved = [], []
    def gateway(request):
        calls.append(request)
        return SimpleNamespace(status='ok', node_id='home-edge-01', request_id=request['request_id'], exit_code=0, stdout='{"status":"sent"}')
    dispatch = Dispatch(lambda _: copy.deepcopy(OPERATION), lambda _: 'operator-approved', saved.append, gateway)
    assert dispatch(**payload()) == {'status': 'sent'}
    request = calls[0]
    assert request['argv'] == OPERATION['argv'] and request['mode'] == 'argv'
    assert request['node_id'] == 'home-edge-01' and request['execution_lane'] == 'routine_mutation'
    assert request['timeout_seconds'] == 15 and request['operator_approval_ref'] == 'operator-approved'
    assert request['idempotency_key'] == 'exo-tv:synthetic_request_001'
    assert json.loads(request['stdin_text']) == payload()
    assert 'opaque' not in json.dumps(saved)
    dispatch.read_operation = lambda _: {**OPERATION, 'argv': ['evil']}
    assert dispatch(**payload()) == {'status': 'rejected'} and len(calls) == 1
    dispatch.read_operation = lambda _: OPERATION; dispatch.approval = lambda _: None
    assert dispatch(**payload()) == {'status': 'rejected'} and len(calls) == 1


@pytest.mark.parametrize('output', ['secret', '{"status":"sent","title":"private"}', '{"status":"invalid"}'])
def test_dispatch_uncertain_no_disclosure(output):
    d = Dispatch(lambda _: OPERATION, lambda _: 'approved', gateway=lambda r: SimpleNamespace(status='ok', node_id='home-edge-01', request_id=r['request_id'], exit_code=0, stdout=output))
    assert d(**payload()) == {'status': 'uncertain'}


def test_worker_bounded_and_filtered():
    assert worker(json.dumps(payload()).encode(), lambda **_: {'status': 'sent', 'private': 'secret'}) == {'status': 'sent'}
    assert worker(b'x' * 8193, lambda **_: pytest.fail()) == {'status': 'rejected'}
    assert worker(b'{}', lambda **_: pytest.fail()) == {'status': 'rejected'}
    with pytest.raises(Rejected): command({**payload(), 'url': 'https://example.test'})
    with pytest.raises(Rejected): command({**payload(), 'action': 'seek', 'position_seconds': float('nan')})


def test_long_lived_remote_mode_switch_duplicate_and_session():
    built, actions = [], []
    remote = SimpleNamespace(mode='music')
    def factory(**kw): built.append(kw); return remote
    adapter = PanelAdapter(factory, 'registered-player', object(), lambda r, *_: {'mode': r.mode},
                           lambda r, *args, **kw: actions.append(kw) or {'status': 'sent'})
    assert adapter.state('a' * 64, 'csrf') == {'mode': 'music'}
    remote.mode = 'tv'
    assert adapter.state('a' * 64, 'csrf') == {'mode': 'tv'} and len(built) == 1
    assert built[0]['host'] == '127.0.0.1' and built[0]['port'] == 8100 and len(built[0]['context_secret']) == 32
    with pytest.raises(Rejected): adapter.state('', 'csrf')
    adapter.mutate('a' * 64, 'csrf', payload())
    with pytest.raises(Rejected): adapter.mutate('a' * 64, 'csrf', payload())
    assert len(actions) == 1


def test_transform_disk_readback_and_ambiguous_refusal():
    import hashlib
    import subprocess
    import sys
    import tempfile
    server, html, manifest = fixture()
    with tempfile.TemporaryDirectory(prefix='.exo-tv-synthetic-', dir=ROOT) as directory:
        private = Path(directory)
        (private / 'input.py').write_bytes(server)
        (private / 'input.html').write_bytes(html)
        (private / 'manifest.json').write_text(json.dumps(manifest))
        invocation = [sys.executable, '-m', 'integrations.exo_tv.transform',
                      str(private / 'manifest.json'), str(private / 'input.py'),
                      str(private / 'input.html'), str(private / 'review')]
        result = subprocess.run(invocation, cwd=ROOT, capture_output=True, text=True, check=True)
        assert json.loads(result.stdout) == {'status': 'review_artifacts_ready'}
        for name, key in [('server.py', 'output_server_sha256'), ('panel.html', 'output_html_sha256')]:
            with (private / 'review' / name).open('rb') as stream:
                assert hashlib.file_digest(stream, 'sha256').hexdigest() == manifest[key]
        assert subprocess.run(invocation, cwd=ROOT, capture_output=True).returncode != 0
        assert (private / 'input.py').read_bytes() == server
    ambiguous = html + b'<script id="exo-tv-panel-client"></script>'
    manifest['html_sha256'] = sha(ambiguous)
    with pytest.raises(Refused, match='ambiguous'):
        transform(server, ambiguous, manifest, CLIENT)


def test_uncertain_gateway_is_not_retried_and_writer_failure():
    calls = []
    def timeout(request): calls.append(request); raise TimeoutError('private exception')
    dispatch = Dispatch(lambda _: OPERATION, lambda _: 'approved', gateway=timeout)
    assert dispatch(**payload()) == {'status': 'uncertain'}
    assert len(calls) == 1
    def fail(_): raise RuntimeError('private writer')
    dispatch.write_receipt = fail
    assert dispatch(**payload()) == {'status': 'uncertain'}
