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

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'docs' / 'events.json'
PRIVATE_DATA = ROOT / '.private-events.json'
SOURCE_FILE = ROOT / 'sources.json'
TZ = dt.timezone(dt.timedelta(hours=7))
UA = 'CampusRadar/2.0 (student public event reader)'
EVENT_WORDS = r'cuoc thi|hoi thi|hoi thao|hoi nghi|workshop|talkshow|toa dam|chuong trinh|tham quan|ngay hoi|tinh nguyen|hien mau|khao sat|gop y|sinh hoat|tap huan|bien ban|minh chung|dang ky|giao luu|hackathon|webinar|olympic|seminar|ky niem|hoat dong|training|contest|science fair'
EXCLUDE = r'hoc bong|ket qua chinh thuc|ket qua du kien|tot nghiep|tuyen dung|lich thi|thoi khoa bieu|bao ve khoa luan|sau dai hoc|tuyen sinh|recap|tong ket|le trao|bao hiem|ket qua ren luyen|le be mac|ket qua cuoc thi|chuong trinh dao tao|muc thu hoc phi|chuong trinh tien si|hoc vien va ncs|danh sach (?:sinh vien|tham gia|diem danh|minh chung)|\[ds\]|cuoi khoa|da to chuc|lich su dung phong hop|dang ky mua|ao blouse'
FORM_HOSTS = {'forms.gle','docs.google.com','forms.office.com','forms.cloud.microsoft','forms.microsoft.com','bit.ly','link.hcmus.edu.vn','myaloha.vn','courses.hcmus.edu.vn','1.org.vn','q.me-qr.com'}
RULES = [
    ('3.9', 'Tìm hiểu lịch sử trường / Đoàn - Hội', r'(lich su|tim hieu).{0,50}(nha truong|hcmus|khoa hoc tu nhien|doan hoi)|hcmus in my heart'),
    ('3.10', 'Góp ý, đối thoại xây dựng trường', r'hien ke|gop y|doi thoai.{0,40}(lanh dao|nha truong)'),
    ('3.3', 'Huy động lực lượng có thông báo rõ ràng', r'huy dong luc luong|trieu tap.{0,40}(sinh vien|doan vien)'),
    ('4.2', 'Hiến máu tình nguyện', r'hien mau'),
    ('4.5', 'Quyên góp', r'quyen gop|ung ho.{0,30}(dong bao|hoan canh)'),
    ('4.3', 'Tình nguyện vì cộng đồng', r'tinh nguyen vien|chien dich tinh nguyen|mua he xanh|xuan tinh nguyen'),
    ('4.6', 'Tuyên truyền pháp luật, phòng chống tệ nạn/dịch bệnh', r'phong.{0,4}chong.{0,25}(ma tuy|hiv|aids|dich benh|te nan)|hiv/aids|khtn zero|hien phap'),
    ('2.3', 'Khảo sát, điều tra xã hội', r'khao sat|dieu tra xa hoi'),
    ('3.8', 'Ngày hội việc làm / tư vấn tuyển sinh', r'ngay hoi viec lam|tu van tuyen sinh'),
    ('3.1', 'Cuộc thi chính trị, lịch sử, văn hóa, thể thao', r'(cuoc thi|hoi thi|trac nghiem).{0,100}(lich su|van hoa|ban sac|khang chien|mac.lenin|ho chi minh|the thao)|thanh nien quan doi'),
    ('1.6', 'Cuộc thi học thuật từ cấp khoa', r'(cuoc thi|olympic|hackathon).{0,80}(hoc thuat|tin hoc|lap trinh|toan|sinh hoc|hoa hoc|vat ly|khoa hoc|nghien cuu)'),
    ('1.9', 'Chuyên đề học thuật, kỹ năng, hướng nghiệp', r'workshop|hoi thao|hoi nghi khoa hoc|talkshow|webinar|seminar|tap huan|on tap|huong nghiep|ky nang'),
]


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
    return bool(re.search(EVENT_WORDS, title) and not re.search(EXCLUDE, title))


class Page(HTMLParser):
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.parts, self.article, self.links, self.meta, self.images = [], [], [], {}, []
        self.skip = 0
        self.in_article = 0
        self.anchor = None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script','style','noscript','svg','nav','footer','header'):
            self.skip += 1
        if tag in ('main','article'):
            self.in_article += 1
        if tag == 'meta':
            key = attrs.get('property') or attrs.get('name') or ''
            self.meta[key] = attrs.get('content','')
        if tag == 'a' and not self.skip:
            self.anchor = [attrs.get('href',''), []]
        if tag == 'img' and not self.skip:
            src = attrs.get('data-src') or attrs.get('data-lazy-src') or attrs.get('src','')
            size = [int(re.match(r'\d+', attrs.get(k,'0') or '0').group()) if re.match(r'\d+', attrs.get(k,'0') or '0') else 0 for k in ('width','height')]
            if src and not any(0 < n < 220 for n in size) and not re.search(r'logo|icon|avatar|sprite|banner-header',fold(src)) and (self.in_article or re.search(r'poster|workshop|event|su.kien|thong.bao',fold(attrs.get('alt','')))):
                self.images.append(src)
        if tag in ('p','br','li','h1','h2','h3','div','tr') and not self.skip:
            self.parts.append('\n')
            if self.in_article:
                self.article.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','svg','nav','footer','header'):
            self.skip = max(0, self.skip - 1)
        if tag in ('main','article'):
            self.in_article = max(0, self.in_article - 1)
        if tag == 'a' and self.anchor:
            self.links.append((self.anchor[0], clean(' '.join(self.anchor[1]))))
            self.anchor = None

    def handle_data(self, data):
        if self.skip:
            return
        self.parts.append(data)
        if self.in_article:
            self.article.append(data)
        if self.anchor:
            self.anchor[1].append(data)

    def body(self):
        parts = self.article if len(clean(' '.join(self.article))) > 100 else self.parts
        body = '\n'.join(clean(x) for x in ' '.join(parts).splitlines() if clean(x))
        cut = re.search(r'(?im)^\s*(bài viết liên quan|tin liên quan|các tin khác|tin tức khác|có thể bạn quan tâm)\s*$',body)
        return body[:cut.start()] if cut else body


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
LABEL = re.compile(r'(?i)(?:\b(?:thời gian|hạn|deadline|đến hết|kết thúc|nộp minh chứng|đăng ký|diễn ra|tổ chức|hoàn thành|nộp bài|nhận bài|mở đăng ký|bắt đầu|địa điểm|đối tượng|ghi nhận|hình thức|nội dung|cập nhật lần cuối|cập nhật|kỷ niệm|ban hành|công bố|thông báo kết quả|xác nhận dữ liệu)\b)')


def extract_dates(body, published=None):
    records = []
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
        after = body[hit.end():hit.end()+35]
        context = fold(before)
        after_label = fold(after).strip(' \n:–-')
        after_deadline=bool(re.match(r'(han (?:cuoi|nhan|nop)|deadline)',after_label))
        if re.match(r'(thong bao ket qua|xac nhan du lieu|cong bo ket qua)',after_label):
            continue
        # A plan number or publication date is not an event date.
        if re.search(r'(ke hoach so|thong bao so|quyet dinh so|ban hanh|ngay ky|cap nhat lan cuoi|ky niem|so \d+[-/]).{0,65}$',context):
            continue
        labels = list(LABEL.finditer(before))
        if after_deadline:
            kind='registration'
        elif not labels:
            if not re.search(r'(thu [2-7]|chu nhat|t[2-7])',fold(after)):
                continue
            kind = 'event'
        else:
            label = fold(labels[-1].group())
            near = fold(before[max(0, labels[-1].start()-55):])
            if label in ('dia diem','doi tuong','ghi nhan','hinh thuc','noi dung','cap nhat lan cuoi','cap nhat','ky niem','ban hanh','cong bo','thong bao ket qua','xac nhan du lieu'):
                continue
            if label=='nop minh chung' or (label in ('han','den het','hoan thanh','ket thuc') and 'minh chung' in near):
                kind = 'proof'
            elif label=='mo dang ky' or re.search(r'(mo (he thong|cong|form|dang ky)|bat dau nhan bai).{0,40}$',near):
                kind = 'registration_open'
            elif label in ('dang ky','han','deadline','nop bai','nhan bai') or (label in ('den het','ket thuc','hoan thanh','bat dau') and re.search(r'dang ky|han|deadline|nop bai|nhan bai',near)):
                kind = 'registration'
            else:
                kind = 'event'
        # Capture only times close to the date; never invent a time.
        time_range=re.search(r'(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[-–—]\s*(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[,\s]*(?:(?:thứ\s+\w+|chủ nhật)[,\s]*)?(?:ngày\s*)?$',before,re.I)
        if not time_range:
            time_range=re.match(r'\s*[,–-]?\s*(?:lúc\s+)?(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*[-–—]\s*(\d{1,2})\s*(?:g|h|:)\s*(\d{2})',after,re.I)
        clock = re.search(r'(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*(?:phút\s*)?[,\s]*(?:ngày\s*)?$',before,re.I)
        if not clock:
            clock = re.match(r'\s*[,–-]?\s*(?:lúc\s+)?(\d{1,2})\s*(?:g|h|:)\s*(\d{2})',after,re.I)
        time_text = f'{int(clock.group(1)):02d}:{clock.group(2)}' if clock and int(clock.group(1))<24 and int(clock.group(2))<60 else ''
        evidence = clean(before[-100:] + hit.group() + after[:15])
        entry = {'date':date.isoformat(),'time':time_text,'kind':kind,'evidence':evidence,'inferred':inferred}
        if time_range and int(time_range.group(1))<24 and int(time_range.group(2))<60 and int(time_range.group(3))<24 and int(time_range.group(4))<60:
            entry.update(time=f'{int(time_range.group(1)):02d}:{time_range.group(2)}',end_time=f'{int(time_range.group(3)):02d}:{time_range.group(4)}')
        if not any(x['date']==entry['date'] and x['kind']==kind for x in records):
            records.append(entry)
    return records


def classify(title, body):
    explicit = re.search(r'(?i)(?:điểm rèn luyện|DRL|ĐRL)[^\n]{0,65}(?:tiểu mục|mục)\s*([1-5]\.\d{1,2})\b',body)
    if explicit:
        code=explicit.group(1)
        return {'code':code,'label':'Tiểu mục ghi trong bài','confidence':'được nêu trong bài','evidence':clean(explicit.group())}
    for hay, evidence in ((fold(clean(title)), 'tiêu đề'),(fold(clean(body[:4500])), 'nội dung')):
        for code, description, pattern in RULES:
            match = re.search(pattern, hay)
            if match:
                return {'code':code,'label':description,'confidence':'dự kiến','evidence':evidence+': '+match.group()}
    return {'code':'','label':'Cần đối chiếu','confidence':'chưa xác định'}


def event_details(body):
    result = {}
    fields = {'location':r'địa điểm|nơi tổ chức', 'audience':r'đối tượng(?: tham gia| dự thi)?',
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
                forms.append({'url':u,'label':clean(label) or host})
    summary=clean(body)[:900]
    summary=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b|(?<!\d)(?:\+84|0)(?:[ .-]?\d){9,10}(?!\d)','[liên hệ trong bài gốc]',summary)
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:16], 'title':title,'source':source,'url':url,
            'dates':extract_dates(body,published),'category':classify(title,body),'links':forms[:12],
            'details':event_details(body),'published':published,'poster':poster or {},
            'summary':summary, 'recognition':next((clean(m.group())[:260] for m in re.finditer(r'(?i)(?:ghi nhận|điểm rèn luyện|công nhận|tích luỹ|tích lũy)[^\n]{6,250}',body)),''),
            'checked':checked}


def pending_date(x,today,clock=None):
    clock=clock if clock is not None else (now().strftime('%H:%M') if today==now().date().isoformat() else '')
    end=x.get('end_time') or (x.get('time') if x['kind']!='event' else '')
    return x['date']>today or (x['date']==today and (not end or not clock or end>=clock))


def status(event, today):
    dates = event['dates']
    if not dates:
        return 'unknown'
    clock=now().strftime('%H:%M') if today==now().date().isoformat() else ''
    def pending(x):
        return pending_date(x,today,clock)
    future = [x['date'] for x in dates if pending(x)]
    if not future:
        return 'expired'
    registration = [x for x in dates if x['kind']=='registration']
    if registration and not any(pending(x) for x in registration) and not any(x['kind']=='proof' and pending(x) for x in dates):
        return 'closed_registration'
    return 'urgent' if min(future) <= (dt.date.fromisoformat(today)+dt.timedelta(days=2)).isoformat() else 'active'


def scan_changes(old, new):
    def signature(e):
        return (e['title'], sorted((d['date'],d['time'],d.get('end_time',''),d['kind']) for d in e['dates']),
                sorted(f['url'] for f in e['links']), e.get('recognition',''), e.get('details',{}),
                e.get('category',{}).get('code',''))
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
    endpoint='https://graph.facebook.com/v27.0/'+page_id+'/feed?'+urllib.parse.urlencode({'fields':'id,message,created_time,permalink_url','limit':15})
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
        if candidate(title) and web_url(url) and (host=='facebook.com' or host.endswith('.facebook.com')):
            events.append(event_from(title,body,url,source['name'],published=published_date(post.get('created_time'))))
    return events


def collect(source, posters=None, known=None):
    kind, name = source['type'], source['name']
    if kind == 'social':
        health={'name':name,'url':source.get('url') or 'https://www.facebook.com/search/top?q='+urllib.parse.quote(source['query']), 'state':'manual','detail':'Facebook chưa được cấp quyền API. Mở fanpage hoặc nhập bài/poster.'}
        if source.get('page_id') and os.getenv('RADAR_META_TOKEN'):
            try:
                events=meta_posts(source,os.environ['RADAR_META_TOKEN'])
                health.update(state='partial',detail=f'Graph API: {len(events)} bài ứng viên trong tối đa 15 bài gần nhất.')
                return events,health
            except Exception:
                health.update(state='error',detail='Graph API không truy cập được trang; kiểm tra quyền/token.')
        return [],health
    url = source['url']
    fetcher = Fetcher()
    health = {'name':name,'url':url,'state':'ok','detail':''}
    events, failures = [], []
    try:
        raw = fetcher.fetch(url)
        articles = []
        if kind == 'feed':
            xml = ET.fromstring(raw)
            for item in xml.findall('.//item'):
                title = item.findtext('title','')
                link = item.findtext('link','')
                content = item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded','') or item.findtext('description','')
                pub=published_date(item.findtext('pubDate',''))
                if official(link) and (candidate(title) or (source.get('registry') and not re.search(EXCLUDE,fold(title)) and candidate(clean(Page(content).body())[:2000]))):
                    if pub and pub < (now().date()-dt.timedelta(days=90)).isoformat():
                        continue
                    articles.append((link,title,content,pub))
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
        limit = 25 if kind == 'sitemap' else 8
        if kind == 'sitemap':
            articles.sort(key=lambda x:(x[3] or '', x[0] not in (known or set())),reverse=True)
            # Without lastmod, rotate unseen candidates instead of repeatedly reading the same first 25.
            if not any(x[3] for x in articles):
                articles.sort(key=lambda x:(x[0] in (known or set()),not bool(re.search(r'workshop|hoi-thao|cuoc-thi|tham-quan|minh-chung|giao-luu|hoi-nghi|hien-mau|tinh-nguyen|ky-niem',x[1]))))
        if kind == 'listing' and fetcher.robots[next(iter(fetcher.robots))].crawl_delay('*'):
            limit = 4
        for link,title,content,pub in articles[:limit]:
            try:
                page = Page(content or fetcher.fetch(link))
                text = page.body()
                pub=published_date(page.meta.get('article:published_time') or page.meta.get('datePublished')) or (pub if kind=='feed' else None)
                meta_title = clean(page.meta.get('og:title')).split(' | ')[0]
                title = meta_title if candidate(meta_title) else clean(title or meta_title or source.get('title') or source['name'])
                poster={}
                if posters and (not pub or pub >= (now().date()-dt.timedelta(days=45)).isoformat()) and (not extract_dates(text,pub) or len(text)<350):
                    image_urls=list(dict.fromkeys(urllib.parse.urljoin(link,x) for x in page.images+[page.meta.get('og:image','')] if x))
                    for image in image_urls[:2]:
                        ocr=posters.recognize(image)
                        if ocr:
                            text += '\n'+ocr
                            poster={'url':image,'method':'Tesseract vie+eng','text':clean(ocr)[:500]}
                            break
                if len(text)<120 and not poster:
                    raise ValueError('Không lấy được nội dung bài')
                if not candidate(title) and kind!='article' and not source.get('registry'):
                    continue
                events.append(event_from(title,text,link,name,page.links,published=pub,poster=poster))
            except Exception as e:
                failures.append(f'{title[:65]}: {e}')
        health['detail'] = f'Đọc {len(events)}/{len(articles)} bài ứng viên; giới hạn {limit} bài/lượt.'
        if failures or len(articles)>limit or (kind=='listing' and not articles):
            health['state']='partial'
            if failures:
                health['detail'] += ' ' + '; '.join(failures[:2])
    except Exception as e:
        health.update(state='error',detail=str(e))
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


def scan(as_of=None):
    data = read_data()
    legacy_private=[e for e in data['events'] if e['source']=='Bài do bạn nhập']
    if legacy_private and not os.getenv('GITHUB_ACTIONS'):
        records={e['id']:e for e in private_events()}
        records.update({e['id']:e for e in legacy_private})
        save_private(list(records.values()))
    previous = {e['id']:e for e in data['events'] if e['source']!='Bài do bạn nhập'}
    original = copy.deepcopy(previous)
    known={e['url'] for e in previous.values()}
    known.update(a['url'] for e in previous.values() for a in e.get('aliases',[]))
    sources = json.loads(SOURCE_FILE.read_text(encoding='utf-8'))
    today = as_of or now().date().isoformat()
    results = []
    posters=PosterReader(official,UA,data.get('poster_cache'))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(lambda source:collect(source,posters,known),sources):
            results.append(result)
    for events,health in results:
        for e in events:
            old = previous.get(e['id'])
            e['first_seen'] = old.get('first_seen',e['checked']) if old else e['checked']
            e['changed'] = False
            if old:
                e['aliases']=old.get('aliases',[])
                for link in e['links']:
                    prior=next((x for x in old.get('links',[]) if x['url']==link['url']),{})
                    if prior.get('checked'):
                        link.update(state=prior.get('state','unknown'),checked=prior['checked'])
            previous[e['id']] = e
        health['checked'] = now().isoformat(timespec='seconds')
    for e in previous.values():
        e['changed']=False
    events=merge_events(list(previous.values()))
    new_ids=[]
    changed_ids=[]
    for e in events:
        e['status'] = status(e,today)
        if e['id'] not in original:
            new_ids.append(e['id'])
        else:
            e['changed']=scan_changes(original[e['id']],e)
            if e['changed']:
                changed_ids.append(e['id'])
    stamp = now().isoformat(timespec='seconds')
    check_links(events,stamp,UA)
    sources_status = [health for _,health in results]
    top = {'time':stamp,'new':len(new_ids),'changed':len(changed_ids),'active':sum(e['status'] in ('active','urgent') for e in events),'ok':sum(s['state']=='ok' for s in sources_status),'ocr':posters.read,'ocr_failed':posters.errors}
    data.update(version=2,events=events,sources=sources_status,updated=stamp,as_of=today,new_ids=new_ids,changed_ids=changed_ids,poster_cache=dict(list(posters.cache.items())[-200:]),ocr_available=bool(posters.command),rules=RULES,history=[top]+data.get('history',[])[:119])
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
