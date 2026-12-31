"""手元で動く小さな Web サーバー(標準ライブラリのみ)。ブラウザで遊ぶ。

計算(時間を進める)は別スレッドで1週ずつ行い、そのあいだも画面からデータを読めるよう、
DB へのアクセスはロックで1週単位に区切る。
"""
import http.server
import json
import os
import shutil
import threading
import time
import traceback
import urllib.parse
import webbrowser

from . import api, browse, db, fanvote, hof, market, program, season, stats, world
from .model import World

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
SAVE_DIR = os.path.join(ROOT, 'save')
DEFAULT_SAVE = os.path.join(SAVE_DIR, 'keiba.db')
# Windows とそれ以外を同じ手元から使っても番号が重ならないように分けている
PORT = 8300 if os.name == 'nt' else 28300


class App:
    def __init__(self):
        self.lock = threading.RLock()
        self.w = None
        self.job = None          # dict(kind, total, done, log, stop)
        os.makedirs(SAVE_DIR, exist_ok=True)   # 起動時は開かない(画面でセーブを選ぶ)

    def open(self, path):
        with self.lock:
            if self.w is not None:
                self.close()
            self.w = World.load(path)
            self.w.con.close()
            self.w.con = db.connect(path, check_same_thread=False)
            hof.ensure(self.w)   # 前史の馬・まだ判定していない引退馬を顕彰馬の基準で判定(1回だけ)

    def close(self):
        with self.lock:
            if self.w is not None:
                self.w.flush(full=True)
                self.w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                self.w.con.close()
                self.w = None

    # ---- 長い処理 ----
    def start_job(self, kind, fn, total):
        if self.job and not self.job.get('finished'):
            raise RuntimeError('処理中です')
        job = dict(kind=kind, total=total, done=0, log=[], stop=False, finished=False, error=None)
        self.job = job

        def run():
            try:
                fn(job)
            except Exception as e:  # noqa: BLE001
                job['error'] = f'{type(e).__name__}: {e}'
                traceback.print_exc()
            finally:
                if self.w is not None:
                    with self.lock:
                        self.w.flush(full=True)
                job['finished'] = True
        threading.Thread(target=run, daemon=True).start()

    def advance(self, weeks):
        """weeks 週進める。"""
        def fn(job):
            w = self.w
            for i in range(weeks):
                if job['stop']:
                    break
                with self.lock:
                    season.finish_week(w, season.prepare_week(w))
                job['done'] = i + 1
                job['label'] = api.current_date(w)
        self.start_job('advance', fn, weeks)

    def weeks_until(self, target):
        w = self.w
        if target == 'year':
            return (52 - w.week) + 1 if w.week > 0 else 53
        if target == 'month':
            return 4
        return 1

    def new_game(self, seed, name):
        path = os.path.join(SAVE_DIR, name)

        def fn(job):
            self.close()
            for ext in ('', '-wal', '-shm'):
                if os.path.exists(path + ext):
                    os.remove(path + ext)
            def log(msg):
                job['log'].append(msg)
                job['done'] += 1
            w = world.new_world(path, seed, log=log)
            w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            w.con.close()
            self.open(path)
        self.start_job('new', fn, 30)

    def rename(self, old, new):
        """セーブの名前を変える(開いているセーブなら、閉じて変えてから開き直す)。"""
        src, dst = os.path.join(SAVE_DIR, old), os.path.join(SAVE_DIR, new)
        if not os.path.exists(src):
            raise ValueError(f'{old} がありません')
        if os.path.exists(dst):
            raise ValueError(f'{new} はすでにあります。別の名前にしてください')
        with self.lock:
            if self.job and not self.job.get('finished'):
                raise ValueError('時間を進めている間は名前を変えられません')
            was_open = self.w is not None and os.path.abspath(self.w.path) == os.path.abspath(src)
            if was_open:
                self.close()   # 書き出して接続も閉じる
            reopen = src
            try:
                for ext in ('', '-wal', '-shm'):
                    if os.path.exists(src + ext):
                        os.replace(src + ext, dst + ext)
                reopen = dst
            finally:
                if was_open:   # 途中で失敗しても、開いていたセーブは開き直す
                    self.open(reopen)

    def snapshot(self, name):
        if os.path.exists(os.path.join(SAVE_DIR, name)):
            raise ValueError(f'{name} はすでにあります。別の名前にしてください')
        with self.lock:
            self.w.flush(full=True)
            self.w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            dst = os.path.join(SAVE_DIR, name)
            shutil.copy(self.w.path, dst)
            return dst


APP = None


def _db_name(name):
    """ファイル名として使えるセーブ名(.db を付ける)。"""
    name = os.path.basename((name or '').strip())
    if not name or name in ('.db',) or any(c in name for c in '\\/:*?"<>|'):
        raise ValueError('セーブの名前が正しくありません(\\ / : * ? " < > | は使えません)')
    return name if name.endswith('.db') else name + '.db'


def save_info(path):
    """セーブを開かずに中身の要約を読む(読み取り専用)。"""
    import sqlite3
    name = os.path.basename(path)
    size, mtime = 0, 0.0
    for ext in ('', '-wal'):
        if os.path.exists(path + ext):
            st = os.stat(path + ext)
            size += st.st_size
            mtime = max(mtime, st.st_mtime)
    info = dict(file=name, size=size, mtime=mtime,
                modified=time.strftime('%Y/%m/%d %H:%M', time.localtime(mtime)) if mtime else '')
    try:
        con = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=2)
        try:
            meta = dict(con.execute("SELECT key, value FROM meta WHERE key IN ('year', 'week')"))
        finally:
            con.close()
    except sqlite3.Error:
        info['broken'] = True
        return info
    y, wk = int(meta.get('year') or 0), int(meta.get('week') or 0)
    if y:
        if wk > 0:
            sat = program.week_saturday(y, wk)
            info['date'] = f'{y}年{sat.month}月{sat.day}日の週まで'
        else:
            info['date'] = f'{y}年 開幕前'
    info['year'], info['week'] = y, wk
    return info


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self):
        """この画面からの要求だけを受け付ける(ほかのサイトのページから操作・閲覧されないように)。"""
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        if self.headers.get('Host', '').lower() not in hosts:
            return False
        origin = self.headers.get('Origin')   # ブラウザ以外からの要求には付かない
        return origin is None or origin.lower() in {f'http://{h}' for h in hosts}

    def do_GET(self):
        if not self._allowed():
            return self._send(403, dict(error='この画面以外からの操作は受け付けません'))
        u = urllib.parse.urlparse(self.path)
        if not u.path.startswith('/api/'):
            return self._static(u.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            self._send(200, self._api_get(u.path[5:], q))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._send(500, dict(error=str(e)))

    def do_POST(self):
        ctype = self.headers.get('Content-Type', '').split(';')[0].strip().lower()
        if not self._allowed() or ctype != 'application/json':
            self.close_connection = True   # 本文を読まずに断る
            return self._send(403, dict(error='この画面以外からの操作は受け付けません'))
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n) or b'{}')
        try:
            self._send(200, self._api_post(u.path[5:], body))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._send(500, dict(error=str(e)))

    def _static(self, path):
        if path in ('', '/'):
            path = '/index.html'
        fp = os.path.normpath(os.path.join(WEB, path.lstrip('/')))
        if not fp.startswith(WEB) or not os.path.isfile(fp):
            return self._send(404, b'not found', 'text/plain')
        ctype = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
                 '.svg': 'image/svg+xml'}.get(os.path.splitext(fp)[1], 'application/octet-stream')
        with open(fp, 'rb') as f:
            self._send(200, f.read(), ctype + '; charset=utf-8')

    def _api_get(self, ep, q):
        app = APP
        if ep == 'job':
            j = app.job
            if not j:
                return dict(job=None)
            return dict(job={k: v for k, v in j.items() if k != 'stop'} | dict(log=j['log'][-5:]))
        if ep == 'saves':
            cur = os.path.basename(app.w.path) if app.w else None
            files = [f for f in os.listdir(SAVE_DIR) if f.endswith('.db') and os.path.isfile(os.path.join(SAVE_DIR, f))]
            infos = [save_info(os.path.join(SAVE_DIR, f)) for f in files]
            infos.sort(key=lambda x: -x['mtime'])   # 最後に遊んだ順
            return dict(files=infos, current=cur)
        if app.w is None:
            return dict(no_world=True)
        with app.lock:
            w = app.w
            if ep == 'status':
                return api.status(w) | dict(save=os.path.basename(w.path))
            if ep == 'home':
                return dict(status=api.status(w), graded=api.recent_graded(w), news=api.news(w, 30))
            if ep == 'sales':
                return market.sales_list(w)
            if ep == 'catalog':
                return market.catalog(w, int(q['year']), q['key'], q)
            if ep == 'hof':
                return hof.page(w)
            if ep == 'fanvote':
                return fanvote.page(w, q.get('year'))
            if ep == 'calendar':
                return api.calendar(w, int(q.get('year', w.year)))
            if ep == 'day':
                return api.day(w, q['date'])
            if ep == 'race':
                return api.race(w, int(q['id']))
            if ep == 'race_card':
                return api.race_card(w, int(q['id']))
            if ep == 'horse':
                return api.horse(w, int(q['id']))
            if ep == 'search':
                return api.search(w, q.get('q', ''))
            if ep == 'search_options':
                return browse.search_options(w)
            if ep == 'find':
                return browse.search(w, q)
            if ep == 'person':
                return browse.person(w, int(q['id']))
            if ep == 'graded':
                return api.graded_history(w, q['name'])
            if ep == 'graded_list':
                return api.graded_list(w)
            if ep == 'leading':
                y = q.get('year')
                return stats.leading(w, q.get('kind', 'sire'), int(y) if y and y != 'all' else None)
            if ep == 'awards':
                return stats.awards_of(w, int(q['year']) if q.get('year') else None)
            if ep == 'records':
                return stats.records(w)
            if ep == 'sirelines':
                return api.sire_lines(w)
            if ep == 'sireline':
                return api.sire_line(w, int(q['id']))
            if ep == 'families':
                return api.families(w)
            if ep == 'family':
                return api.family(w, int(q['id']), q.get('mode', 'graded'))
        raise ValueError(f'unknown endpoint {ep}')

    def _api_post(self, ep, b):
        app = APP
        if ep == 'advance':
            weeks = int(b.get('weeks') or app.weeks_until(b.get('until', 'week')))
            app.advance(weeks)
            return dict(ok=True, weeks=weeks)
        if ep == 'stop':
            if app.job:
                app.job['stop'] = True
            return dict(ok=True)
        if ep == 'new':
            name = b.get('name') or 'keiba.db'
            if not name.endswith('.db'):
                name += '.db'
            if os.path.exists(os.path.join(SAVE_DIR, os.path.basename(name))) and not b.get('overwrite'):
                raise ValueError(f'{name} はすでにあります。別の名前にしてください')
            app.new_game(int(b.get('seed') or time.time() % 100000), os.path.basename(name))
            return dict(ok=True)
        if ep == 'snapshot':
            name = _db_name(b.get('name'))
            app.snapshot(name)
            return dict(ok=True, name=name)
        if ep == 'rename':
            old = os.path.basename(b['file'])
            new = _db_name(b.get('name'))
            app.rename(old, new)
            return dict(ok=True, name=new)
        if ep == 'load':
            app.open(os.path.join(SAVE_DIR, os.path.basename(b['file'])))
            return dict(ok=True)
        if ep == 'act':
            with app.lock:
                msg = act(app.w, b)
                app.w.flush()
                app.w.con.commit()
            return dict(ok=True, message=msg)
        if ep == 'settings':
            with app.lock:
                if 'show_all' in b:
                    app.w.show_all = bool(b['show_all'])
                    db.set_meta(app.w.con, 'show_all', int(app.w.show_all))
                if 'alpha_names' in b:
                    app.w.alpha_names = bool(b['alpha_names'])
                    db.set_meta(app.w.con, 'alpha_names', int(app.w.alpha_names))
                    app.w.con.commit()
            return dict(ok=True)
        raise ValueError(f'unknown endpoint {ep}')


def act(w, b):
    """画面からの操作(顕彰馬の追加・取り消し)。"""
    if b['action'] == 'hof_add':
        return hof.add(w, b['horse_id'], program.week_saturday(w.year, max(1, w.week)).isoformat())
    if b['action'] == 'hof_remove':
        return hof.remove(w, b['horse_id'])
    raise ValueError(f"unknown action {b['action']}")


def main():
    global APP
    APP = App()
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    url = f'http://127.0.0.1:{PORT}/'
    print(f'競馬シミュレーター: {url}  (終了は Ctrl+C)')
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        APP.close()
