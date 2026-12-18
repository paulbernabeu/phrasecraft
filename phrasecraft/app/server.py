"""Local app server (127.0.0.1 only): UI + JSON API + analysis queue. Usage: .venv/bin/python app/server.py [port]"""
import json, os, re, signal, subprocess, sys, tempfile, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)
import engine as EN

PY = sys.executable                 # the same Python (repo .venv in development, the app's own once installed)
UI = os.path.join(APP, 'ui')
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
        '.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.aiff': 'audio/aiff',
        '.aif': 'audio/aiff', '.ogg': 'audio/ogg', '.mp4': 'audio/mp4'}


class Queue:
    """analysis queue: one worker process at a time (CPU-bound, sequential on purpose)."""
    def __init__(self):
        self.lock = threading.Lock(); self.todo = []; self.proc = None
        self.cur = None; self.pct = 0; self.stage = ''; self.done = {}; self.started = None; self.batch = []
        try: self.times = json.load(open(EN.paths.STATS))[-50:]            # remembered across sessions
        except (OSError, ValueError): self.times = []

    QF = EN.paths.QUEUE

    def save(self):
        """remaining work on disk: resumable after a crash / reboot / app closed."""
        left = ([self.cur] if self.cur else []) + self.batch + self.todo
        try:
            if left: EN.paths.save_json(self.QF, left)
            elif os.path.exists(self.QF): os.unlink(self.QF)
        except OSError: pass

    def resumable(self):
        if self.proc or not os.path.exists(self.QF): return []
        try: return [p for p in json.load(open(self.QF)) if EN.analysis_state(p) != 'ok' and os.path.exists(p)]
        except (OSError, ValueError): return []

    def add(self, paths):
        with self.lock:
            known = set(self.todo) | set(self.batch) | ({self.cur} if self.cur else set())
            self.todo += [p for p in paths if p not in known]
            self.save()
            if not self.proc: threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        with self.lock:
            self.todo = []; self.batch = []
            if os.path.exists(self.QF): os.unlink(self.QF)
            if self.proc:   # worker + its demucs child (own process group)
                try: os.killpg(self.proc.pid, signal.SIGTERM)
                except ProcessLookupError: pass

    def run(self):
        while True:
            with self.lock:
                if not self.todo: self.proc = None; self.cur = None; self.save(); return
                batch, self.todo = self.todo[:], []; self.batch = batch[:]
                fd, lst = tempfile.mkstemp(suffix='.json'); os.write(fd, json.dumps(batch).encode()); os.close(fd)
                with open(os.path.join(EN.paths.LOGS, 'analyse.log'), 'a') as errlog:   # worker errors -> Journaux/analyse.log
                    self.proc = subprocess.Popen([PY, os.path.join(APP, 'worker.py'), lst], start_new_session=True,
                                                 stdout=subprocess.PIPE, stderr=errlog, text=True, cwd=EN.HERE)
                subprocess.Popen(['caffeinate', '-ims', '-w', str(self.proc.pid)])     # no sleep while analysing
                self.started = self.started or time.time()
            for line in self.proc.stdout:
                try: e = json.loads(line)
                except ValueError: continue
                if e['ev'] == 'start':
                    self.cur, self.pct, self.stage = e['path'], 0, 'décodage'
                    if e['path'] in self.batch: self.batch.remove(e['path'])
                elif e['ev'] == 'progress': self.pct, self.stage = e['pct'], e['stage']
                elif e['ev'] == 'done':
                    self.done[e['path']] = 'ok' if e['ok'] else 'error'
                    TO_CHECK.add(e['path'])          # crates checked once the batch is over (analysis never slowed)
                    if e['ok']:
                        self.times = (self.times + [e['seconds']])[-50:]
                        try: EN.paths.save_json(EN.paths.STATS, self.times)
                        except OSError: pass
                    self.cur = None; self.save()
            self.proc.wait(); os.unlink(lst)
            with self.lock:
                stopped = self.proc.returncode in (-signal.SIGTERM, -signal.SIGKILL)
                if self.cur: self.done[self.cur] = 'stopped' if stopped else 'error'; self.cur = None
                if not stopped:                   # worker crashed: the rest of the batch is marked, not silently lost
                    for p in self.batch: self.done.setdefault(p, 'error')
                self.batch = []

    def state(self):
        rec = sorted(self.times[-20:])                    # median of the last 20 analyses (robust to one slow track)
        avg = rec[len(rec) // 2] if rec else 23           # ~23 s per track on Apple silicon (Core ML Demucs) before any history
        left = len(self.todo) + len(self.batch) + (1 - self.pct / 100 if self.cur else 0)
        return dict(running=self.proc is not None or bool(self.todo), current=self.cur, pct=round(self.pct, 1), stage=self.stage,
                    queue=self.batch + self.todo, done=self.done, eta_s=round(left * avg), avg_s=round(avg),
                    avg_from=len(rec))


Q = Queue()
RETRAIN = dict(running=False, result=None, started=None, at=None, auto=False)
TO_CHECK = set()                                   # tracks analysed in the current batch, crates updated afterwards
WRITE = dict(running=False, done=0, total=0, result=None)
REFRESH = dict(running=False, done=0, total=0, reason=None, paths=[], result=None, at=0, ready_seen=[])


MAX_BODY = 20 << 20                # largest JSON body accepted (a write of thousands of tracks is far below)
# the page and its scripts only (no inline script, no other site): a stray name in a tag can never run as code
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' blob:; connect-src 'self' ipc: http://ipc.localhost; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'none'; form-action 'none'")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def trusted(self):
        """only the app's own page (or a local program) talks to the engine. A web page open in a browser cannot:
        another site name pointing at 127.0.0.1 (DNS rebinding) has the wrong Host, and the browser marks every
        request coming from another site (Sec-Fetch-Site), including another localhost port."""
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'): return False
        return self.headers.get('Sec-Fetch-Site') in (None, 'same-origin', 'none')

    def send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', len(b))
        self.end_headers(); self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if not 0 <= n <= MAX_BODY: raise ValueError('requête trop grande')
        return json.loads(self.rfile.read(n) or b'{}')

    def file(self, path, ctype):
        size = os.path.getsize(path); rng = self.headers.get('Range'); a, b = 0, size - 1
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
        if m:
            if m.group(1): a = int(m.group(1))
            if m.group(2): b = min(int(m.group(2)), size - 1)
            self.send_response(206); self.send_header('Content-Range', f'bytes {a}-{b}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', ctype); self.send_header('Accept-Ranges', 'bytes')
        if ctype.startswith('text/html'): self.send_header('Content-Security-Policy', CSP)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', b - a + 1); self.end_headers()
        with open(path, 'rb') as f:
            f.seek(a); left = b - a + 1
            while left > 0:
                ch = f.read(min(1 << 16, left))
                if not ch: break
                try: self.wfile.write(ch)
                except (BrokenPipeError, ConnectionResetError): return
                left -= len(ch)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if not self.trusted(): return self.send(dict(error=EN.tr('origine refusée')), 403)
        try:
            if u.path in ('/', '/index.html'): return self.file(os.path.join(UI, 'index.html'), MIME['.html'])
            if u.path.startswith('/ui/'):
                f = os.path.normpath(os.path.join(UI, u.path[4:]))
                if f.startswith(UI) and os.path.isfile(f): return self.file(f, MIME.get(os.path.splitext(f)[1], 'application/octet-stream'))
            if u.path == '/api/crates': return self.send(EN.crates())
            if u.path == '/api/new': return self.send(EN.rows(EN.new_tracks()))
            if u.path == '/api/progress':
                return self.send(dict(Q.state(), write=WRITE, serato=EN.serato_seen(),
                                      resumable=len(Q.resumable()), retrain=RETRAIN, refresh=REFRESH))
            if u.path == '/api/backups': return self.send(EN.backups())
            if u.path == '/api/version':
                return self.send(dict(app='PhraseCraft', version=EN.paths.VERSION, first_run=EN.FIRST_RUN or bool(EN.settings().get('guide_pending')), data_dir=EN.paths.DATA,
                                      serato=EN.SERATO, serato_ok=EN.paths.is_serato_library(EN.SERATO),
                                      free_gb=round(EN.free_gb(), 1)))
            if u.path == '/api/settings':
                return self.send(dict(EN.settings(), serato_found=EN.SERATO, serato_candidates=EN.paths.serato_candidates(), data_dir=EN.paths.DATA,
                                      cue_presets=EN.CN.PRESETS, cue_current=EN.CN.names(EN.settings())))
            if u.path == '/api/corrections': return self.send(EN.corrections())
            if u.path == '/api/phrasecraft_crates':
                d = EN._crate_state()
                return self.send(dict(counts={EN.CHECKS[k]: len(d[k]) for k in EN.CHECKS}, pending=d['pending'],
                                      on=EN.settings().get('serato_crates', True)))
            if u.path == '/api/learning':
                import learn
                return self.send(dict(learn.counts(), history=learn.history(), has_prev=learn.has_prev()))
            if u.path == '/api/preview':
                st = dict(k=int(q['start'][0]), auto=q.get('auto', ['0'])[0] == '1', move=q.get('move', ['0'])[0] == '1') if 'start' in q else None
                return self.send(EN.preview(q['path'][0], st))
            if u.path == '/api/pcm':                    # decoded track for sample-accurate playback in the preview
                p = q['path'][0]
                if os.path.splitext(p)[1].lower() in EN.AUDIO and os.path.isfile(p): return self.file(EN.preview_wav(p), 'audio/wav')
            if u.path == '/api/audio':
                p = q['path'][0]; ext = os.path.splitext(p)[1].lower()
                if ext in EN.AUDIO and os.path.isfile(p): return self.file(p, MIME.get(ext, 'application/octet-stream'))
            self.send(dict(error=EN.tr('introuvable')), 404)
        except Exception as ex:
            self.send(dict(error=EN.human_error(ex)), 500)      # plain French, never a raw '[Errno 2] ...'

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.trusted() or self.headers.get('Origin') not in (None, f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}', 'tauri://localhost'):
            return self.send(dict(error=EN.tr('origine refusée')), 403)
        try:
            d = self.body()
            if u.path == '/api/tracks':
                m = {}
                for c in d.get('crates', []): m.update({p: s for p, s in EN.crate_tracks([c]).items() if p not in m})
                return self.send(EN.rows(m))
            if u.path == '/api/status': return self.send(EN.rows({p: '' for p in d['paths']}))
            if u.path == '/api/analyse':
                if EN.free_gb() < EN.paths.MIN_FREE_GB:
                    return self.send(dict(error=EN.tr('Disque presque plein ({g} Go libres) : il faut au moins {m} Go pour analyser.',
                                                      g=f'{EN.free_gb():.1f}', m=f'{EN.paths.MIN_FREE_GB:.0f}')), 507)
                Q.add([p for p in d['paths'] if p.lower().endswith(EN.WRITABLE)]); return self.send(Q.state())
            if u.path == '/api/reveal':                 # open one of PhraseCraft's folders in the Finder
                d0 = {'data': EN.paths.DATA, 'logs': EN.paths.LOGS, 'backups': EN.paths.BACKUPS, 'serato': EN.SERATO}.get(d.get('what'))
                if d0 and os.path.isdir(d0): subprocess.run(['open', d0])
                return self.send({})
            if u.path == '/api/pick_serato':           # Finder folder picker: the _Serato_ folder, or the drive / folder holding it
                r = subprocess.run(['osascript', '-e', 'POSIX path of (choose folder with prompt "%s")' % EN.tr('Choisis le dossier _Serato_').replace('"', "'")],
                                   capture_output=True, text=True)
                if r.returncode: return self.send(dict(cancelled=True))       # closed without choosing
                f = r.stdout.strip().rstrip('/')
                f = next((x for x in (f, os.path.join(f, '_Serato_')) if EN.paths.is_serato_library(x)), None)
                if not f: return self.send(dict(error=EN.tr('Ce dossier n’est pas une bibliothèque Serato. Choisis le dossier _Serato_ (dans Musique, ou à la racine de ton disque externe).')))
                return self.send(dict(EN.save_settings(dict(serato_dir=f)), picked=f))
            if u.path == '/api/phrasecraft_crates':      # recompute everything (d['rebuild']) and/or write now
                r = EN.crates_rebuild() if d.get('rebuild') else EN.crates_sync(force=True)
                return self.send(r or {})
            if u.path == '/api/accept':                 # 'fine for me': the track leaves this PhraseCraft crate
                return self.send(EN.accept(d['path'], d['check']) or {})
            if u.path == '/api/reveal_track':          # show one track in the Finder
                p = d.get('path', '')
                if os.path.splitext(p)[1].lower() in EN.AUDIO and os.path.isfile(p): subprocess.run(['open', '-R', p])
                return self.send({})
            if u.path == '/api/wipe':                  # remove every hot cue (explicit user action, backed up)
                if EN.serato_open(): return self.send(dict(error=EN.tr('Serato est ouvert. Quitte-le, puis recommence.')), 409)
                return self.send(EN.wipe_cues(d['paths']))
            if u.path == '/api/welcomed': EN.FIRST_RUN = False; EN.save_settings(dict(guide_pending=False)); return self.send({})
            if u.path == '/api/stop': Q.stop(); return self.send(Q.state())
            if u.path == '/api/write':
                if WRITE['running']: return self.send(dict(error=EN.tr('Une écriture est déjà en cours.')), 409)
                if EN.serato_open(): return self.send(dict(error=EN.tr('Serato est ouvert. Quitte-le, puis recommence.')), 409)
                steps = (['grilles'] if d.get('fix_grid') else []) + ['préparation', 'écriture', 'caisses']
                WRITE.update(running=True, done=0, total=len(d['paths']), result=None, steps=steps, phase=steps[0],
                             phase_t=time.time(), started=time.time())
                def prog(k, n, ph):      # the UI shows the step, a bar and an estimate from the step's own pace
                    if ph != WRITE.get('phase'): WRITE.update(phase=ph, phase_t=time.time())
                    WRITE.update(done=k, total=n, now=time.time())
                def job():
                    try:
                        g = EN.write_grid(d['paths'], prog, crates=False) if d.get('fix_grid') else None
                        WRITE['result'] = EN.write(d['paths'], prog, d.get('starts'), d.get('auto_sure', False), d.get('exclude'))
                        if g: WRITE['result'].update(grids=g['written'], grid_backup=g.get('backup'))
                    except Exception as ex: WRITE['result'] = dict(error=EN.human_error(ex), raw=str(ex))
                    WRITE['running'] = False; EN._cache.clear()
                threading.Thread(target=job, daemon=True).start()
                return self.send(WRITE)
            if u.path == '/api/resume': Q.add(Q.resumable()); return self.send(Q.state())
            if u.path == '/api/forget': Q.stop(); return self.send({})
            if u.path == '/api/settings': return self.send(EN.save_settings(d))
            if u.path == '/api/retrain':
                if RETRAIN['running']: return self.send(dict(error=EN.tr('Déjà en cours.')), 409)
                start_retrain(); return self.send(RETRAIN)
            if u.path == '/api/revert_model':
                r = subprocess.run([PY, os.path.join(EN.HERE, 'learn.py'), '--revert'], capture_output=True, text=True, cwd=EN.HERE)
                EN._model.clear(); RETRAIN.update(result=EN.tr_learn((r.stdout.strip().splitlines() or ['?'])[-1]), at=time.time())
                return self.send(RETRAIN)
            if u.path == '/api/validate':               # 'START ?' -> 'START'
                if EN.serato_open(): return self.send(dict(error=EN.tr('Serato est ouvert. Quitte-le, puis recommence.')), 409)
                return self.send(EN.validate_starts(d['paths']))
            if u.path == '/api/grid':
                if EN.serato_open(): return self.send(dict(error=EN.tr('Serato est ouvert. Quitte-le, puis recommence.')), 409)
                return self.send(EN.write_grid(d['paths']))
            if u.path == '/api/undo':                   # whole backup, or only some of its tracks (d['paths'])
                if EN.serato_open(): return self.send(dict(error=EN.tr('Serato est ouvert. Quitte-le, puis recommence.')), 409)
                return self.send(EN.undo(d['dir'], d.get('paths')))
            if u.path == '/api/ready':                  # tracks whose grid is fine but still wait for their cues
                r = EN.awaiting_ready(); REFRESH['ready_seen'] = r; return self.send(r)
            if u.path == '/api/history': return self.send(EN.track_history(d['path']))      # writes of one track
            if u.path == '/api/backup_files': return self.send(EN.backup_files(d['dir']))
            if u.path == '/api/refuse': return self.send(EN.refuse(d['path'], d['ms'], d.get('on', True)))
            self.send(dict(error=EN.tr('introuvable')), 404)
        except Exception as ex:
            self.send(dict(error=EN.human_error(ex)), 500)      # plain French, never a raw '[Errno 2] ...'


PORT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8765
def start_retrain(auto=False):
    """learn.py in the background (~30 s; ~1 min more the first time after an update that changes the features): adopts the new START detector only if it does at least as well."""
    if RETRAIN['running']: return
    RETRAIN.update(running=True, result=None, started=time.time(), auto=auto)
    def job():
        r = subprocess.run([PY, os.path.join(EN.HERE, 'learn.py')], capture_output=True, text=True, cwd=EN.HERE)
        RETRAIN.update(running=False, result=EN.tr_learn((r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1]), at=time.time())
        EN._model.clear()
    threading.Thread(target=job, daemon=True).start()


def auto_learn():
    """every 5 min, when nothing else runs: retrain after learn.EVERY new validated STARTs. A detector the user trained
    with an earlier PhraseCraft (other features) is retrained on their STARTs at the first quiet moment, so what the
    app learnt from them is kept (until then the shipped detector proposes the STARTs)."""
    import learn
    def run():
        first = True
        while True:
            time.sleep(30 if first else 300)
            try:
                if Q.proc or Q.todo or WRITE['running'] or RETRAIN['running']: continue
                if (first and EN.start_model_outdated()) or learn.counts()['since_last'] >= learn.EVERY: start_retrain(auto=True)
                first = False
            except Exception: pass
    threading.Thread(target=run, daemon=True).start()


def _safe(fn, *a):
    try: return fn(*a)
    except Exception: return None


def refresh_changed(reason):
    """tracks of the PhraseCraft crates changed in Serato -> checked again, with a progress the UI shows (crates greyed,
    bar, then 'n fixed'), so the app never shows an old state without saying so. reason: 'démarrage' | 'serato'."""
    if _safe(EN.rules_changed): reason = 'règles'          # PhraseCraft's checks changed: everything once
    changed = _safe(EN.crates_changed) or []
    if changed:
        REFRESH.update(running=True, done=0, total=len(changed), reason=reason, paths=changed, result=None)
        try: r = EN.crates_watch(lambda k, n: REFRESH.update(done=k, total=n), changed)
        except Exception as ex: r = dict(error=EN.human_error(ex), raw=str(ex))
    else: r = None
    # tracks whose grid is now fine but which still wait for their cues: the UI offers 'Écrire maintenant'
    ready = _safe(EN.awaiting_ready) or []
    if r is None and set(ready) == set(REFRESH.get('ready_seen', [])): return      # nothing new to say
    REFRESH['ready_seen'] = ready
    r = dict(r or {}, checked=(r or {}).get('checked', 0), fixed=(r or {}).get('fixed', 0), still=(r or {}).get('still', 0))
    r['ready'] = ready
    REFRESH.update(running=False, result=r, at=time.time(), paths=[])


def crates_keeper():
    """PhraseCraft crates: full pass on first launch, changes made in Serato checked at once (start, Serato closed),
    then write what is pending as soon as Serato is closed."""
    def run():
        if not os.path.exists(EN.CRATES_F): _safe(EN.crates_rebuild)
        elif not EN.serato_open(): refresh_changed('démarrage')     # first thing, before the user trusts the crates
        was_open, last = EN.serato_open(), time.time()
        while True:
            time.sleep(1)
            now_open = EN.serato_seen()
            analysing = Q.proc or Q.todo
            if was_open and not now_open and not WRITE['running']:
                # Serato just quit and has rewritten its crates from memory (old content): put ours back at once.
                # A few file comparisons: negligible, so done even during an analysis.
                time.sleep(2); _safe(EN.crates_sync)
                if not analysing: refresh_changed('serato'); last = time.time()   # what was changed there, now
            was_open = now_open
            busy = analysing or WRITE['running'] or RETRAIN['running']
            if time.time() - last < (60 if not busy else 15): continue
            last = time.time()
            if not busy:                                   # nothing heavy runs during an analysis (never slowed)
                if TO_CHECK:
                    todo = list(TO_CHECK); TO_CHECK.clear(); _safe(EN.crates_update, todo)
                if not now_open: refresh_changed('serato')  # re-check tracks changed in Serato
                _safe(EN.crates_sync)
    threading.Thread(target=run, daemon=True).start()


def kill_orphans():
    """an analysis left running by a previous server (app closed mid-batch): stop it, the queue file resumes it."""
    r = subprocess.run(['pgrep', '-f', os.path.join(APP, 'worker.py')], capture_output=True, text=True)
    for pid in r.stdout.split():
        try: os.killpg(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, ValueError): pass


def watch_parent():
    """launched by PhraseCraft.app: stop the analysis and exit if the app disappears (even force-quit / crash)."""
    pid = int(os.environ.get('PHRASECRAFT_PARENT', '0') or 0)
    if not pid: return
    def run():
        while True:
            time.sleep(2)
            try: os.kill(pid, 0)
            except ProcessLookupError:
                Q.stop(); os._exit(0)
            except PermissionError: pass
    threading.Thread(target=run, daemon=True).start()


def no_sleep():
    """like Serato: while PhraseCraft is open the Mac does not go to sleep on its own (the screen may still turn off).
    macOS 'caffeinate' tied to the app's process: released as soon as the app quits, even after a crash."""
    pid = int(os.environ.get('PHRASECRAFT_PARENT', '0') or 0) or os.getpid()
    try: subprocess.Popen(['/usr/bin/caffeinate', '-i', '-w', str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: pass


if __name__ == '__main__':
    kill_orphans()
    watch_parent()
    no_sleep()
    auto_learn()
    crates_keeper()
    print(f'App : http://127.0.0.1:{PORT}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
