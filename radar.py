"""Campus Radar: public university sources, conservative date extraction, durable snapshots."""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import html
import json
import os
import re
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

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'docs' / 'events.json'
SOURCE_FILE = ROOT / 'sources.json'
TZ = dt.timezone(dt.timedelta(hours=7))
UA = 'CampusRadar/1.0 (student public event reader)'
EVENT_WORDS = r'cuoc thi|hoi thi|hoi thao|hoi nghi|workshop|talkshow|toa dam|chuong trinh|tham quan|ngay hoi|tinh nguyen|hien mau|khao sat|gop y|sinh hoat|tap huan|bien ban|minh chung|dang ky|giao luu|hackathon|webinar|olympic|seminar|ky niem|hoat dong|training|contest|science fair'
EXCLUDE = r'hoc bong|ket qua chinh thuc|ket qua du kien|tot nghiep|tuyen dung|lich thi|thoi khoa bieu|bao ve khoa luan|sau dai hoc|tuyen sinh|recap|tong ket|le trao|bao hiem|ket qua ren luyen|le be mac|ket qua cuoc thi|chuong trinh dao tao|muc thu hoc phi|chuong trinh tien si|hoc vien va ncs|danh sach sinh vien da tham gia|cuoi khoa|da to chuc'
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
    return host == 'hcmus.edu.vn' or host.endswith('.hcmus.edu.vn')


def web_url(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme in ('https','http') and bool(p.hostname) and not p.username and not p.password


def candidate(title):
    title = fold(title).replace('-', ' ')
    return bool(re.search(EVENT_WORDS, title) and not re.search(EXCLUDE, title))


class Page(HTMLParser):
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.parts, self.article, self.links, self.meta = [], [], [], {}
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
    def __init__(self):
        self.robots = {}
        self.last = {}

    def raw(self, url):
        url = urllib.parse.quote(url,safe=':/?&=%#@+;,$-_.!~*()')
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept':'text/html,application/xml,application/rss+xml,*/*;q=0.5'})
        with urllib.request.urlopen(req, timeout=12) as response:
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
        if base not in self.robots:
            robot = urllib.robotparser.RobotFileParser()
            try:
                robot.parse(self.raw(base+'/robots.txt').splitlines())
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    robot.parse(['User-agent: *','Allow: /'])
                else:
                    raise ValueError(f'Không đọc được robots.txt (HTTP {e.code})') from e
            self.robots[base] = robot
        robot = self.robots[base]
        if not robot.can_fetch(UA, url):
            raise ValueError('robots.txt không cho phép')
        delay = robot.crawl_delay(UA) or robot.crawl_delay('*') or 1
        time.sleep(max(0, delay - (time.monotonic() - self.last.get(base, 0))))
        self.last[base] = time.monotonic()
        return self.raw(url)


DATE = re.compile(r'(?<!\d)(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(20\d{2})(?!\d)|(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})\s+(?:năm\s+)?(20\d{2})(?!\d)',re.I)
LABEL = re.compile(r'(?i)(?:\b(?:thời gian|hạn|deadline|đến hết|kết thúc|nộp minh chứng|đăng ký|diễn ra|tổ chức|hoàn thành|nộp bài|nhận bài|mở đăng ký|bắt đầu|địa điểm|đối tượng|ghi nhận|hình thức|nội dung|cập nhật lần cuối|cập nhật|kỷ niệm|ban hành|công bố|thông báo kết quả|xác nhận dữ liệu)\b)')


def extract_dates(body):
    records = []
    for hit in DATE.finditer(body):
        d,m,y = hit.groups()[:3] if hit.group(1) else hit.groups()[3:]
        try:
            date = dt.date(int(y),int(m),int(d))
        except ValueError:
            continue
        before = body[max(0, hit.start()-145):hit.start()]
        after = body[hit.end():hit.end()+35]
        context = fold(before)
        # A plan number or publication date is not an event date.
        if re.search(r'(ke hoach so|thong bao so|quyet dinh so|ban hanh|ngay ky|cap nhat lan cuoi|ky niem|so \d+[-/]).{0,65}$',context):
            continue
        labels = list(LABEL.finditer(before))
        if not labels:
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
            elif label in ('dang ky','han','deadline','nop bai','nhan bai','mo dang ky') or (label in ('den het','ket thuc','hoan thanh','bat dau') and re.search(r'dang ky|han|deadline|nop bai|nhan bai',near)):
                kind = 'registration'
            else:
                kind = 'event'
        # Capture only times close to the date; never invent a time.
        clock = re.search(r'(\d{1,2})\s*(?:g|h|:)\s*(\d{2})\s*(?:phút\s*)?[,\s]*(?:ngày\s*)?$',before,re.I)
        time_text = f'{int(clock.group(1)):02d}:{clock.group(2)}' if clock and int(clock.group(1))<24 and int(clock.group(2))<60 else ''
        evidence = clean(before[-100:] + hit.group() + after[:15])
        entry = {'date':date.isoformat(),'time':time_text,'kind':kind,'evidence':evidence}
        if not any(x['date']==entry['date'] and x['kind']==kind for x in records):
            records.append(entry)
    return records


def classify(title, body):
    hay = fold(clean(title+' '+body[:4500]))
    for code, description, pattern in RULES:
        if re.search(pattern, hay):
            return {'code':code,'label':description,'confidence':'dự kiến'}
    return {'code':'','label':'Cần đối chiếu','confidence':'chưa xác định'}


def event_from(title, body, url, source, links=(), checked=None):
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
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:16], 'title':title,'source':source,'url':url,
            'dates':extract_dates(body),'category':classify(title,body),'links':forms[:12],
            'summary':clean(body)[:1400], 'recognition':next((clean(m.group())[:260] for m in re.finditer(r'(?i)(?:ghi nhận|điểm rèn luyện|công nhận|tích luỹ|tích lũy)[^\n]{6,250}',body)),''),
            'checked':checked}


def status(event, today):
    dates = event['dates']
    if not dates:
        return 'unknown'
    future = [x['date'] for x in dates if x['date'] >= today]
    if not future:
        return 'expired'
    registration = [x['date'] for x in dates if x['kind']=='registration']
    if registration and max(registration)<today and not any(x['kind']=='proof' and x['date']>=today for x in dates):
        return 'closed_registration'
    return 'urgent' if min(future) <= (dt.date.fromisoformat(today)+dt.timedelta(days=2)).isoformat() else 'active'


def collect(source):
    kind, name = source['type'], source['name']
    if kind == 'social':
        return [], {'name':name,'url':source.get('url') or 'https://www.facebook.com/search/top?q='+urllib.parse.quote(source['query']), 'state':'manual','detail':'Facebook cần nguồn được phép hoặc nhập bài viết; chưa quét tự động.'}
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
                if candidate(title) and official(link):
                    articles.append((link,title,content))
        elif kind == 'sitemap':
            xml = ET.fromstring(raw)
            for item in xml.findall('{*}url'):
                link = item.findtext('{*}loc','')
                slug = urllib.parse.unquote(link.rsplit('/',1)[-1])
                if '/news/' in link and official(link) and candidate(slug):
                    articles.append((link,slug,''))
        elif kind == 'article':
            articles = [(url,'',raw)]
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
                    articles.append((link,title,''))
        # Limit each source per pass; coverage is explicitly reported in the dashboard.
        limit = 25 if kind == 'sitemap' else 8
        if kind == 'sitemap':
            # Prefer actionable event announcements over administrative notices.
            articles.sort(key=lambda x: not bool(re.search(r'workshop|hoi-thao|cuoc-thi|tham-quan|minh-chung|giao-luu|hoi-nghi|hien-mau|tinh-nguyen|ky-niem',x[1])))
        if kind == 'listing' and fetcher.robots[next(iter(fetcher.robots))].crawl_delay('*'):
            limit = 4
        for link,title,content in articles[:limit]:
            try:
                page = Page(content or fetcher.fetch(link))
                text = page.body()
                meta_title = clean(page.meta.get('og:title')).split(' | ')[0]
                title = meta_title if candidate(meta_title) else clean(title or meta_title or source.get('title') or source['name'])
                if len(text)<120:
                    raise ValueError('Không lấy được nội dung bài')
                if not candidate(title) and kind!='article':
                    continue
                events.append(event_from(title,text,link,name,page.links))
            except Exception as e:
                failures.append(f'{title[:65]}: {e}')
        health['detail'] = f'Đọc {len(events)}/{len(articles)} bài ứng viên; giới hạn {limit} bài/lượt.'
        if failures or not events or len(articles)>limit:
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


def scan(as_of=None):
    data = read_data()
    previous = {e['id']:e for e in data['events']}
    sources = json.loads(SOURCE_FILE.read_text(encoding='utf-8'))
    today = as_of or now().date().isoformat()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(collect,sources):
            results.append(result)
    added = 0
    for events,health in results:
        for e in events:
            old = previous.get(e['id'])
            e['first_seen'] = old.get('first_seen',e['checked']) if old else e['checked']
            e['changed'] = bool(old and any(old.get(k)!=e.get(k) for k in ('dates','links','recognition','title')))
            if not old:
                added += 1
            previous[e['id']] = e
        health['checked'] = now().isoformat(timespec='seconds')
    previous = {key:e for key,e in previous.items() if e['source']=='Bài do bạn nhập' or candidate(e['title']) or e['url'].endswith('/ysc2027/')}
    for e in previous.values():
        e['status'] = status(e,today)
    stamp = now().isoformat(timespec='seconds')
    sources_status = [health for _,health in results]
    top = {'time':stamp,'new':added,'active':sum(e['status'] in ('active','urgent') for e in previous.values()),'ok':sum(s['state']=='ok' for s in sources_status)}
    data.update(events=list(previous.values()),sources=sources_status,updated=stamp,as_of=today,history=[top]+data.get('history',[])[:59])
    write_data(data)
    return data


def import_post(payload):
    title, body, url = (str(payload.get(k,'')).strip() for k in ('title','body','url'))
    if not title or not body or not web_url(url):
        raise ValueError('Cần tên, nội dung và link bài gốc hợp lệ.')
    e = event_from(title,body,url,'Bài do bạn nhập')
    e['first_seen']=e['checked']
    e['status']=status(e,now().date().isoformat())
    data=read_data()
    data['events']=[x for x in data['events'] if x['id']!=e['id']]+[e]
    write_data(data)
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

