"""Run the dashboard locally; scans and imports stay on this device."""
import json
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import radar

LOCK = threading.Lock()
RUN = {'running':False,'error':''}


def worker():
    try:
        radar.scan()
    except Exception as exc:
        RUN['error'] = str(exc)
    finally:
        RUN['running'] = False
        LOCK.release()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(radar.ROOT/'docs'),**kwargs)

    def reply(self,data,code=200):
        body=json.dumps(data,ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urlsplit(self.path).path=='/api/status':
            return self.reply(RUN)
        if urlsplit(self.path).path=='/events.json':
            data=radar.read_data()
            events={e['id']:e for e in data['events']}
            events.update({e['id']:e for e in radar.private_events()})
            data['events']=list(events.values())
            return self.reply(data)
        super().do_GET()

    def do_POST(self):
        origin=self.headers.get('Origin','')
        if origin not in ('http://127.0.0.1:8765','http://localhost:8765'):
            return self.reply({'error':'Yêu cầu không đến từ dashboard.'},403)
        if not LOCK.acquire(blocking=False):
            return self.reply({'error':'Đang kiểm tra, vui lòng đợi.'},409)
        if self.path=='/api/scan':
            RUN.update(running=True,error='')
            threading.Thread(target=worker,daemon=True).start()
            return self.reply(RUN,202)
        try:
            if self.path!='/api/import':
                return self.reply({'error':'Không tìm thấy.'},404)
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=150000:
                return self.reply({'error':'Nội dung quá lớn hoặc trống.'},400)
            payload=json.loads(self.rfile.read(size))
            return self.reply(radar.import_post(payload))
        except (ValueError,TypeError) as exc:
            return self.reply({'error':str(exc)},400)
        finally:
            LOCK.release()


if __name__=='__main__':
    with ThreadingHTTPServer(('127.0.0.1',8765),Handler) as server:
        print('Campus Radar: http://127.0.0.1:8765')
        webbrowser.open('http://127.0.0.1:8765')
        server.serve_forever()
