import unittest
from radar import Page, candidate, classify, event_from, status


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


if __name__=='__main__':
    unittest.main()

