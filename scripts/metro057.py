"""Offline, fail-closed Metro 057 source transformer. No I/O is performed."""


def _once(source: str, anchor: str, replacement: str) -> str:
    if source.count(anchor) != 1:
        raise ValueError("expected exactly one anchor: " + anchor)
    return source.replace(anchor, replacement, 1)


def transform(server: str, html: str) -> tuple[str, str]:
    server = _once(
        server,
        'urllib.parse.urlsplit(self.path).path!="/api/exo/metro/ha/operations"',
        'urllib.parse.urlsplit(self.path).path not in ("/api/exo/metro/ha/operations","/api/exo/metro/session/renew")',
    )
    anchor = '        try:self.reply(200,self.server.runtime.ha.mutate(token,body))'
    server = _once(server, anchor, '''        if urllib.parse.urlsplit(self.path).path=="/api/exo/metro/session/renew":
            if type(body) is not dict or body:
                self.reply(400,{"error":"expected empty object"});return
            rt=self.server.runtime
            with rt.lock:
                checked_token,checked_csrf=self.ha_session()
                if not token or checked_token!=token or checked_csrf!=csrf:
                    self.reply(401,{"error":"session unavailable"});return
                session=rt.sessions.get(session_key(token))
                now=time.time()
                if not session or not session.get("approved") or session.get("expires",0)<=now:
                    self.reply(401,{"error":"session unavailable"});return
                old_expiry=session["expires"]
                if old_expiry-now<72000:
                    session["expires"]=now+86400
                    try:rt.save_sessions()
                    except Exception:
                        session["expires"]=old_expiry
                        self.reply(500,{"error":"session renewal failed"});return
                self.reply(200,{"renewed":True},token)
            return
''' + anchor)
    anchor = 'function send(alias,action,value){var s=states[alias];if(pending[alias]||!connected||!fresh(s)||s.busy||!csrf)return;'
    html = _once(html, anchor, '''var brightnessQueue={};
function send(alias,action,value){var s=states[alias];if(!connected||!fresh(s)||!csrf){delete brightnessQueue[alias];return;}if(pending[alias]){if(action==='brightness')brightnessQueue[alias]={value:value,csrf:csrf};return;}if(s.busy){delete brightnessQueue[alias];return;}delete brightnessQueue[alias];''')
    anchor = "if(alias==='desk')deskMisses=0;failed[alias]=false;render();return;"
    html = _once(html, anchor, """if(alias==='desk')deskMisses=0;failed[alias]=false;var queued=brightnessQueue[alias];delete brightnessQueue[alias];render();if(queued&&queued.csrf===csrf&&connected&&fresh(states[alias])&&!states[alias].busy)send(alias,'brightness',queued.value);return;""")
    html = _once(html,
        'function release(){setTimeout(function(){slider._dragging=false;render();},80);}',
        'function release(){var generation=slider._dragGeneration;setTimeout(function(){if(generation!==slider._dragGeneration)return;slider._dragging=false;render();},80);}')
    html = _once(html, 'function start(){slider._dragging=true;}',
        'function start(){slider._dragGeneration=(slider._dragGeneration||0)+1;slider._dragging=true;}')
    anchor = 'window.setInterval(load,5000);window.setInterval(render,1000);'
    html = _once(html, anchor, '''var originalRender=render;
render=function(){for(var alias in brightnessQueue){if(Object.prototype.hasOwnProperty.call(brightnessQueue,alias)&&(!connected||!csrf||brightnessQueue[alias].csrf!==csrf||!fresh(states[alias])||failed[alias]))delete brightnessQueue[alias];}return originalRender.apply(this,arguments);};
var renewInflight=false;
function renewSession(){
 if(renewInflight||!connected||!csrf)return;
 var xhr=new XMLHttpRequest();renewInflight=true;
 function done(){renewInflight=false;}
 try{xhr.open('POST','/api/exo/metro/session/renew',true);xhr.timeout=30000;xhr.setRequestHeader('X-EXO-CSRF',csrf);xhr.setRequestHeader('Content-Type','application/json');xhr.onreadystatechange=function(){if(xhr.readyState===4)done();};xhr.onerror=done;xhr.ontimeout=done;xhr.onabort=done;xhr.send('{}');}catch(e){done();}
}
window.setInterval(renewSession,1800000);
''' + anchor)
    return server, html
