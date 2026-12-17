"""Optional Gmail delivery. Secret values never enter the public snapshot."""
import os
import smtplib
from email.message import EmailMessage
from radar import read_data
from report_issue import report


def main():
    sender=os.getenv('RADAR_MAIL_FROM')
    password=os.getenv('RADAR_MAIL_PASSWORD')
    recipient=os.getenv('RADAR_MAIL_TO')
    if not all((sender,password,recipient)):
        print('Email chưa được cấu hình; dashboard đã được cập nhật.')
        return
    data=read_data()
    msg=EmailMessage()
    msg['From'],msg['To'],msg['Subject']=sender,recipient,'Campus Radar | Báo cáo sự kiện HCMUS'
    msg.set_content(report(data))
    with smtplib.SMTP_SSL('smtp.gmail.com',465,timeout=20) as client:
        client.login(sender,password)
        client.send_message(msg)


if __name__=='__main__':
    main()
