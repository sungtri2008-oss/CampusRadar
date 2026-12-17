"""Render the public scan as a Markdown report for GitHub notifications."""
from radar import read_data


def report(data):
    today = data['as_of']
    events = [e for e in data['events'] if e['status'] in ('urgent', 'active')]
    events.sort(key=lambda e: min((d['date'] for d in e['dates']
                                   if d['date'] >= today), default='9999'))
    sources = data['sources']
    complete = sum(s['state'] == 'ok' for s in sources)
    lines = [f"## Campus Radar — {data['updated'][:16].replace('T', ' ')} (giờ Việt Nam)",
             f"**{len(events)} bài có mốc thời gian còn hạn** · {complete}/{len(sources)} nguồn đọc đủ trong lượt quét.",
             "Kiểm tra đối tượng tham gia, hạn đăng ký và ghi nhận ĐRL trong bài gốc.", '']
    for e in events:
        dates = sorted({f"{d['date']} {d['time']}".strip() for d in e['dates'] if d['date'] >= today})
        code = e['category']['code'] or 'Chưa rõ'
        lines.extend([f"### {e['title']}", f"- Nguồn: {e['source']}",
                      f"- Mốc trích xuất: {', '.join(dates)}",
                      f"- ĐRL dự kiến: {code}",
                      f"- [Bài gốc]({e['url']})"])
        for link in e['links']:
            lines.append(f"- [Link trong bài]({link['url']})")
        lines.append('')
    lines.extend(['### Nguồn chưa kiểm tra đầy đủ',
                  ', '.join(s['name'] for s in sources if s['state'] != 'ok') or 'Không có.',
                  '', '[Xem dashboard và các bài cần xác minh](https://sungtri2008-oss.github.io/CampusRadar/)',
                  '[Lịch sử kiểm tra](https://github.com/sungtri2008-oss/CampusRadar/actions/workflows/radar.yml)'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    print(report(read_data()))
