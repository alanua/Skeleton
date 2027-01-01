"""Public synthetic fixtures only; no live service or private source."""
import shutil
import subprocess
import unittest

from scripts.metro057 import transform


SERVER = '''def do_POST(self):
        if urllib.parse.urlsplit(self.path).path!="/api/exo/metro/ha/operations":return
        token,csrf=self.ha_session()
        body=self.body
        try:self.reply(200,self.server.runtime.ha.mutate(token,body))
        except Exception:self.reply(500,{})
'''
HTML = '''var states={desk:{busy:false}},pending={},connected=true,csrf='csrf',failed={},deskMisses=0;
function fresh(s){return !!s&&s.fresh!==false;}
var sent=[];
function render(){}
function load(){}
function send(alias,action,value){var s=states[alias];if(pending[alias]||!connected||!fresh(s)||s.busy||!csrf)return;pending[alias]=true;sent.push([alias,action,value]);}
function finish(alias){pending[alias]=false;if(alias==='desk')deskMisses=0;failed[alias]=false;render();return;}
var slider={};
function release(){setTimeout(function(){slider._dragging=false;render();},80);}
function start(){slider._dragging=true;}
window.setInterval(load,5000);window.setInterval(render,1000);
'''


class Metro057Tests(unittest.TestCase):
    def test_exact_anchors_and_no_partial_result(self):
        for server, html in [(SERVER * 2, HTML), (SERVER, HTML * 2),
                             (SERVER, HTML.replace('function start()', 'function other()'))]:
            with self.assertRaises(ValueError):
                transform(server, html)
        changed = transform(SERVER, HTML)
        with self.assertRaises(ValueError):
            transform(*changed)

    def handler(self, session, body=None, fail=False, checked=('token', 'csrf')):
        import threading
        import types
        import urllib.parse
        rt = types.SimpleNamespace(sessions={'key': session}, lock=threading.RLock())
        rt.saved = 0
        def save():
            rt.saved += 1
            if fail:
                raise OSError('synthetic failure')
        rt.save_sessions = save
        rt.ha = types.SimpleNamespace(mutate=lambda token, body: {'mutated': True})
        namespace = {'urllib': urllib, 'time': types.SimpleNamespace(time=lambda: 100000),
                     'session_key': lambda token: 'key'}
        exec(transform(SERVER, HTML)[0], namespace)
        replies = []
        calls = iter([('token', 'csrf'), checked])
        handler = types.SimpleNamespace(path='/api/exo/metro/session/renew?x=1',
            body={} if body is None else body, server=types.SimpleNamespace(runtime=rt),
            ha_session=lambda: next(calls), reply=lambda *args: replies.append(args))
        namespace['do_POST'](handler)
        return rt, replies

    def test_renewal_and_cookie_only_on_success(self):
        session = {'approved': True, 'expires': 100001}
        rt, replies = self.handler(session)
        self.assertEqual(session['expires'], 186400)
        self.assertEqual(rt.saved, 1)
        self.assertEqual(replies, [(200, {'renewed': True}, 'token')])
        rt, replies = self.handler(session)
        self.assertEqual(rt.saved, 0)
        self.assertEqual(replies[-1][2], 'token')

    def test_reject_and_rollback(self):
        for session in ({'approved': False, 'expires': 200000},
                        {'approved': True, 'expires': 100000}, {}):
            rt, replies = self.handler(session)
            self.assertEqual(replies[0][0], 401)
            self.assertEqual(len(replies[0]), 2)
            self.assertEqual(rt.saved, 0)
        for checked in [('other', 'csrf'), ('token', 'changed')]:
            _, replies = self.handler({'approved': True, 'expires': 100001}, checked=checked)
            self.assertEqual(replies[0][0], 401)
        for body in [[], {'extra': True}, '']:
            _, replies = self.handler({'approved': True, 'expires': 100001}, body=body)
            self.assertEqual(replies[0][0], 400)
        session = {'approved': True, 'expires': 100001}
        _, replies = self.handler(session, fail=True)
        self.assertEqual(session['expires'], 100001)
        self.assertEqual(replies, [(500, {'error': 'session renewal failed'})])

    @unittest.skipUnless(shutil.which('node'), 'Node required for synthetic ES5 execution')
    def test_browser_behaviour(self):
        script = '''var assert=require('assert'),timers=[],intervals=[];
var window={setInterval:function(fn,ms){intervals.push([fn,ms]);}};
function setTimeout(fn){timers.push(fn);}
var requests=[];
function XMLHttpRequest(){requests.push(this);this.headers={};}
XMLHttpRequest.prototype.open=function(method,url){this.method=method;this.url=url;};
XMLHttpRequest.prototype.setRequestHeader=function(k,v){this.headers[k]=v;};
XMLHttpRequest.prototype.send=function(body){this.body=body;};
''' + transform(SERVER, HTML)[1] + '''
send('desk','brightness',1);send('desk','brightness',2);send('desk','brightness',3);send('desk','toggle');
finish('desk');assert.deepStrictEqual(sent,[['desk','brightness',1],['desk','brightness',3]]);
send('desk','brightness',4);failed.desk=true;render();finish('desk');assert.equal(sent.length,2);
pending.desk=true;send('desk','brightness',5);connected=false;render();connected=true;finish('desk');assert.equal(sent.length,2);
pending.desk=true;send('desk','brightness',6);csrf='changed';finish('desk');assert.equal(sent.length,2);
start();release();start();timers.shift()();assert.equal(slider._dragging,true);
release();timers.shift()();assert.equal(slider._dragging,false);
renewSession();renewSession();assert.equal(requests.length,1);
assert.equal(requests[0].headers['X-EXO-CSRF'],'changed');assert.equal(requests[0].body,'{}');
requests[0].readyState=4;requests[0].onreadystatechange();renewSession();assert.equal(requests.length,2);
assert.equal(intervals[0][1],1800000);assert.equal(intervals[1][1],5000);assert.equal(intervals[2][1],1000);
'''
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
