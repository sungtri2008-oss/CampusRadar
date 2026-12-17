"""Campus Radar: public university sources, conservative date extraction, durable snapshots."""
import argparse
import concurrent.futures
import copy
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from enrich import PosterReader, SafeRedirect, check_links
from drl import RULES, RUBRIC, classify

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'docs' / 'events.json'
PRIVATE_DATA = ROOT / '.private-events.json'
SOURCE_FILE = ROOT / 'sources.json'
TZ = dt.timezone(dt.timedelta(hours=7))
UA = 'CampusRadar/3.0 (student public event reader)'
EVENT_WORDS = r'cuoc thi|hoi thi|hoi thao|hoi nghi|workshop|talkshow|toa dam|chuong trinh|tham quan|ngay hoi|tinh nguyen|hien mau|khao sat|gop y|hien ke|sinh hoat|tap huan|bien ban|minh chung|dang ky|giao luu|hackathon|webinar|olympic|seminar|ky niem|hoat dong|training|contest|science fair|dien dan|thu moi|phat dong|phat trien nhan tai|thu thach|quyen gop|tu van|chuyen de|trao doi|trung bay|hoi cho|lanh dao tre|giai thuong|impact challenge|tuoi tre|tu hao|tuong niem|huy dong|trieu tap'
EXCLUDE = r'ket qua chinh thuc|ket qua du kien|tot nghiep|tuyen dung|lich thi|thoi khoa bieu|bao ve khoa luan|sau dai hoc|recap|tong ket|nhin lai|bao hiem|ket qua ren luyen|le be mac|ket qua cuoc thi|chuong trinh dao tao|muc thu hoc phi|thong bao thu hoc phi|dang ky hoc phan|chuong trinh tien si|hoc vien va ncs|danh sach (?:sinh vien|tham gia|diem danh|minh chung|tham quan)|\[ds\]|cuoi khoa|da to chuc|lich su dung phong hop|dang ky mua|ao blouse'
FORM_HOSTS = {'forms.gle','docs.google.com','forms.office.com','forms.cloud.microsoft','forms.microsoft.com','bit.ly','link.hcmus.edu.vn','myaloha.vn','courses.hcmus.edu.vn','1.org.vn','q.me-qr.com'}


def clean(s):
    return unicodedata.normalize('NFC',' '.join(html.unescape(html.unescape(s or '')).split()))


def fold(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower().replace('đ','d')) if unicodedata.category(c) != 'Mn')


def now():
    return dt.datetime.now(TZ)


def official(url):
    host = urllib.parse.urlsplit(url).hostname or ''
    return host in ('hcmus.edu.vn','uscihub.vn','www.uscihub.vn') or host.endswith('.hcmus.edu.vn')


def web_url(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme in ('https','http') and bool(p.hostname) and not p.username and not p.password


def candidate(title):
    title = fold(title).replace('-', ' ')
    if re.search(r'ket qua |danh sach |tong ket|nhin lai|recap|dat (?:\d+ |giai )|hoan thanh tuan|chuc mung', title) and not re.search(r'han (?:nop|phan hoi|khieu nai)|bo sung minh chung|nop minh chung',title):
        return False
    if re.search(r'hoc bong|tuyen sinh',title) and not re.search(r'thu moi|hoi thao|ky niem|tu van tuyen sinh|giao luu|ngay hoi',title):
        return False
    return bool(re.search(EVENT_WORDS, title) and not re.search(EXCLUDE, title))


class Page(HTMLParser):
    def __init__(self, content, content_only=False):
        super().__init__(convert_charrefs=True)
        self.parts, self.article, self.article_only, self.links, self.article_links, self.meta, self.images = [], [], [], [], [], {}, []
        self.skip = 0
        self.in_article = 0
        self.in_article_tag = 0
        self.content_only = content_only
        self.anchor = None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script','style','noscript','svg','nav','footer','header'):
            self.skip += 1
        if tag in ('main','article'):
            self.in_article += 1
        if tag == 'article':
            self.in_article_tag += 1
        if tag == 'meta':
            key = attrs.get('property') or attrs.get('name') or ''
            self.meta[key] = attrs.get('content','')
        if tag == 'a' and not self.skip:
            self.anchor = [attrs.get('href',''), [], bool(self.in_article_tag)]
        if tag == 'img' and not self.skip:
            src = attrs.get('data-src') or attrs.get('data-lazy-src') or attrs.get('src','')
            size = [int(re.match(r'\d+', attrs.get(k,'0') or '0').group()) if re.match(r'\d+', attrs.get(k,'0') or '0') else 0 for k in ('width','height')]
            if src and not any(0 < n < 220 for n in size) and not re.search(r'logo|icon|avatar|sprite|banner-header',fold(src)) and (self.content_only or self.in_article or re.search(r'poster|workshop|event|su.kien|thong.bao',fold(attrs.get('alt','')))):
                self.images.append(src)
        if tag in ('p','br','li','h1','h2','h3','div','tr') and not self.skip:
            self.parts.append('\n')
            if self.in_article:
                self.article.append('\n')
            if self.in_article_tag:
                self.article_only.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','svg','nav','footer','header'):
            self.skip = max(0, self.skip - 1)
        if tag in ('main','article'):
            self.in_article = max(0, self.in_article - 1)
        if tag == 'article':
            self.in_article_tag = max(0, self.in_article_tag - 1)
        if tag == 'a' and self.anchor:
            item = (self.anchor[0], clean(' '.join(self.anchor[1])))
            self.links.append(item)
            if self.anchor[2]:
                self.article_links.append(item)
            self.anchor = None

    def handle_data(self, data):
        if self.skip:
            return
        self.parts.append(data)
        if self.in_article:
            self.article.append(data)
        if self.in_article_tag:
            self.article_only.append(data)
        if self.anchor:
            self.anchor[1].append(data)

    def body(self):
        parts = self.article_only if len(clean(' '.join(self.article_only))) > 100 else self.article if len(clean(' '.join(self.article))) > 100 else self.parts
        body = '\n'.join(clean(x) for x in ' '.join(parts).splitlines() if clean(x))
        cut = re.search(r'(?im)^\s*(bài viết liên quan|tin liên quan|các tin khác|tin tức khác|có thể bạn quan tâm)\s*$',body)
        return body[:cut.start()] if cut else body

    def body_links(self):
        return self.article_links if len(clean(' '.join(self.article_only))) > 100 else self.links


class Fetcher:
    host_locks = {}
    host_times = {}
    shared_robots = {}
    guard = threading.Lock()
    def __init__(self):
        self.robots = {}
        self.last = {}

    def raw(self, url):
        url = urllib.parse.quote(url,safe=':/?&=%#@+;,$-_.!~*()')
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept':'text/html,application/xml,application/rss+xml,*/*;q=0.5'})
        opener = urllib.request.build_opener(SafeRedirect(lambda x:official(x) and web_url(x)))
        with opener.open(req, timeout=12) as response:
            if not official(response.url):
                raise ValueError('Chuyển hướng ra ngoài miền HCMUS')
            data = response.read(3_000_001)
            if len(data) > 3_000_000:
                raise ValueError('Trang vượt giới hạn kích thước')
            return data.decode('utf-8','replace')

    def fetch(self, url):
        if not official(url) or not web_url(url):
            raise ValueError('Nguồn ngoài HCMUS chưa được xác minh')
        p = urllib.parse.urlsplit(url)
        base = f'{p.scheme}://{p.netloc}'
        with self.guard:
            lock = self.host_locks.setdefault(base,threading.Lock())
        with lock:
            if base not in self.shared_robots:
                robot = urllib.robotparser.RobotFileParser()
                try:
                    robot.parse(self.raw(base+'/robots.txt').splitlines())
                except urllib.error.HTTPError as e:
                    if e.code == 404:
                        robot.parse(['User-agent: *','Allow: /'])
                    else:
                        raise ValueError(f'Không đọc được robots.txt (HTTP {e.code})') from e
                self.shared_robots[base]=robot
            robot=self.shared_robots[base]
            self.robots[base]=robot
            if not robot.can_fetch(UA, url):
                raise ValueError('robots.txt không cho phép')
            delay = robot.crawl_delay(UA) or robot.crawl_delay('*') or 1
            time.sleep(max(0, delay - (time.monotonic() - self.host_times.get(base, 0))))
            self.host_times[base] = time.monotonic()
            return self.raw(url)


DATE = re.compile(r'(?<![\d/])(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(20\d{2}))?(?![\d/])|(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s+(?:năm\s+)?(20\d{2}))?(?!\d)',re.I)
LABEL = re.compile(r'(?i)(?:\b(?:thời gian tính tích luỹ|thời gian tính tích lũy|thời gian|thời hạn|hạn|deadline|đến hết|kết thúc|nộp minh chứng|minh chứng|đăng ký|ứng tuyển|nộp hồ sơ|nhận hồ sơ|diễn ra|tổ chức|hoàn thành|nộp bài|nhận bài|mở đăng ký|bắt đầu|địa điểm|đối tượng|ghi nhận|hình thức|nội dung|cập nhật lần cuối|cập nhật|kỷ niệm|ban hành|công bố|thông báo kết quả|xác nhận dữ liệu|ngày đăng|ngày ký)\b)')


def extract_dates(body, published=None):
    records = []
    positions = []
    for hit in DATE.finditer(body):
        d,m,y = hit.groups()[:3] if hit.group(1) else hit.groups()[3:]
        inferred = not y
        if inferred:
            line = body[body.rfind('\n',0,hit.start())+1:body.find('\n',hit.end()) if '\n' in body[hit.end():] else len(body)]
            years = re.findall(r'(?<!\d)20\d{2}(?!\d)',line)
            if len(set(years)) == 1:
                y = years[0]
            elif published:
                try:
                    pub = dt.date.fromisoformat(published[:10])
                    y = pub.year + (1 if pub.month == 12 and int(m) == 1 else -1 if pub.month == 1 and int(m) == 12 else 0)
                except ValueError:
                    continue
            else:
                continue
        try:
            date = dt.date(int(y),int(m),int(d))
        except ValueError:
            continue
        before = body[max(0, hit.start()-145):hit.start()]
        # A field label from an unrelated preceding paragraph must not turn a date into a deadline.
        current_line = before.rsplit('\n',1)[-1]
        preceding = before[:len(before)-len(current_line)].rstrip().rsplit('\n',1)[-1]
        if LABEL.search(current_line) or re.search(r'\d{1,2}[/.-]\d{1,2}',preceding) or not preceding.endswith((':','：')):
            label_text=current_line
        else:
            label_text=preceding+' '+current_line
        after = body[hit.end():hit.end()+35]
        # Faculty article headers include a publication timestamp followed by GMT and views.
        if re.match(r'\s*[,–-]?\s*\d{1,2}:\d{2}\s*(?:GMT|UTC)\s*\+?\d',after,re.I):
            continue
        context = fold(label_text)
        after_label = fold(after).strip(' \n:–-')
        after_deadline=bool(re.match(r'(han (?:cuoi|nhan|nop)|deadline)',after_label))
        if re.match(r'(thong bao ket qua|xac nhan du lieu|cong bo ket qua)',after_label):
            continue
        # A plan number or publication date is not an event date.
        if re.search(r'(ke hoach so|thong bao so|quyet dinh so|ban hanh|ngay ky|cap nhat lan cuoi|ky niem|so \d+[-/]).{0,65}$',context) and not re.search(r'(thoi gian|dien ra|han dang ky|nop minh chung).{0,55}$',context):
            continue
        labels = list(LABEL.finditer(label_text))
        if after_deadline:
            kind='registration'
        elif not labels:
            if not re.search(r'(thu [2-7]|chu nhat|t[2-7])',fold(after)+fold(current_line)) and not re.search(r'(vong\s*\d|tuan\s*\d|dot\s*\d|tu\s*\d{1,2}\s*[/.-]|tu\s*\d{1,2}\s*(?:g|h|:))',fold(current_line)):
                continue
            kind = 'event'
        else:
            label = fold(labels[-1].group())
            near = fold(label_text[max(0, labels[-1].start()-55):])
            if label in ('dia diem','doi tuong','ghi nhan','hinh thuc','noi dung','cap nhat lan cuoi','cap nhat','ky niem','ban hanh','cong bo','thong bao ket qua','xac nhan du lieu','ngay dang','ngay ky'):
                continue
            if 'tich luy' in near and re.search(r'thoi gian tinh tich luy|han tich luy',near):
                kind='recognition_end'
            elif label in ('nop minh chung','minh chung') or (label in ('han','den het','hoan thanh','ket thuc') and 'minh chung' in near):
                kind = 'proof'
            elif label=='mo dang ky' or re.search(r'(mo (he thong|cong|form|dang ky)|du kien mo|se mo|bat dau nhan bai).{0,40}$',near):
                kind = 'registration_open'
            elif label in ('dang ky','ung tuyen','nop ho so','nhan ho so','thoi han','han','deadline','nop bai','nhan bai') or (label in ('den het','ket thuc','hoan thanh','bat dau') and re.search(r'dang ky|ung tuyen|nop ho so|nhan ho so|han|deadline|nop bai|nhan bai',near)):
                kind = 'registration'
            else:
                kind = 'event'
        # Capture only times close to the date; never invent a time.
        time_range=re.search(r'(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[-–—]\s*(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[,\s]*(?:(?:thứ\s+\w+|chủ nhật)[,\s]*)?(?:ngày\s*)?$',before,re.I)
        if not time_range:
            time_range=re.match(r'\s*[,–-]?\s*(?:lúc\s+)?(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[-–—]\s*(\d{1,2})\s*(?:g|h|:)\s*(\d{2})',after,re.I)
        clock = re.search(r'(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*(?:phút\s*)?[,\s]*(?:(?:thứ\s+\w+|chủ nhật)[,\s]*)?(?:ngày\s*)?$',before,re.I)
        if not clock:
            clock = re.match(r'\s*[,–-]?\s*(?:lúc\s+)?(\d{1,2})\s*(?:g|h|:)\s*(\d{2})',after,re.I)
        time_text = f'{int(clock.group(1)):02d}:{clock.group(2)}' if clock and int(clock.group(1))<24 and int(clock.group(2))<60 else ''
        evidence = clean(before[-100:] + hit.group() + after[:30])
        entry = {'date':date.isoformat(),'time':time_text,'kind':kind,'evidence':evidence,'inferred':inferred}
        if re.search(r'du kien.{0,40}$',context):
            entry['tentative']=True
        if time_range and int(time_range.group(1))<24 and int(time_range.group(2))<60 and int(time_range.group(3))<24 and int(time_range.group(4))<60:
            entry.update(time=f'{int(time_range.group(1)):02d}:{time_range.group(2)}',end_time=f'{int(time_range.group(3)):02d}:{time_range.group(4)}')
        if not any(x['date']==entry['date'] and x['kind']==kind for x in records):
            records.append(entry)
            positions.append((hit.start(),hit.end(),entry))
    # A two-date interval is one period, or a registration opening plus closing date.
    for (start_pos,start_end,start),(end_pos,end_end,end) in zip(positions,positions[1:]):
        gap=fold(body[start_end:end_pos])
        if len(gap)>70 or '\n' in gap or not re.fullmatch(r'\s*(?:[-–—]|den(?:\s+het)?|toi)\s*(?:(?:\d{1,2}\s*(?:g|h|:)\s*\d{2})\s*)?(?:ngay\s*)?',gap):
            continue
        if start['date']>end['date']:
            continue
        if start['kind'] in ('registration','registration_open') and end['kind'] in ('event','registration','registration_open'):
            start['kind']='registration_open'
            end['kind']='registration'
        elif start['kind']==end['kind']=='event':
            end['start_date']=start['date']
            if start.get('time'):
                end['start_time']=start['time']
            if end.get('time'):
                end['end_time']=end['time']
            end['evidence']=clean(body[max(0,start_pos-70):end_end+25])
            if start in records:
                records.remove(start)
    # Vietnamese shorthand such as 20 – 21/03/2027 supplies a start day only.
    for start_pos,_,entry in positions:
        if entry not in records or entry['kind']!='event' or entry.get('start_date'):
            continue
        hit=re.search(r'(?<![\d/])([0-3]?\d)\s*(?:[-–—]|và|đến)\s*$',body[max(0,start_pos-18):start_pos],re.I)
        if hit:
            end=dt.date.fromisoformat(entry['date'])
            try:
                begin=end.replace(day=int(hit.group(1)))
                if begin<end:
                    entry['start_date']=begin.isoformat()
            except ValueError:
                pass
    return records


def event_details(body):
    result = {}
    fields = {'location':r'địa điểm|nơi tổ chức', 'audience':r'đối tượng(?: tham gia| dự thi| ứng tuyển)?',
              'eligibility':r'điều kiện(?: tham gia| ứng tuyển| dự thi)?|yêu cầu(?: tham gia| ứng tuyển)?',
              'organizer':r'ban tổ chức|đơn vị tổ chức|đơn vị thực hiện', 'format':r'hình thức(?: tham gia| tổ chức| cuộc thi)?'}
    for key,pattern in fields.items():
        hit = re.search(r'(?im)(?:^|\n)\s*[^\w\n]{0,8}(?:\d+[.)]\s*)?(?:'+pattern+r')\s*[:：–-]\s*([^\n]{3,300})',body)
        if hit:
            result[key] = clean(hit.group(1))[:240]
    if 'format' not in result:
        hit = re.search(r'(?i)(?:thi|tham gia|hội thảo|workshop|cuộc thi)\s+(trực tuyến|online|trực tiếp|offline)',body)
        if hit:
            result['format'] = clean(hit.group(1))
    return result


def event_from(title, body, url, source, links=(), checked=None, published=None, poster=None):
    checked = checked or now().isoformat(timespec='seconds')
    title = clean(title)
    body = unicodedata.normalize('NFC',html.unescape(html.unescape(body)).replace('\xa0',' '))
    forms = []
    raw_links = list(links)+[(u,'') for u in re.findall(r'https?://[^\s<>"\]\)]+',body)]
    for u,label in raw_links:
        u = urllib.parse.urljoin(url,u).rstrip('.,;')
        host = urllib.parse.urlsplit(u).hostname or ''
        if not web_url(u) or urllib.parse.urldefrag(u)[0]==urllib.parse.urldefrag(url)[0] or '/login' in urllib.parse.urlsplit(u).path:
            continue
        if host in FORM_HOSTS or host.endswith('.myaloha.vn') or re.search(r'dang ky|minh chung|nop bai',fold(label)):
            if u != url and not any(f['url']==u for f in forms):
                context=fold(label)
                if u in body:
                    pos=body.index(u)
                    context=fold(body[max(0,pos-110):pos].rsplit('\n',1)[-1]+' '+label)
                elif label and len(label)<35 and body.count(label)==1:
                    pos=body.index(label)
                    context=fold(body[max(0,pos-110):pos].rsplit('\n',1)[-1]+' '+label)
                role='proof' if re.search(r'minh chung|nop bai',context) else 'registration' if 'dang ky' in context else 'other'
                forms.append({'url':u,'label':clean(label) or host,'role':role})
    summary=clean(body)[:900]
    summary=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b|(?<!\d)(?:\+84|0)(?:[ .-]?\d){9,10}(?!\d)','[liên hệ trong bài gốc]',summary)
    dates=extract_dates(body,published)
    if poster and not dates:
        dates=extract_dates(poster.get('text',''),published)
        for date in dates:
            date['ocr']=True
    title_fold=fold(title)
    notice='review' if re.search(r'\b(?:hoan|huy|doi lich|doi thoi gian|tam dung|dieu chinh thoi gian|quay so may man)\b',title_fold) else ''
    retrospective=bool(re.search(r'\b(?:xin gui danh sach|danh sach sinh vien da tham gia|niem yet danh sach|da dien ra|da to chuc)\b',fold(body[:550])))
    if retrospective and not re.search(r'han (?:nop|phan hoi|khieu nai)|bo sung minh chung|nop minh chung',fold(body)):
        notice='retrospective'
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:16], 'title':title,'source':source,'url':url,
            'dates':dates,'category':classify(title,body),'links':forms[:12],
            'details':event_details(body),'published':published,'poster':poster or {},
            'summary':summary, 'recognition':next((clean(m.group())[:260] for m in re.finditer(r'(?i)(?:ghi nhận|điểm rèn luyện|công nhận|tích luỹ|tích lũy)[^\n]{6,250}',body)),''),
            'checked':checked,'notice':notice,'analysis_version':3}


def pending_date(x,today,clock=None):
    clock=clock if clock is not None else (now().strftime('%H:%M') if today==now().date().isoformat() else '')
    end=x.get('end_time') or (x.get('time') if x['kind'] not in ('event','registration_open') else '')
    return x['date']>today or (x['date']==today and (not end or not clock or end>=clock))


def status(event, today):
    if event.get('notice')=='retrospective':
        return 'retrospective'
    if event.get('notice')=='review':
        return 'review'
    dates = event['dates']
    if not dates:
        return 'unknown'
    clock=now().strftime('%H:%M') if today==now().date().isoformat() else ''
    def pending(x):
        return pending_date(x,today,clock)
    future = [x['date'] for x in dates if pending(x)]
    if not future:
        return 'expired'
    if all(x.get('ocr') for x in dates if pending(x)):
        return 'review'
    if event.get('verification') in ('stale','failed'):
        return 'review'
    registration = [x for x in dates if x['kind']=='registration']
    if registration and not any(pending(x) for x in registration) and not any(x['kind']=='proof' and pending(x) for x in dates):
        return 'closed_registration'
    registration_links=[x for x in event.get('links',[]) if x.get('role')=='registration']
    if registration_links and all(x.get('state') in ('closed','broken') for x in registration_links) and not any(x['kind']=='proof' and pending(x) for x in dates):
        return 'closed_registration'
    return 'urgent' if min(future) <= (dt.date.fromisoformat(today)+dt.timedelta(days=2)).isoformat() else 'active'


def scan_changes(old, new):
    def signature(e):
        return (e['title'], sorted((d['date'],d['time'],d.get('end_time',''),d.get('start_date',''),d['kind'],d.get('ocr',False),d.get('tentative',False)) for d in e['dates']),
                sorted((f['url'],f.get('state','unknown')) for f in e['links']), e.get('recognition',''), e.get('details',{}),
                e.get('category',{}).get('code',''),e.get('notice',''))
    return signature(old) != signature(new)


def merge_events(events):
    result = []
    for event in events:
        title = re.sub(r'[^a-z0-9 ]',' ',fold(event['title']))
        title = ' '.join(title.split())
        dates = {d['date'] for d in event['dates'] if d['kind']=='event'}
        duplicate = next((e for e in result if title == ' '.join(re.sub(r'[^a-z0-9 ]',' ',fold(e['title'])).split())
                          and dates and dates == {d['date'] for d in e['dates'] if d['kind']=='event'}),None)
        if duplicate is None:
            result.append(event)
            continue
        aliases = duplicate.setdefault('aliases',[])
        for item in [{'id':event['id'],'url':event['url'],'source':event['source']}]+event.get('aliases',[]):
            if item['url'] != duplicate['url'] and not any(a['url']==item['url'] for a in aliases):
                aliases.append(item)
        for d in event['dates']:
            if not any((d['date'],d['kind'])==(x['date'],x['kind']) for x in duplicate['dates']):
                duplicate['dates'].append(d)
        for link in event['links']:
            if not any(x['url']==link['url'] for x in duplicate['links']):
                duplicate['links'].append(link)
        for key,value in event.get('details',{}).items():
            duplicate.setdefault('details',{}).setdefault(key,value)
        if not duplicate.get('recognition'):
            duplicate['recognition'] = event.get('recognition','')
        duplicate['changed'] = duplicate.get('changed',False) or event.get('changed',False)
    return result


def published_date(value):
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        try:
            return email.utils.parsedate_to_datetime(value).date().isoformat()
        except (ValueError,TypeError):
            return None


def meta_posts(source, token):
    page_id=str(source['page_id'])
    if not re.fullmatch(r'[A-Za-z0-9._-]+',page_id):
        raise ValueError('ID trang Facebook không hợp lệ')
    endpoint='https://graph.facebook.com/v27.0/'+page_id+'/feed?'+urllib.parse.urlencode({'fields':'id,message,created_time,permalink_url','limit':50})
    request=urllib.request.Request(endpoint,headers={'Authorization':'Bearer '+token,'User-Agent':UA})
    opener=urllib.request.build_opener(SafeRedirect(lambda url:False))
    with opener.open(request,timeout=15) as response:
        payload=json.loads(response.read(2_000_000))
    events=[]
    for post in payload.get('data',[]):
        body=post.get('message','')
        url=post.get('permalink_url','')
        title=next((clean(line) for line in body.splitlines() if clean(line)), '')[:160]
        host=urllib.parse.urlsplit(url).hostname or ''
        if (candidate(title) or candidate(clean(body[:500]))) and web_url(url) and (host=='facebook.com' or host.endswith('.facebook.com')):
            events.append(event_from(title,body,url,source['name'],published=published_date(post.get('created_time'))))
    return events


def xml_document(content):
    # Some WordPress feeds leave HTML entities outside CDATA. Preserve XML's five native entities.
    return ET.fromstring(re.sub(r'&([A-Za-z][A-Za-z0-9]+);',lambda m:m.group() if m.group(1) in ('amp','lt','gt','apos','quot') else html.unescape(m.group()),content))


def crawl_priority(article, seen, active_urls):
    url,_,_,updated=article
    previous=seen.get(url,{})
    prior_check=previous.get('checked','')
    # Keep upcoming notices fresh, then process unseen/changed articles, then rotate older records.
    changed=bool(updated and updated!=previous.get('modified'))
    return (url not in active_urls, bool(prior_check) and not changed, prior_check or '', -(dt.date.fromisoformat(updated[:10]).toordinal() if updated else 0))


def collect(source, posters=None, known=None, active_urls=None):
    kind, name = source['type'], source['name']
    known=known or {}
    active_urls=active_urls or set()
    if kind == 'social':
        health={'name':name,'url':source.get('url') or 'https://www.facebook.com/search/top?q='+urllib.parse.quote(source['query']), 'state':'manual','detail':'Facebook chưa được cấp quyền API. Mở fanpage hoặc nhập bài/poster.'}
        if source.get('page_id') and os.getenv('RADAR_META_TOKEN'):
            try:
                events=meta_posts(source,os.environ['RADAR_META_TOKEN'])
                health.update(state='partial',detail=f'Graph API: {len(events)} bài ứng viên trong tối đa 50 bài gần nhất.')
                return events,health
            except Exception:
                health.update(state='error',detail='Graph API không truy cập được trang; kiểm tra quyền/token.')
        return [],health
    url = source['url']
    fetcher = Fetcher()
    health = {'name':name,'url':url,'state':'ok','detail':''}
    events, failures, attempts = [], [], {}
    try:
        raw = fetcher.fetch(url)
        articles = []
        if kind == 'ctsv':
            payload=json.loads(raw)
            posts=payload.get('data')
            if not isinstance(posts,list):
                raise ValueError('Phản hồi danh sách CTSV không hợp lệ')
            for post in posts:
                title=clean(post.get('title',''))
                slug=post.get('slug','')
                content=post.get('content','') or ''
                pub=published_date(post.get('createdAt'))
                if re.fullmatch(r'[a-z0-9-]+',slug) and (candidate(title) or (not re.search(EXCLUDE,fold(title)) and ('diem ren luyen' in fold(clean(Page(content).body())[:1000])))):
                    articles.append(('https://ctsv.hcmus.edu.vn/news/'+slug,title,content,pub))
            health['window']=f'{len(posts)} bài mới nhất trong {payload.get("meta",{}).get("total","?")} bài'
        elif kind == 'wp':
            posts=json.loads(raw)
            if not isinstance(posts,list):
                raise ValueError('Phản hồi danh sách WordPress không hợp lệ')
            for post in posts:
                title=clean(post.get('title',{}).get('rendered',''))
                link=post.get('link','')
                content=post.get('content',{}).get('rendered','')
                pub=published_date(post.get('date'))
                if official(link) and (candidate(title) or (not re.search(EXCLUDE,fold(title)) and ('diem ren luyen' in fold(clean(Page(content).body())[:1000])))) and (not pub or pub >= (now().date()-dt.timedelta(days=120)).isoformat()):
                    articles.append((link,title,content,pub))
            health['window']=f'{len(posts)} bài gần nhất qua API công khai'
        elif kind == 'feed':
            xml = xml_document(raw)
            for item in xml.findall('.//item'):
                title = item.findtext('title','')
                link = item.findtext('link','')
                content = item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded','') or item.findtext('description','')
                pub=published_date(item.findtext('pubDate',''))
                if official(link) and (candidate(title) or (source.get('registry') and not re.search(EXCLUDE,fold(title)) and candidate(clean(Page(content).body())[:2000]))):
                    if pub and pub < (now().date()-dt.timedelta(days=90)).isoformat():
                        continue
                    articles.append((link,title,content,pub))
            health['window']=f'{len(xml.findall(".//item"))} bài trả về trong RSS'
        elif kind == 'sitemap':
            xml = ET.fromstring(raw)
            for item in xml.findall('{*}url'):
                link = item.findtext('{*}loc','')
                slug = urllib.parse.unquote(link.rsplit('/',1)[-1])
                if '/news/' in link and official(link) and candidate(slug):
                    articles.append((link,slug,'',published_date(item.findtext('{*}lastmod',''))))
        elif kind == 'article':
            articles = [(url,'',raw,None)]
        else:
            seen = set()
            for href,title in Page(raw).links:
                link = urllib.parse.urljoin(url,href)
                if official(link) and link not in seen and len(title)>16 and candidate(title) and link != url:
                    if urllib.parse.urlsplit(link).hostname != urllib.parse.urlsplit(url).hostname:
                        continue
                    if 'fit.hcmus.edu.vn' in link and '/tin-tuc/d/' not in link:
                        continue
                    seen.add(link)
                    articles.append((link,title,'',None))
        # Limit each source per pass; coverage is explicitly reported in the dashboard.
        limit = 40 if kind == 'sitemap' else 60 if kind=='ctsv' else 30 if kind=='wp' else 15
        if kind == 'sitemap':
            articles.sort(key=lambda x:crawl_priority(x,known,active_urls))
        elif kind=='listing':
            articles.sort(key=lambda x:(x[0] not in active_urls, bool(known.get(x[0],{}).get('checked')),known.get(x[0],{}).get('checked','')))
        if kind == 'listing' and fetcher.robots[next(iter(fetcher.robots))].crawl_delay('*'):
            limit = 4
        for link,title,content,pub in articles[:limit]:
            try:
                if kind=='article' and urllib.parse.urlsplit(link).hostname=='ctsv.hcmus.edu.vn' and '/news/' in link:
                    article=json.loads(fetcher.fetch('https://ctsv.hcmus.edu.vn/api/news/'+link.rsplit('/',1)[-1]))
                    content=article.get('content') or ''
                    title=article.get('title') or title
                    pub=published_date(article.get('createdAt'))
                page = Page(content or fetcher.fetch(link),content_only=bool(content and kind in ('feed','wp','ctsv')))
                text = page.body()
                discovered_date=pub
                pub=published_date(page.meta.get('article:published_time') or page.meta.get('datePublished')) or (pub if kind in ('feed','wp','ctsv','article') else None)
                meta_title = clean(page.meta.get('og:title')).split(' | ')[0]
                title = meta_title if candidate(meta_title) else clean(title or meta_title or source.get('title') or source['name'])
                poster={}
                if posters and (not pub or pub >= (now().date()-dt.timedelta(days=45)).isoformat()) and (not extract_dates(text,pub) or len(text)<350):
                    image_urls=list(dict.fromkeys(urllib.parse.urljoin(link,x) for x in page.images+[page.meta.get('og:image','')] if x))
                    for image in image_urls[:2]:
                        ocr=posters.recognize(image)
                        if ocr:
                            poster={'url':image,'method':'Tesseract vie+eng','text':ocr[:1500]}
                            break
                if len(text)<120 and not poster:
                    raise ValueError('Không lấy được nội dung bài')
                attempts[link]={'checked':now().isoformat(timespec='seconds'),'modified':discovered_date}
                if not candidate(title) and kind!='article' and not source.get('registry') and not re.search(r'diem ren luyen|\bdrl\b',fold(text[:1800])):
                    continue
                event=event_from(title,text,link,name,page.body_links(),published=pub,poster=poster)
                event['source_method']=kind
                events.append(event)
            except Exception as e:
                failures.append(f'{title[:65]}: {e}')
        health['found']=len(articles)
        health['read']=len(attempts)
        health['attempted']=min(limit,len(articles))
        health['failures']=len(failures)
        health['detail'] = f'Đọc {len(attempts)}/{len(articles)} bài ứng viên; {len(events)} bài đưa vào đối chiếu; giới hạn {limit} bài/lượt.'
        if failures or len(articles)>limit or (kind=='listing' and not articles):
            health['state']='partial'
            if failures:
                health['detail'] += ' ' + '; '.join(failures[:2])
    except Exception as e:
        health.update(state='error',detail=str(e))
    health['_attempts']=attempts
    return events, health


def read_data():
    if DATA.exists():
        return json.loads(DATA.read_text(encoding='utf-8'))
    return {'events':[],'sources':[],'history':[],'updated':None}


def write_data(data):
    DATA.parent.mkdir(exist_ok=True)
    temp = DATA.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(DATA)


def private_events():
    return json.loads(PRIVATE_DATA.read_text(encoding='utf-8')) if PRIVATE_DATA.exists() else []


def save_private(events):
    temp=PRIVATE_DATA.with_suffix('.tmp')
    temp.write_text(json.dumps(events,ensure_ascii=False),encoding='utf-8')
    temp.replace(PRIVATE_DATA)


def check_rubric(previous):
    checked=now().isoformat(timespec='seconds')
    try:
        content=Page(Fetcher().fetch(RUBRIC['current_url'])).body()
        begin=content.find('Điều 17.')
        end=content.find('Điều 18.',begin+1)
        if begin<0 or end<0:
            raise ValueError('Không tìm được phần tiêu chí đánh giá')
        digest=hashlib.sha256(clean(content[begin:end]).encode()).hexdigest()
        changed=bool(previous.get('hash') and previous['hash']!=digest)
        return {'hash':digest,'checked':checked,'state':'changed' if changed or previous.get('state')=='changed' else 'ok','last_ok':checked}
    except Exception as exc:
        return {**previous,'checked':checked,'state':'error','detail':str(exc)[:180]}


def scan(as_of=None):
    data = read_data()
    legacy_private=[e for e in data['events'] if e['source']=='Bài do bạn nhập']
    if legacy_private and not os.getenv('GITHUB_ACTIONS'):
        records={e['id']:e for e in private_events()}
        records.update({e['id']:e for e in legacy_private})
        save_private(list(records.values()))
    previous = {e['id']:e for e in data['events'] if e['source']!='Bài do bạn nhập'}
    original = copy.deepcopy(previous)
    known=data.get('crawl_index',{})
    for e in previous.values():
        known.setdefault(e['url'],{'checked':e.get('checked',''),'modified':None})
    active_urls={e['url'] for e in previous.values() if e.get('status') in ('active','urgent','closed_registration','review')}
    sources = json.loads(SOURCE_FILE.read_text(encoding='utf-8'))
    today = as_of or now().date().isoformat()
    results = []
    posters=PosterReader(official,UA,data.get('poster_cache'))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(lambda source:collect(source,posters,known,active_urls),sources):
            results.append(result)
    visited={e['url'] for found,_ in results for e in found}
    # A still relevant event may disappear from the homepage; re-read its own article.
    missing=[e for e in previous.values() if e['url'] not in visited and official(e['url']) and e.get('status') in ('active','urgent','closed_registration','review')]
    missing.sort(key=lambda e:e.get('checked',''))
    rechecks=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for result in pool.map(lambda e:collect({'name':e['source'],'url':e['url'],'title':e['title'],'type':'article'},posters),missing[:35]):
            rechecks.append(result)
    failed_rechecks={h['url'] for found,h in rechecks if not found}
    old_health={s['name']:s for s in data.get('sources',[])}
    for _,health in results:
        old=old_health.get(health['name'],{})
        health['last_ok']=now().isoformat(timespec='seconds') if health['state']=='ok' else old.get('last_ok') or (old.get('checked') if old.get('state')=='ok' else None)
        health['failure_streak']=old.get('failure_streak',0)+1 if health['state']=='error' else 0
        health['checked']=now().isoformat(timespec='seconds')
    for _,health in results+rechecks:
        known.update(health.pop('_attempts',{}))
    fresh={}
    priority={'ctsv':4,'wp':3,'feed':2,'article':1,'listing':1,'sitemap':1}
    for events,health in results+rechecks:
        for e in events:
            current=fresh.get(e['id'])
            if current and (priority.get(current.get('source_method'),0),bool(current.get('published')),len(current['summary'])) >= (priority.get(e.get('source_method'),0),bool(e.get('published')),len(e['summary'])):
                continue
            fresh[e['id']]=e
    for e in fresh.values():
        old = previous.get(e['id'])
        e['first_seen'] = old.get('first_seen',e['checked']) if old else e['checked']
        e['changed'] = False
        e['verification']='fresh'
        if old:
            e['aliases']=old.get('aliases',[])
            e['source']=old.get('source') or e['source']
            for link in e['links']:
                prior=next((x for x in old.get('links',[]) if x['url']==link['url']),{})
                if prior.get('checked'):
                    for field in ('state','checked','form_title'):
                        if field in prior:
                            link[field]=prior[field]
        previous[e['id']] = e
    for e in previous.values():
        e['changed']=False
        if e['url'] in failed_rechecks:
            e['verification']='failed'
        else:
            try:
                if now()-dt.datetime.fromisoformat(e.get('checked',''))>dt.timedelta(hours=36):
                    e['verification']='stale'
            except (ValueError,TypeError):
                e['verification']='stale'
        if e.get('analysis_version')!=3:
            e['category']={'code':'','label':'Cần đọc lại theo V3','confidence':'chưa xác định'}
    events=merge_events(list(previous.values()))
    new_ids=[]
    changed_ids=[]
    for e in events:
        e['status'] = status(e,today)
    stamp = now().isoformat(timespec='seconds')
    check_links(events,stamp,UA,maximum=25)
    for e in events:
        e['status'] = status(e,today)
        if e['id'] not in original:
            new_ids.append(e['id'])
        else:
            e['changed']=scan_changes(original[e['id']],e)
            if e['changed']:
                changed_ids.append(e['id'])
    sources_status = [health for _,health in results]
    top = {'time':stamp,'new':len(new_ids),'changed':len(changed_ids),'active':sum(e['status'] in ('active','urgent') for e in events),'ok':sum(s['state']=='ok' for s in sources_status),'partial':sum(s['state']=='partial' for s in sources_status),'error':sum(s['state']=='error' for s in sources_status),'manual':sum(s['state']=='manual' for s in sources_status),'rechecked':len(rechecks)-len(failed_rechecks),'recheck_failed':len(failed_rechecks),'read':sum(s.get('read',0) for s in sources_status),'ocr':posters.read,'ocr_failed':posters.errors}
    rubric_health=check_rubric(data.get('rubric_health',{}))
    data.update(version=3,events=events,sources=sources_status,updated=stamp,as_of=today,new_ids=new_ids,changed_ids=changed_ids,poster_cache=dict(list(posters.cache.items())[-200:]),ocr_available=bool(posters.command),rules=RULES,rubric=RUBRIC,rubric_health=rubric_health,crawl_index=dict(sorted(known.items(),key=lambda x:x[1].get('checked',''))[-2500:]),history=[top]+data.get('history',[])[:119])
    write_data(data)
    return data


def import_post(payload):
    title, body, url = (str(payload.get(k,'')).strip() for k in ('title','body','url'))
    if not title or not body or not web_url(url):
        raise ValueError('Cần tên, nội dung và link bài gốc hợp lệ.')
    e = event_from(title,body,url,'Bài do bạn nhập')
    e['first_seen']=e['checked']
    e['status']=status(e,now().date().isoformat())
    save_private([x for x in private_events() if x['id']!=e['id']]+[e])
    return e


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--date',help='Ngày đánh giá (YYYY-MM-DD), chỉ dùng khi kiểm thử dữ liệu lịch sử')
    parser.add_argument('--scan',action='store_true')
    args=parser.parse_args()
    if args.scan:
        if args.date:
            dt.date.fromisoformat(args.date)
        data=scan(args.date)
        print(json.dumps(data['history'][0],ensure_ascii=False))
        for source in data['sources']:
            print(source['state'],source['name'],source['detail'])
    else:
        parser.print_help()


if __name__=='__main__':
    main()
