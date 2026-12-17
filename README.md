# Campus Radar — HCMUS

Trợ lý theo dõi sự kiện sinh viên, miễn phí, chạy Python 3.11+ và trang web tĩnh. Không cần ChatGPT Plus, không cần API trả phí, không cần Node hoặc cài thư viện để chạy bản này.

- [Mở Campus Radar](https://sungtri2008-oss.github.io/CampusRadar/).
- [Nhận báo cáo 12:00 và 21:00](https://github.com/sungtri2008-oss/CampusRadar/issues/1). Bấm Subscribe nếu chưa theo dõi; khi GitHub bật thông báo email hoặc web cho cuộc thảo luận đang theo dõi, bạn sẽ nhận các báo cáo từ bot. Báo cáo chỉ chứa dữ liệu sự kiện công khai.

## Chạy ngay trên Windows

1. Giải nén cả thư mục, giữ nguyên cấu trúc `docs/` và `sources.json`.
2. Mở `Start-CampusRadar.cmd`, hoặc mở Terminal trong thư mục và chạy `python server.py`.
3. Trình duyệt mở `http://127.0.0.1:8765`. Bấm **Check event ngay** để quét lại. Có thể quét bằng Terminal với `python radar.py --scan`.
4. Để bổ sung bài Facebook chưa được truy cập tự động, mở **Thêm bài viết**, dán nội dung và đường dẫn bài gốc. Không nhập dữ liệu riêng tư. Danh sách đã lưu / đã tham gia nằm trong storage của trình duyệt.

Quét có thể mất vài phút vì chương trình giới hạn số trang và tôn trọng robots.txt, crawl-delay. Khi một nguồn gặp lỗi, những bài đã lưu từ lần trước vẫn được giữ. Lịch sử quét và dữ liệu công khai nằm trong `docs/events.json` (JSON dễ sao lưu, đồng bộ và đọc trên GitHub Pages; không cần vận hành cơ sở dữ liệu riêng).

## Triển khai miễn phí lên GitHub

- Tạo repository public mới của bạn và tải nội dung thư mục này lên nhánh mặc định, bao gồm `.github/workflows/radar.yml` và `docs/`. Chỉ công khai nội dung được phép công khai; không đưa thông tin cá nhân, tài khoản, mật khẩu, cookie, hoặc bài đã nhập riêng tư vào repo.
- Vào **Settings → Pages → Build and deployment → Source → GitHub Actions**. Workflow có bước deploy chính thức nên không phụ thuộc việc GITHUB_TOKEN có kích hoạt build khi push hay không.
- Vào **Actions → Campus Radar → Run workflow**. Lần đầu sẽ cập nhật dữ liệu và xuất link GitHub Pages; có thể bấm nút Check event trên web để đi tới workflow này và chạy theo ý muốn.
- Workflow đăng báo cáo vào Issue #1 sau khi xuất bản dashboard. Nếu triển khai trên một repo khác, tạo issue để nhận báo cáo, rồi thay số issue và đường dẫn repo trong `report_issue.py` và workflow. Không cần Gmail app password khi dùng thông báo GitHub.
- Lịch cấu hình 05:00 và 14:00 UTC, tương ứng 12:00 và 21:00 giờ Việt Nam. GitHub có thể chạy chậm hơn giờ yêu cầu. Scheduled workflow của repo public có thể bị ngừng sau 60 ngày repo không hoạt động; kiểm tra Actions định kỳ.
- Tính năng email tùy chọn: trong **Settings → Secrets and variables → Actions**, thêm `RADAR_MAIL_FROM`, `RADAR_MAIL_TO` và `RADAR_MAIL_PASSWORD` (mật khẩu ứng dụng Gmail của tài khoản gửi do bạn tự tạo, nếu tài khoản hỗ trợ). Không đặt mật khẩu vào file. Workflow sẽ bỏ qua email nếu một trong các secret chưa có. Khi đã cấu hình, email gửi danh sách hoạt động có mốc còn hạn, link gốc và danh sách nguồn chưa quét đủ.

GitHub Actions standard runner và Pages của repository public thuộc phạm vi miễn phí hiện có; chính sách dịch vụ có thể thay đổi. Không cấu hình runner trả phí hay AI API tính phí.

## Phạm vi và cách đọc kết quả

- Danh sách nguồn ưu tiên website chính thức của trường, CTSV (sitemap có nội dung bài viết được render sẵn), Đoàn trường RSS, khoa và website học tập/NCKH. Các ứng viên được lọc theo tiêu đề, đọc nội dung và tìm mốc ngày đầy đủ `DD/MM/YYYY`. Một giới hạn bài/lượt giảm tải cho máy nguồn. Mục `Nguồn theo dõi` ghi số bài đọc được, lỗi, và phạm vi giới hạn. Không coi kết quả là toàn bộ hoạt động trong trường.
- Deadline trích xuất bằng quy tắc tiếng Việt, lưu đoạn văn bản làm căn cứ. Không tự gán ngày khi nguồn không rõ. Các ngày chưa đủ năm, poster ảnh, ngày dự kiến, các khoảng thời gian nhiều ngày và bài dạng recap cần đối chiếu thủ công. Chỉ có mốc tương lai không đồng nghĩa vẫn mở đăng ký, đối tượng phù hợp, hoặc được ghi nhận điểm. UI có bộ lọc ngày đăng ký đã qua và ngày chưa rõ.
- Phân loại ĐRL dự kiến dùng khung chi tiết STSV2025_ONLINE.pdf (trang 128–134, Quyết định 1028/QĐ-KHTN-CTSV). Trường đăng quy định chung 2026 tại https://stsv.hcmus.edu.vn/quy-che-diem-ren-luyen. Quy định chi tiết hiện áp dụng cho khóa 2026 cần xác minh lại từng học kỳ; không tự cộng điểm. Có thể sửa danh sách `RULES` trong `radar.py` khi trường cập nhật quy chế.
- Facebook: không có quyền truy cập Graph API cho các fanpage của trường và dịch vụ tìm kiếm hiện chặn truy cập Facebook. Bản này cung cấp liên kết nguồn / truy vấn tìm kiếm để kiểm tra thủ công và nhập bài. Các nguồn này hiện màu vàng, không bị tính là đã đọc. Muốn tự động hóa Facebook, cần một nguồn feed/API được cấp quyền. Không thu thập cookie, giả lập đăng nhập hoặc vượt chặn.
- Chưa tích hợp LLM hoặc OCR. Bản đầu ưu tiên kiểm chứng đường thu thập và tránh bịa sự kiện. OCR cục bộ hoặc model mã nguồn mở chạy tại máy có thể bổ sung trong giai đoạn sau, không cần trả phí.

## Kiểm thử

`python -m unittest test_radar` — kiểm tra parser, ngày, link, phân loại và trạng thái. `python radar.py --scan --date YYYY-MM-DD` chỉ dùng để đánh giá dữ liệu theo một ngày kiểm thử cụ thể, khi vận hành bình thường dùng `--scan`.

## Bảo trì

Thêm nguồn website HCMUS vào `sources.json` với `type`: `listing`, `feed`, `sitemap`, `article`; nguồn mạng xã hội `social` hiển thị đường dẫn cho kiểm tra thủ công. Theo dõi trạng thái lỗi, chỉnh bộ chọn nguồn khi trường thay đổi website, xem lại quy tắc điểm mỗi học kỳ. Sao lưu `docs/events.json` khi chuyển sang repo hoặc máy mới. Để có báo cáo tiệm cận trợ lý tìm kiếm, bước tiếp theo là đánh giá độ bao phủ trên các fanpage với nguồn truy cập hợp lệ và đối chiếu vài lượt thực tế.
