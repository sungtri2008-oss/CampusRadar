import unittest
from radar import Page, candidate, classify, event_from, status, merge_events, scan_changes, pending_date, extract_dates, crawl_priority
from enrich import form_state, form_allowed


class RadarTests(unittest.TestCase):
    def test_workshop_dates_and_form(self):
        event=event_from('Workshop kỹ năng','Thời gian: 13g30 ngày 19/12/2026.\nHạn đăng ký: 18/12/2026.\nĐăng ký: https://forms.gle/test','https://ctsv.hcmus.edu.vn/news/test','CTSV')
        self.assertIn('2026-12-19',[d['date'] for d in event['dates']])
        self.assertEqual(event['category']['code'],'1.9')
        self.assertEqual(status(event,'2026-12-17'),'urgent')
        self.assertEqual(status(event,'2026-12-20'),'expired')
        self.assertEqual(event['links'][0]['url'],'https://forms.gle/test')

    def test_avoid_false_deadline(self):
        e=event_from('Hội thảo','Thực hiện Kế hoạch số 20 ngày 17/12/2026.','https://hcmus.edu.vn/test','HCMUS')
        self.assertEqual(status(e,'2026-12-17'),'unknown')
        self.assertEqual(classify('Kỷ niệm quân đội','Mời sinh viên tham gia')['code'],'')
        self.assertEqual(classify('Triệu tập sinh viên','Tham gia chương trình')['code'],'3.3')

    def test_parser(self):
        page=Page('<nav>Menu</nav><main><article><p>Thông báo hội thảo</p><a href="https://forms.gle/test">Đăng ký</a></article></main>')
        self.assertNotIn('Menu',page.body())
        self.assertIn('Đăng ký',page.body())
        self.assertTrue(candidate('Thông báo tổ chức Workshop'))
        self.assertFalse(candidate('Thông báo lễ tốt nghiệp'))

    def test_event_details_and_relative_date(self):
        event=event_from('Workshop AI','Thời gian: 08h30 ngày 19/12/2026\nĐịa điểm: Hội trường I\nĐối tượng: Sinh viên toàn trường\nHạn nộp minh chứng: 20/12/2026\nBan tổ chức: Đoàn khoa CNTT\nHình thức: Trực tiếp','https://hcmus.edu.vn/a','Trường')
        self.assertEqual(event['details']['location'],'Hội trường I')
        self.assertEqual(event['details']['audience'],'Sinh viên toàn trường')
        self.assertEqual(event['details']['organizer'],'Đoàn khoa CNTT')
        self.assertEqual(event['details']['format'],'Trực tiếp')
        self.assertTrue(any(d['kind']=='proof' for d in event['dates']))
        e=event_from('Workshop AI','Thời gian: 18/12\nHạn đăng ký: 17/12','https://hcmus.edu.vn/b','Trường', published='2026-12-16')
        self.assertTrue(any(x['date']=='2026-12-18' and x['inferred'] for x in e['dates']))

    def test_dedup_and_change(self):
        a=event_from('Workshop Kỹ năng AI','Thời gian: 19/12/2026','https://hcmus.edu.vn/a','Trường')
        b=event_from('Workshop Kỹ năng AI','Thời gian: 19/12/2026','https://fit.hcmus.edu.vn/b','Khoa')
        c=event_from('Workshop Kỹ năng AI','Thời gian: 21/12/2026','https://fit.hcmus.edu.vn/c','Khoa')
        merged=merge_events([a,b,c])
        self.assertEqual(len(merged),2)
        self.assertEqual(len(merged[0]['aliases']),1)
        updated=event_from('Workshop Kỹ năng AI','Thời gian: 19/12/2026\nHạn đăng ký: 18/12/2026','https://hcmus.edu.vn/a','Trường')
        self.assertTrue(scan_changes(a,updated))

    def test_poster_and_excluded_attendance_list(self):
        page=Page('<main><img src="poster.jpg" alt="Poster Workshop" width="800" height="1200"><img src="logo.png" width="40" height="40"></main>')
        self.assertEqual(len(page.images),1)
        self.assertFalse(candidate('Danh sách sinh viên tham gia hội nghị'))

    def test_date_range_and_form_status(self):
        e=event_from('Seminar','Thời gian: 15:30 - 17:00, 18/12/2026 (thứ sáu)','https://hcmus.edu.vn/a','Trường')
        self.assertEqual(e['dates'][0]['time'],'15:30')
        self.assertEqual(e['dates'][0]['end_time'],'17:00')
        e=event_from('Seminar','Thời gian: 18/12/2026, 13h30 - 15h30','https://hcmus.edu.vn/a','Trường')
        self.assertEqual(e['dates'][0]['end_time'],'15:30')
        self.assertTrue(pending_date({'kind':'event','date':'2026-12-18','time':'13:30'},'2026-12-18','14:00'))
        self.assertFalse(pending_date(e['dates'][0],'2026-12-18','16:00'))
        self.assertEqual(form_state(b'<p>This form is currently not accepting responses.</p>','https://docs.google.com/forms/test'),'closed')
        self.assertEqual(form_state(b'<script>no longer accepting responses</script><p>Register</p>','https://docs.google.com/forms/test'),'reachable')
        self.assertEqual(form_state(b'<p>Register</p>','https://docs.google.com/forms/test'),'reachable')
        self.assertFalse(form_allowed('https://docs.google.com.evil.test/forms'))

    def test_known_activity_classifications(self):
        self.assertEqual(classify('KHTN ZERO+', 'Cuộc thi tìm hiểu phòng chống ma túy')['code'],'4.6')
        self.assertEqual(classify('Tuổi trẻ hiểu đúng HIV/AIDS','Kiến thức HIV và AIDS')['code'],'4.6')
        self.assertEqual(classify('Cuộc thi tìm hiểu 80 năm ngày toàn quốc kháng chiến','Đoàn viên, sinh viên')['code'],'3.1')
        self.assertEqual(classify('Hội nghị mở rộng Đoàn khoa CNTT','Triệu tập sinh viên đại diện chi đoàn')['code'],'3.3')
        self.assertEqual(classify('Kỷ niệm 82 năm ngày thành lập Quân đội nhân dân Việt Nam','Mời sinh viên tham dự')['code'],'')
        self.assertEqual(classify('Workshop Đủ nắng hoa sẽ nở','Nâng cao nhận thức về chăm sóc sức khỏe tinh thần')['code'],'1.9')
        self.assertEqual(classify('Gửi góp ý xây dựng Nhà trường','Lấy ý kiến sinh viên')['code'],'3.10')
        self.assertEqual(classify('Khảo sát đánh giá môn học','Tham gia khảo sát')['code'],'2.2')
        self.assertEqual(classify('Workshop kỹ năng','Không cộng điểm rèn luyện cho hoạt động này')['code'],'')
        result=classify('Workshop kỹ năng','Hoạt động được ghi nhận điểm rèn luyện mục 1.9')
        self.assertEqual(result['confidence'],'được nêu trong bài')
        result=classify('Hoạt động','Điểm rèn luyện mục 1.9 hoặc 4.6 theo vai trò')
        self.assertEqual(result['code'],'')
        self.assertEqual(set(result['alternatives']),{'1.9','4.6'})

    def test_range_and_proof_deadline(self):
        dates=extract_dates('Thời gian đăng ký: từ 01/12 đến hết 04/12/2026.\nThời gian diễn ra: 05/12/2026.\nHạn nộp minh chứng: 06/12/2026.')
        self.assertEqual([(d['date'],d['kind']) for d in dates],[('2026-12-01','registration_open'),('2026-12-04','registration'),('2026-12-05','event'),('2026-12-06','proof')])
        dates=extract_dates('Thời gian: 20 – 21/03/2027')
        self.assertEqual(dates[0]['start_date'],'2027-03-20')
        self.assertEqual(dates[0]['date'],'2027-03-21')

    def test_publication_timestamp_is_not_an_event(self):
        dates=extract_dates('Tin từ khoa SEMINAR Thứ 4, 16/12/2026, 14:58 GMT+7 115 Lượt xem\nThời gian dự kiến: 15:30 - 17:00, 18/12/2026 (thứ sáu)')
        self.assertEqual([d['date'] for d in dates],['2026-12-18'])
        self.assertTrue(dates[0]['tentative'])

    def test_unverified_ocr_and_recent_sources(self):
        e=event_from('Workshop','Một chuyên đề học thuật.','https://hcmus.edu.vn/a','Trường',poster={'text':'Thời gian: 19/12/2026'})
        self.assertEqual(status(e,'2026-12-17'),'review')
        e=event_from('Hoãn Workshop kỹ năng','Thời gian: 19/12/2026','https://hcmus.edu.vn/a','Trường')
        self.assertEqual(status(e,'2026-12-17'),'review')
        e=event_from('Hội nghị','Xin gửi danh sách sinh viên đã tham gia. Thời gian: 19/12/2026','https://hcmus.edu.vn/a','Trường')
        self.assertEqual(status(e,'2026-12-17'),'retrospective')
        a=('https://hcmus.edu.vn/a','A','','2026-12-15')
        b=('https://hcmus.edu.vn/b','B','','2026-12-15')
        seen={a[0]:{'checked':'2026-12-16','modified':'2026-12-15'}}
        self.assertLess(crawl_priority(b,seen,set()),crawl_priority(a,seen,set()))
        self.assertLess(crawl_priority(a,seen,{a[0]}),crawl_priority(b,seen,{a[0]}))


if __name__=='__main__':
    unittest.main()
