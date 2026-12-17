"""Evidence-based suggestions using the university's detailed 2020 rubric."""
import re
import unicodedata

RUBRIC = {
    'name': '1028/QĐ-KHTN-CTSV (04/09/2020), Sổ tay 2025, phụ lục trang 126–133',
    'url': 'https://hcmus.edu.vn/wp-content/uploads/2025/08/STSV2025_ONLINE.pdf#page=128',
    'current_url': 'https://stsv.hcmus.edu.vn/quy-che-diem-ren-luyen',
    'note': 'Sổ tay 2026–2027 đã đăng khung mới của Thông tư 40/2026. Chưa xác minh được bảng tiểu mục mới áp dụng khóa 2026; các mã theo 1028 chỉ là tham khảo.',
}

# Conditions are deliberately more specific than a single event keyword.
# The first match in the title is considered the activity's primary purpose.
RULES = [
    ('3.9', 'Tìm hiểu lịch sử trường / tổ chức đoàn thể', r'(?:lich su|tim hieu).{0,55}(?:nha truong|hcmus|khoa hoc tu nhien|doan hoi)|hcmus in my heart', 'Hoàn thành chương trình tìm hiểu trường/Đoàn–Hội'),
    ('3.10', 'Đóng góp ý kiến xây dựng trường', r'(?:hien ke|gop y|lay y kien|doi thoai).{0,100}(?:nha truong|hcmus|sinh vien|lanh dao|van ban|hoi dong thanh nien)|(?:nha truong|hoi dong thanh nien).{0,100}(?:hien ke|gop y|lay y kien)', 'Có đóng góp thực tế trong đợt lấy ý kiến hoặc đối thoại'),
    ('3.3', 'Huy động lực lượng cấp trường/khoa', r'huy dong luc luong|trieu tap.{0,45}(?:sinh vien|doan vien|dai bieu)', 'Có phân công/huy động chính thức cấp trường hoặc khoa'),
    ('4.2', 'Hiến máu tình nguyện', r'hien mau', 'Thực sự hiến máu và có giấy chứng nhận'),
    ('4.4', 'Tổ chức hoạt động tình nguyện', r'(?:tuyen|dang ky).{0,45}(?:ban to chuc|cong tac vien).{0,70}(?:tinh nguyen|cong dong)', 'Có vai trò BTC/CTV được xác nhận'),
    ('4.3', 'Tình nguyện trực tiếp vì cộng đồng', r'(?:tinh nguyen vien|chien dich tinh nguyen|mua he xanh|xuan tinh nguyen|tiep suc mua thi)', 'Có thời gian làm việc thực tế với cộng đồng và xác nhận'),
    ('4.5', 'Quyên góp cho cộng đồng', r'(?:quyen gop|ung ho).{0,65}(?:dong bao|hoan canh|quy|mien trung|thien tai|tre em)|^quyen gop', 'Thực hiện quyên góp trong đợt phát động'),
    ('4.6', 'Tuyên truyền pháp luật, phòng chống tệ nạn/dịch bệnh', r'phong.{0,4}chong.{0,30}(?:ma tuy|hiv|aids|dich benh|te nan|toi pham)|hiv/aids|hiv aids|khtn zero|(?:tim hieu|tuyen truyen|pho bien|tu van).{0,50}(?:hien phap|phap luat|luat lao dong)|sinh vien va phap luat', 'Hoàn thành hoạt động tuyên truyền hoặc cuộc thi do đơn vị phù hợp tổ chức'),
    ('2.2', 'Đánh giá môn học / khóa học', r'danh gia (?:mon hoc|khoa hoc)|khao sat.{0,40}(?:chat luong mon hoc|mon hoc)', 'Cần đáp ứng số lượng môn học và đối tượng theo quy chế'),
    ('2.3', 'Khảo sát / điều tra xã hội', r'khao sat|dieu tra xa hoi', 'Hoàn thành khảo sát được công nhận; đánh giá môn học thuộc tiêu chí 2.2 riêng'),
    ('3.8', 'Ngày hội việc làm / tư vấn tuyển sinh', r'ngay hoi viec lam|tu van tuyen sinh|ngay hoi sinh vien va doanh nghiep', 'Tham gia hoạt động từ cấp khoa trở lên'),
    ('3.2', 'Chứng nhận sức khỏe thể chất', r'thanh nien khoe|giai chay bo|thu thach suc khoe', 'Cần nhận giấy chứng nhận/danh hiệu sức khỏe thể chất'),
    ('3.1', 'Thi chính trị, lịch sử, văn hóa, thể thao', r'(?:cuoc thi|hoi thi|trac nghiem|thi truc tuyen).{0,110}(?:chinh tri|chinh luan|lich su|van hoa|ban sac|khang chien|mac.?lenin|ho chi minh|the thao|quan doi)|thanh nien quan doi', 'Hoàn tất vòng đầu; xác minh cấp khoa hoặc cấp trường trở lên'),
    ('1.7', 'Tổ chức cuộc thi học thuật', r'(?:tuyen|dang ky).{0,40}(?:ban to chuc|cong tac vien).{0,90}(?:hoc thuat|olympic|hackathon|lap trinh)', 'BTC/CTV cuộc thi từ cấp khoa, có xác nhận'),
    ('1.6', 'Cuộc thi học thuật', r'(?:cuoc thi|hoi thi|olympic|hackathon).{0,100}(?:hoc thuat|tin hoc|lap trinh|toan|sinh hoc|hoa hoc|vat ly|khoa hoc|nghien cuu|an ninh mang|tri tue nhan tao)|hackathon|olympic', 'Hoàn tất vòng đầu; cần xác minh quy mô từ cấp khoa'),
    ('1.9', 'Chuyên đề học thuật, kỹ năng, nghiên cứu, hướng nghiệp', r'seminar|hoi nghi khoa hoc|(?:workshop|hoi thao|talkshow|webinar|tap huan|chuyen de|dien dan|tham quan|hoi cho).{0,110}(?:hoc thuat|ky nang|huong nghiep|nghien cuu|khoa hoc|cong nghe|doanh nghiep|chuyen nganh|tam ly|suc khoe tinh than|lap trinh)|on tap.{0,35}(?:mon|co so lap trinh|cuoi ky)', 'Có tham gia chuyên đề thực tế, đủ điều kiện ghi nhận của đơn vị'),
    ('3.5', 'Hoạt động nội bộ cấp lớp', r'(?:sinh hoat|hoat dong).{0,40}(?:cap lop|noi bo (?:lop|chi doan|chi hoi))', 'Có xác nhận cán sự lớp hoặc BCH Chi đoàn/Chi hội'),
]

VALID_CODES = {f'{group}.{i}' for group, maximum in [(1,9),(2,3),(3,14),(4,8),(5,4)] for i in range(1,maximum+1)}


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.lower().replace('đ','d')) if unicodedata.category(c) != 'Mn')


def classify(title, body):
    plain = fold(body)
    denied=re.search(r'(?im)(?:khong (?:duoc )?(?:cong|tinh|ghi nhan)|khong co)[^\n.]{0,35}(?:diem ren luyen|\bdrl\b)',plain)
    if denied:
        return {'code':'','label':'Bài nêu không ghi nhận ĐRL','confidence':'được nêu trong bài','evidence':body[denied.start():denied.end()]}
    explicit = []
    # Match only a statement connecting the activity's DRL to a specific item.
    pattern = r'(?im)(?:diem ren luyen|\bdrl\b)[^\n.;]{0,65}?(?:tieu muc|muc)\s*([1-5]\.\d{1,2})\b|(?:tieu muc|muc)\s*([1-5]\.\d{1,2})\s+(?:diem ren luyen|drl)'
    for hit in re.finditer(pattern, plain):
        code = hit.group(1) or hit.group(2)
        line = body[body.rfind('\n', 0, hit.start())+1:body.find('\n', hit.end()) if '\n' in body[hit.end():] else len(body)]
        if code in VALID_CODES and not re.search(r'khong (?:duoc |tinh |ghi nhan |cong |thuoc )|khong phai|vi du|tham khao|du kien', fold(line)):
            for item in re.findall(r'(?<!\d)[1-5]\.\d{1,2}(?!\d)',fold(line)):
                if item in VALID_CODES:
                    explicit.append((item,line[:240]))
    codes = {code for code, _ in explicit}
    if len(codes) == 1:
        code, evidence = explicit[0]
        return {'code':code,'label':'Tiểu mục ghi trong bài','confidence':'được nêu trong bài','evidence':evidence,'rubric':RUBRIC['name']}
    if len(codes) > 1:
        return {'code':'','label':'Có nhiều mã trong bài','confidence':'cần đối chiếu','alternatives':sorted(codes),'evidence':'Bài nêu nhiều tiểu mục; cần xác nhận vai trò tham gia.'}

    if re.search(r'chuong trinh (?:trao doi|he\b|lanh dao tre|thuc tap)',fold(title)):
        return {'code':'','label':'Cần xác nhận vai trò và điều kiện tham gia','confidence':'chưa xác định','condition':'Chương trình dài hạn cần xác nhận tư cách tham gia và việc ghi nhận của trường.'}

    # Only use short source passages; avoid matching separate paragraphs or a general navigation menu.
    passages = [(title, 'Tiêu đề')]
    for line in body.splitlines():
        if 8 <= len(line) <= 650 and re.search(r'tham gia|to chuc|cuoc thi|chuong trinh|workshop|seminar|hoi thao|tuyen|moi|khao sat|hien mau|gop y|trieu tap|huy dong|hien ke|doi thoai',fold(line)):
            passages.append((line,'Nội dung'))
    proposals = []
    for text, where in passages[:90]:
        hay = fold(' '.join(text.split()))
        if re.search(r'khong (?:duoc|tinh|cong) (?:diem|drl)|chi danh cho (?:giang vien|hoc vien cao hoc|nghien cuu sinh)',hay):
            continue
        matches = [(code,label,condition) for code,label,rule,condition in RULES if re.search(rule,hay)]
        if matches:
            # A named health/legal/academic subject takes precedence over generic format.
            for code,label,condition in matches:
                if code not in [p['code'] for p in proposals]:
                    proposals.append({'code':code,'label':label,'confidence':'dự kiến theo 1028','evidence':where+' — '+text.strip()[:240],'condition':condition,'rubric':RUBRIC['name'],'rubric_url':RUBRIC['url']})
            if where == 'Tiêu đề':
                break
    if proposals:
        chosen = proposals[0]
        if chosen['code']=='1.9' and re.search(r'hoi nghi khoa hoc',fold(title)) and re.search(r'nop bai|tom tat bao cao|abstract',plain):
            chosen['condition'] += '; tác giả báo cáo nghiên cứu cần đối chiếu riêng mục 1.5'
            chosen['alternatives']=['1.5']
        if len(proposals)>1:
            chosen['alternatives']=list(dict.fromkeys(chosen.get('alternatives',[])+[p['code'] for p in proposals[1:]]))
        return chosen
    if re.search(r'workshop|hoi thao|talkshow|chuyen de|tap huan',fold(title)):
        topic=re.search(r'(?im)^.{0,200}(?:sức khỏe tinh thần|kỹ năng|hướng nghiệp|nghiên cứu khoa học|chuyên ngành|học thuật).{0,150}$',body)
        if topic:
            return {'code':'1.9','label':'Chuyên đề học thuật, kỹ năng, nghiên cứu, hướng nghiệp','confidence':'dự kiến theo 1028','evidence':topic.group().strip()[:240],'condition':'Cần xác nhận hoạt động được ghi nhận và đủ điều kiện tham gia','rubric':RUBRIC['name'],'rubric_url':RUBRIC['url']}
    return {'code':'','label':'Cần đối chiếu','confidence':'chưa xác định'}
