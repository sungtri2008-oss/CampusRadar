"""Optional Gmail delivery. Secret values never enter the public snapshot."""
import os
import smtplib
from email.message import EmailMessage
from radar import read_data


def main():
    sender=os.getenv('RADAR_MAIL_FROM')
    password=os.getenv('RADAR_MAIL_PASSWORD')
    recipient=os.getenv('RADAR_MAIL_TO')
    if not all((sender,password,recipient)):
        print('Email chưa được cấu hình; dashboard đã được cập nhật.')
        return
    data=read_data()
    events=[e for e in data['events'] if e['status'] in ('urgent','active')]
    events.sort(key=lambda e:min((d['date'] for d in e['dates'] if d['date']>=data['as_of']),default='9999'))
    lines=[f"Campus Radar — {data['as_of']}",f"{len(events)} sự kiện có mốc còn hạn; kiểm tra lại link gốc.", '']
    for e in events:
        lines.extend([e['title'],e['source'], f"ĐRL dự kiến: {e['category']['code'] or 'Chưa rõ'}", *[f"{d['kind']}: {d['date']} {d['time']}" for d in e['dates']],e['url'],*[l['url'] for l in e['links']],''])
    lines.append('Nguồn chưa quét đầy đủ: '+', '.join(x['name'] for x in data['sources'] if x['state']!='ok'))
    lines.append('Các bài thiếu ngày hoặc chưa xác minh được xem trên dashboard.')
    msg=EmailMessage()
    msg['From'],msg['To'],msg['Subject']=sender,recipient,'Campus Radar | Báo cáo sự kiện HCMUS'
    msg.set_content('\n'.join(lines))
    with smtplib.SMTP_SSL('smtp.gmail.com',465,timeout=20) as client:
        client.login(sender,password)
        client.send_message(msg)


if __name__=='__main__':
    main()

