"""Render the public scan as a Markdown report for GitHub notifications."""
import datetime as dt
from radar import pending_date, read_data
from drl import RUBRIC


def report(data):
    today = data['as_of']
    public=[e for e in data['events'] if e.get('source')!='Bài do bạn nhập']
    events = [e for e in public if e['status'] in ('urgent', 'active')]
    events.sort(key=lambda e: min((d['date'] for d in e['dates']
                                   if d['date'] >= today), default='9999'))
    sources = data['sources']
    complete = sum(s['state'] == 'ok' for s in sources)
    new_ids=set(data.get('new_ids',[]))
    changed_ids=set(data.get('changed_ids',[]))
    cutoff=(dt.date.fromisoformat(today)-dt.timedelta(days=14)).isoformat()
    review=[e for e in public if e.get('status')=='review' and any(pending_date(d,today) for d in e['dates'])]
    review.extend(e for e in public if e['status']=='unknown' and e.get('published') and e['published']>=cutoff and e.get('notice')!='retrospective')
    closed=[e for e in public if e['status']=='closed_registration']
    kinds={'event':'Hoạt động','registration':'Hạn đăng ký/nộp bài','registration_open':'Mở đăng ký','proof':'Hạn minh chứng','recognition_end':'Hạn tích lũy'}
    lines = [f"## Campus Radar — {data['updated'][:16].replace('T', ' ')} (giờ Việt Nam)",
             f"**{len(events)} bài còn mốc thời gian** · {len(review)} bài cần đối chiếu · {len(closed)} bài qua hạn đăng ký · {complete}/{len(sources)} nguồn đọc đủ trong phạm vi quét.",
             f"{sum(e['id'] in new_ids for e in events)} sự kiện mới · {sum(e['id'] in changed_ids for e in events)} sự kiện thay đổi · {sum(e['status']=='urgent' for e in events)} sắp đến hạn.",
             "Kiểm tra đối tượng tham gia, hạn đăng ký và ghi nhận ĐRL trong bài gốc.",
             f"[Bảng tiểu mục tham khảo 1028]({RUBRIC['url']}) · [Quy chế 2026–2027]({RUBRIC['current_url']}). {RUBRIC['note']}", '']
    deadlines=[]
    for e in events:
        for d in e['dates']:
            if d['kind'] in ('registration','proof','recognition_end') and pending_date(d,today) and d['date']<=(dt.date.fromisoformat(today)+dt.timedelta(days=2)).isoformat():
                deadlines.append((d['date'],d['time'],kinds[d['kind']],e))
    if deadlines:
        lines.append('### ⚠️ Hạn đăng ký / minh chứng trong 2 ngày')
        for day,clock,kind,e in sorted(deadlines,key=lambda row:row[:2]):
            lines.append(f"- {day} {clock} · {kind} — [{e['title']}]({e['url']})")
        lines.append('')
    for e in events:
        dates = sorted((d for d in e['dates'] if pending_date(d,today)),key=lambda d:d['date'])
        code = e['category']['code'] or 'Chưa rõ'
        mark='🆕 ' if e['id'] in new_ids else '🔄 ' if e['id'] in changed_ids else ''
        category=e['category']
        lines.extend([f"### {mark}{e['title']}", f"- Nguồn: {e['source']} · Đọc: {e.get('checked','')[:16].replace('T',' ')}",
                      f"- {'ĐRL '+category.get('confidence','dự kiến')}: {code} — {category.get('label','')}",
                      f"- [Bài gốc]({e['url']})"])
        if category.get('condition'):
            lines.append(f"- Điều kiện đối chiếu: {category['condition']}")
        if category.get('alternatives'):
            lines.append(f"- Mục cần cân nhắc thêm: {', '.join(category['alternatives'])}")
        if category.get('evidence'):
            lines.append(f"- Căn cứ phân loại: {category['evidence']}")
        for d in dates:
            date=d['date'][8:10]+'/'+d['date'][5:7]+'/'+d['date'][:4]
            if d.get('start_date'):
                date=d['start_date']+' → '+date
            lines.append(f"- {kinds.get(d['kind'],d['kind'])}: {date} {d['time']}"+('–'+d['end_time'] if d.get('end_time') else '')+(' (năm suy từ nguồn)' if d.get('inferred') else '')+(' (dự kiến trong bài)' if d.get('tentative') else ''))
        for field,label in [('location','Địa điểm'),('audience','Đối tượng'),('eligibility','Điều kiện'),('organizer','Đơn vị'),('format','Hình thức')]:
            if e.get('details',{}).get(field):
                lines.append(f"- {label}: {e['details'][field]}")
        if e.get('recognition'):
            lines.append(f"- Ghi nhận: {e['recognition']}")
        for link in e['links']:
            state={'closed':' — có thông báo đóng','broken':' — HTTP 404/410','reachable':' — truy cập được, cần đối chiếu trạng thái form','unknown':' — chưa xác minh'}.get(link.get('state'),'')
            form_title=f" · Tên biểu mẫu đọc được: {link['form_title']}" if link.get('form_title') else ''
            lines.append(f"- [Link trong bài]({link['url']}){state}{form_title}")
        for alias in e.get('aliases',[])[:3]:
            lines.append(f"- [Nguồn đối chiếu: {alias['source']}]({alias['url']})")
        lines.append('')
        if sum(len(line) for line in lines)>48_000:
            lines.append('Báo cáo dài: xem danh sách đầy đủ trên dashboard.')
            break
    if review:
        lines.extend(['### Cần đối chiếu ngày, nguồn hoặc thay đổi lịch',
                      *[f"- [{e['title']}]({e['url']}) — {e['source']} · {('Đọc lại thất bại / dữ liệu cũ' if e.get('verification') in ('failed','stale') else 'Ngày hoặc lịch chưa xác minh')}" for e in review[:20]],''])
    if closed:
        lines.extend(['### Đã qua hạn đăng ký / biểu mẫu đóng',
                      *[f"- [{e['title']}]({e['url']}) — kiểm tra nếu có đợt bổ sung." for e in closed[:20]],''])
    errors=[s for s in sources if s['state']=='error']
    top=data.get('history',[{}])[0]
    if errors or top.get('recheck_failed'):
        lines.extend(['### ⚠️ Kiểm tra hệ thống',f"- {len(errors)} nguồn lỗi; {top.get('recheck_failed',0)} bài cũ đọc lại thất bại.",
                      *[f"- {s['name']} ({s.get('failure_streak',1)} lượt lỗi): {s['detail'][:160]}" for s in errors[:12]],''])
    if data.get('rubric_health',{}).get('state') in ('changed','error'):
        lines.extend(['### ⚠️ Theo dõi quy chế ĐRL','Trang quy chế đã thay đổi hoặc không đọc được. Cần đối chiếu lại bảng tiểu mục trước khi áp dụng các mã dự kiến.',''])
    lines.extend(['### Nguồn chưa kiểm tra đầy đủ',
                  ', '.join(s['name'] for s in sources if s['state'] != 'ok') or 'Không có.',
                  '', 'OCR poster trong lượt: '+str(data.get('history',[{}])[0].get('ocr',0))+' ảnh đọc thành công (không tính cache).',
                  '[Xem dashboard và các bài cần xác minh](https://sungtri2008-oss.github.io/CampusRadar/)',
                  '[Lịch sử kiểm tra](https://github.com/sungtri2008-oss/CampusRadar/actions/workflows/radar.yml)'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    print(report(read_data()))
