"""Render the public scan as a Markdown report for GitHub notifications."""
from radar import pending_date, read_data


def report(data):
    today = data['as_of']
    events = [e for e in data['events'] if e['status'] in ('urgent', 'active') and e.get('source')!='Bài do bạn nhập']
    events.sort(key=lambda e: min((d['date'] for d in e['dates']
                                   if d['date'] >= today), default='9999'))
    sources = data['sources']
    complete = sum(s['state'] == 'ok' for s in sources)
    new_ids=set(data.get('new_ids',[]))
    changed_ids=set(data.get('changed_ids',[]))
    kinds={'event':'Hoạt động','registration':'Hạn đăng ký/nộp bài','registration_open':'Mở đăng ký','proof':'Hạn minh chứng'}
    lines = [f"## Campus Radar — {data['updated'][:16].replace('T', ' ')} (giờ Việt Nam)",
             f"**{len(events)} bài có mốc thời gian còn hạn** · {complete}/{len(sources)} nguồn đọc đủ trong lượt quét.",
             f"{sum(e['id'] in new_ids for e in events)} sự kiện mới · {sum(e['id'] in changed_ids for e in events)} sự kiện thay đổi · {sum(e['status']=='urgent' for e in events)} sắp đến hạn.",
             "Kiểm tra đối tượng tham gia, hạn đăng ký và ghi nhận ĐRL trong bài gốc.", '']
    for e in events:
        dates = sorted((d for d in e['dates'] if pending_date(d,today)),key=lambda d:d['date'])
        code = e['category']['code'] or 'Chưa rõ'
        mark='🆕 ' if e['id'] in new_ids else '🔄 ' if e['id'] in changed_ids else ''
        lines.extend([f"### {mark}{e['title']}", f"- Nguồn: {e['source']}",
                      f"- {'ĐRL '+e['category'].get('confidence','dự kiến')}: {code}",
                      f"- [Bài gốc]({e['url']})"])
        for d in dates:
            date=d['date'][8:10]+'/'+d['date'][5:7]+'/'+d['date'][:4]
            lines.append(f"- {kinds.get(d['kind'],d['kind'])}: {date} {d['time']}"+('–'+d['end_time'] if d.get('end_time') else '')+(' (năm suy từ nguồn)' if d.get('inferred') else ''))
        for field,label in [('location','Địa điểm'),('audience','Đối tượng'),('organizer','Đơn vị'),('format','Hình thức')]:
            if e.get('details',{}).get(field):
                lines.append(f"- {label}: {e['details'][field]}")
        if e.get('recognition'):
            lines.append(f"- Ghi nhận: {e['recognition']}")
        for link in e['links']:
            state={'closed':' — có thông báo đóng','broken':' — HTTP 404/410','reachable':' — truy cập được, cần đối chiếu trạng thái form','unknown':' — chưa xác minh'}.get(link.get('state'),'')
            lines.append(f"- [Link trong bài]({link['url']}){state}")
        for alias in e.get('aliases',[])[:3]:
            lines.append(f"- [Nguồn đối chiếu: {alias['source']}]({alias['url']})")
        lines.append('')
        if sum(len(line) for line in lines)>48_000:
            lines.append('Báo cáo dài: xem danh sách đầy đủ trên dashboard.')
            break
    lines.extend(['### Nguồn chưa kiểm tra đầy đủ',
                  ', '.join(s['name'] for s in sources if s['state'] != 'ok') or 'Không có.',
                  '', 'OCR poster trong lượt: '+str(data.get('history',[{}])[0].get('ocr',0))+' ảnh đọc thành công (không tính cache).',
                  '[Xem dashboard và các bài cần xác minh](https://sungtri2008-oss.github.io/CampusRadar/)',
                  '[Lịch sử kiểm tra](https://github.com/sungtri2008-oss/CampusRadar/actions/workflows/radar.yml)'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    print(report(read_data()))
