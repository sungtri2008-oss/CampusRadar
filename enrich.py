"""Bounded public poster OCR and read-only registration-link checks."""
import concurrent.futures
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path
from html.parser import HTMLParser


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.allowed(newurl):
            raise ValueError('Chuyển hướng ngoài nguồn được phép')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_fetch(url, allowed, limit, user_agent, timeout=10):
    if not allowed(url):
        raise ValueError('Nguồn ngoài danh sách được phép')
    opener = urllib.request.build_opener(SafeRedirect(allowed))
    with opener.open(urllib.request.Request(url,headers={'User-Agent':user_agent}),timeout=timeout) as r:
        body = r.read(limit+1)
        if len(body)>limit:
            raise ValueError('Vượt giới hạn kích thước')
        return body, r.headers.get_content_type(), r.url


def allowed_by_robots(url, allowed, agent):
    parsed = urllib.parse.urlsplit(url)
    robot = urllib.robotparser.RobotFileParser()
    try:
        raw,_,_ = safe_fetch(f'{parsed.scheme}://{parsed.netloc}/robots.txt',allowed,500_000,agent)
        robot.parse(raw.decode('utf-8','replace').splitlines())
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return False
        robot.parse(['User-agent: *','Allow: /'])
    return robot.can_fetch(agent,url)


class PosterReader:
    def __init__(self, allowed, agent, cache=None, budget=12):
        self.allowed, self.agent = allowed, agent
        self.cache = dict(cache or {})
        self.remaining = budget
        self.lock = threading.Lock()
        self.command = shutil.which('tesseract')
        self.read = 0
        self.errors = 0

    def recognize(self, url):
        if not self.command or not self.allowed(url):
            return ''
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            if not self.remaining:
                return ''
            self.remaining -= 1
        try:
            if not allowed_by_robots(url,self.allowed,self.agent):
                return ''
            raw,mime,_ = safe_fetch(url,self.allowed,5_000_000,self.agent,12)
            if mime not in ('image/jpeg','image/png','image/webp','image/tiff'):
                return ''
            with tempfile.TemporaryDirectory() as directory:
                image=Path(directory)/'poster'
                image.write_bytes(raw)
                output=subprocess.run([self.command,str(image),'stdout','-l','vie+eng','--psm','11'],capture_output=True,timeout=25,check=True,encoding='utf-8',errors='replace')
            lines=output.stdout.splitlines()
            selected=set()
            for n,line in enumerate(lines):
                if re.search(r'\d{1,2}\s*[/.:h]\s*\d{1,2}|thời gian|địa điểm|đối tượng|đăng ký|minh chứng|ghi nhận|workshop|seminar|cuộc thi|hội thảo|https?://',line,re.I):
                    selected.update(range(max(0,n-1),min(len(lines),n+2)))
            text='\n'.join(lines[n] for n in sorted(selected))[:1500]
            text=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b|(?<!\d)(?:\+84|0)(?:[ .-]?\d){9,10}(?!\d)','[liên hệ trong bài gốc]',text)
            with self.lock:
                self.cache[key]=text
                self.read+=1
            return text
        except (OSError,ValueError,subprocess.SubprocessError,urllib.error.URLError):
            with self.lock:
                self.errors+=1
            return ''


FORM_DOMAINS={'forms.gle','docs.google.com','forms.office.com','forms.cloud.microsoft','forms.microsoft.com','bit.ly','1.org.vn','q.me-qr.com','link.hcmus.edu.vn','myaloha.vn','courses.hcmus.edu.vn'}


def form_allowed(url):
    p=urllib.parse.urlsplit(url)
    return (p.scheme=='https' and not p.username and not p.password and p.port in (None,443)
            and (p.hostname in FORM_DOMAINS or (p.hostname or '').endswith('.myaloha.vn')))


def form_state(body, final_url):
    class VisibleText(HTMLParser):
        def __init__(self):
            super().__init__(); self.skip=0; self.parts=[]
        def handle_starttag(self,tag,attrs):
            if tag in ('script','style','template'):
                self.skip+=1
        def handle_endtag(self,tag):
            if tag in ('script','style','template'):
                self.skip=max(0,self.skip-1)
        def handle_data(self,text):
            if not self.skip:
                self.parts.append(text)
    parser=VisibleText(); parser.feed(body.decode('utf-8','replace'))
    text=' '.join(parser.parts).lower()
    closed=('no longer accepting responses','not accepting responses','không còn chấp nhận câu trả lời','không còn nhận phản hồi','this form is currently not accepting responses','this form is closed','biểu mẫu này đã đóng','form này đã đóng')
    if any(x in text for x in closed):
        return 'closed'
    if 'accounts.google.com' in final_url or 'sign in to continue' in text or 'đăng nhập để tiếp tục' in text:
        return 'unknown'
    # A successful HTTP response confirms the URL is reachable, not that registration is open.
    return 'reachable'


def check_form(url, agent):
    try:
        if not form_allowed(url) or not allowed_by_robots(url,form_allowed,agent):
            return {'state':'unknown'}
        data,_,final = safe_fetch(url,form_allowed,1_500_000,agent)
        html=data.decode('utf-8','replace')
        title=re.search(r'<title[^>]*>(.*?)</title>',html,re.I|re.S)
        result={'state':form_state(data,final)}
        if title:
            from html import unescape
            name=' '.join(unescape(re.sub(r'<[^>]+>',' ',title.group(1))).split())[:180]
            if name and not re.fullmatch(r'(?:Google Forms|Microsoft Forms|Google Drive|Sign in|Google Accounts|Microsoft|Loading\.{0,3})',name,re.I):
                result['form_title']=name
        return result
    except urllib.error.HTTPError as exc:
        return {'state':'broken' if exc.code in (404,410) else 'unknown'}
    except (OSError,ValueError,urllib.error.URLError):
        return {'state':'unknown'}


def check_links(events, stamp, agent, maximum=12):
    links={}
    for e in events:
        if e['status'] not in ('active','urgent','closed_registration'):
            continue
        for link in e['links']:
            links.setdefault(link['url'],[]).append(link)
    # Unchecked and oldest checks rotate through the budget instead of starving later events.
    urls=sorted(links,key=lambda url:min(x.get('checked','') for x in links[url]))[:maximum]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for url,result in zip(urls,pool.map(lambda url:check_form(url,agent),urls)):
            for link in links[url]:
                link.pop('form_title',None)
                link.update(result,checked=stamp)
