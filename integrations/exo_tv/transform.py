"""Byte-preserving private transform. Manifest and inputs must remain private.

Produces review artifacts in a NEW directory; never overwrites live files.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path


class Refused(ValueError):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(data, before, after):
    if not before or data.count(before) != 1:
        raise Refused("anchor must occur exactly once")
    return data.replace(before, after, 1)


def clone_route(source, spec, method):
    """Keep every auth, body-limit and error-handling byte of the reviewed route."""
    old_path = f'/api/exo/metro/ha/{"state" if method == "GET" else "operations"}'
    new_path = old_path.replace('/ha/', '/tv/')
    if old_path not in source or new_path in source or 'ha_session(' not in source:
        raise Refused("route contract missing")
    if method == 'POST' and any(x not in source for x in ('ha_origin_ok(', 'X-EXO-CSRF', 'Content-Length', 'application/json')):
        raise Refused("POST guards missing")
    call = spec['call']
    if ('runtime.ha.' not in call or source.count(call) != 1):
        raise Refused("exact HA call required")
    names = [spec['token'], spec['csrf']]
    if method == 'POST':
        names.append(spec['body'])
    if any(not isinstance(n, str) or not n.isidentifier() for n in names):
        raise Refused("local variable names required")
    replacement = f"runtime.tv.{'state' if method == 'GET' else 'mutate'}(session_key({names[0]}), {names[1]}"
    if method == 'POST':
        replacement += f", {names[2]}"
    replacement += ')'
    clone = source.replace(old_path, new_path).replace(call, replacement)
    # Put clone first: avoids placing it after an HA block's unconditional return.
    return clone + source


def transform(server, html, manifest, client):
    if sha(server) != manifest['server_sha256'] or sha(html) != manifest['html_sha256']:
        raise Refused("input hash mismatch")
    if b'from ha_light_controls import ' not in server or b'LightControl' not in server or b'ControlError' not in server:
        raise Refused("light import missing")
    output = server
    for method in ('GET', 'POST'):
        spec = manifest[method]
        block = spec['block']
        output = replace_once(output, block.encode(), clone_route(block, spec, method).encode())
    # Exact reviewed private lifecycle insertion: no guessed runtime constructor.
    lifecycle = manifest['lifecycle']
    if ('runtime.tv' not in lifecycle['after'] or not lifecycle['before']
            or lifecycle['after'].count(lifecycle['before']) != 1):
        raise Refused("long-lived runtime.tv binding required")
    output = replace_once(output, lifecycle['before'].encode(), lifecycle['after'].encode())
    ast.parse(output)
    start = b'<script id="exo-tv-panel-client">'
    if html.count(start) != 1:
        raise Refused("client marker missing or ambiguous")
    offset = html.index(start) + len(start)
    end = html.find(b'</script>', offset)
    if end < 0 or b'<script' in html[offset:end]:
        raise Refused("client closing marker invalid")
    result = html[:offset] + b'\n' + client + b'\n' + html[end:]
    if sha(output) != manifest['output_server_sha256'] or sha(result) != manifest['output_html_sha256']:
        raise Refused("reviewed output hash mismatch")
    return output, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('server', type=Path)
    parser.add_argument('html', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_bytes())
    server, html = transform(args.server.read_bytes(), args.html.read_bytes(), manifest,
                             Path(__file__).with_name('client.js').read_bytes())
    args.output.mkdir(mode=0o700)  # refuses reuse, including symlinks
    (args.output / 'server.py').write_bytes(server)
    (args.output / 'panel.html').write_bytes(html)
    # Independent disk readback, not in-memory self-comparison only.
    if sha((args.output / 'server.py').read_bytes()) != manifest['output_server_sha256'] or sha((args.output / 'panel.html').read_bytes()) != manifest['output_html_sha256']:
        raise Refused('readback mismatch')
    print(json.dumps({'status': 'review_artifacts_ready'}))


if __name__ == '__main__':
    main()
