# Campus Radar V3

[Website](https://sungtri2008-oss.github.io/CampusRadar/) · [Báo cáo 12:00 / 21:00](https://github.com/sungtri2008-oss/CampusRadar/issues/1) · [Lịch sử quét](https://github.com/sungtri2008-oss/CampusRadar/actions/workflows/radar.yml)

Theo dõi hoạt động sinh viên HCMUS, mốc đăng ký/minh chứng, thông tin điểm rèn luyện và nguồn công khai. GitHub Pages và GitHub Actions standard runner cho repo public, Python và Tesseract đều được dùng trong phạm vi miễn phí. Không cần ChatGPT Plus hoặc API AI trả phí.

## Sử dụng

- Mở website, lọc sự kiện theo hạn, mục ĐRL, hình thức, bài mới hoặc cập nhật. Lịch có chế độ tháng/tuần. Có giao diện sáng/tối, nút cài ứng dụng (trình duyệt hỗ trợ PWA), bản sao JSON và lịch sử trên GitHub.
- Check event ngay mở workflow; chọn Run workflow (nhánh main). Khi quét xong, mở lại dashboard. Schedules: 05:00 và 14:00 UTC, tương ứng 12:00 và 21:00 ICT. GitHub có thể trì hoãn lượt chạy; theo dõi Actions nếu quá lâu.
- Theo dõi Issue #1 để nhận thông báo GitHub. Tùy chọn thông báo email/web do tài khoản GitHub quản lý. Không cần app password để nhận thông báo qua Issue.
- Thêm bài viết: dán nội dung/link hoặc chọn ảnh PNG/JPG/WebP. Tesseract.js v6 chạy nhận dạng Việt/Anh ngay trong trình duyệt; tải thư viện và mô hình OCR từ bản triển khai Pages (CDN dự phòng), ảnh không gửi lên máy chủ Campus Radar. Kiểm tra lại nội dung và các mốc trước khi lưu. Bài nhập, nguồn riêng và dấu lưu ở localStorage; tải bản sao JSON để lưu ngoài trình duyệt. Bản sao chứa cả nội dung riêng, chỉ lưu cho mình.

## Thu thập và phân tích

- `sources.json` gồm website trường/khoa, U-Sci Hub, 37 RSS niêm yết của Đoàn trường dành riêng cho từng Đoàn khoa, Liên chi hội, CLB/đội/nhóm ([danh mục chính thức](https://doantn.hcmus.edu.vn/niem-yet-hoat-dong/)), cùng đường dẫn/từ khóa tìm Facebook. Niêm yết có thể là thông tin retrospect; xem ngày và bài gốc.
- Lượt quét tuân thủ robots.txt, giới hạn bài, giới hạn kích thước và tốc độ theo host. Sitemap ưu tiên bài cập nhật hoặc chưa đọc; nguồn lỗi giữ dữ liệu cũ. Trạng thái `ok` chỉ cho biết đã đọc đủ các ứng viên trong phạm vi truy vấn, không đảm bảo mọi sự kiện đã được phát hiện.
- Poster website công khai: GitHub Actions cài Tesseract `vie+eng` và đóng gói tài nguyên OCR chạy trình duyệt, ưu tiên bài thiếu ngày hoặc nội dung ngắn, tối đa 12 ảnh mỗi lượt; giới hạn kích thước và timeout. Cache OCR giảm chi phí xử lý. Nếu cài thất bại, lượt quét text vẫn chạy. OCR có thể sai chữ, ngày hoặc thiếu thông tin.
- Ngày lấy từ bài, trường ngày/thời gian đi cùng căn cứ. Ngày thiếu năm chỉ suy từ năm trong cùng dòng hoặc ngày công bố rõ ràng, và gắn nhãn. Không suy ngày từ thời gian quét. Điểm rèn luyện dự kiến theo Sổ tay 2025/QĐ 1028; đối chiếu quy chế mới năm 2026 tại https://stsv.hcmus.edu.vn/quy-che-diem-ren-luyen. Có thể hiển thị tiểu mục nếu bài viết ghi rõ. Không tự cộng điểm.
- Link form được kiểm tra HTTP/robots với danh sách miền giới hạn và không gửi form. `reachable` chỉ nghĩa là đọc được URL; `closed` khi nhận diện thông báo đóng; `unknown` khi bị chặn/chưa xác minh. Không coi một HTTP 200 là chắc chắn đang nhận đăng ký.
- Facebook chưa có quyền đọc trực tiếp. Các nguồn có trạng thái thủ công. Nếu có app/token được Meta phê duyệt Page Public Content Access, khai `page_id` trong từng nguồn và secret `RADAR_META_TOKEN` trong GitHub Actions; V3 có adapter Graph API cho tối đa 50 bài mới. Không đưa token/cookie vào repository. Chưa có token trong triển khai hiện tại; không vượt giới hạn đăng nhập hay truy cập.
- Mỗi lần quét cập nhật `docs/events.json` và có lịch sử qua commit. Bản sao người dùng tải riêng không đồng bộ lên repo.

## Chạy trên máy tính

Cài Python 3.11+, mở `Start-CampusRadar.cmd` hoặc `python server.py`; trình duyệt mở http://127.0.0.1:8765. `python radar.py --scan` để quét; cài Tesseract và gói ngôn ngữ `vie`, `eng` nếu muốn OCR tự động tại máy. Không cần cài Tesseract để đọc website hoặc dùng OCR trình duyệt.

`python -m unittest test_radar -v` chạy kiểm thử. `--date YYYY-MM-DD` chỉ dùng kiểm thử trạng thái lịch sử.

## Bảo trì

Thêm/sửa official website hoặc RSS trong `sources.json`. Link nguồn Facebook và nguồn riêng trên web dành cho đối chiếu thủ công. Theo dõi mục Nguồn/Lịch sử để phát hiện lỗi; điều chỉnh parser khi trường thay đổi website. GitHub có thể ngừng scheduled workflow nếu repository công khai không hoạt động trong thời gian dài; kiểm tra định kỳ. Chính sách dịch vụ miễn phí có thể thay đổi trong tương lai.

## V3 — Độ chính xác và độ bao phủ

- Phòng CTSV có API công khai thực sự của website (`/api/news/latest`), lấy 60 bài gần nhất có nội dung, slug và ngày tạo. Sitemap tiếp tục quét luân phiên các bài cũ/có sửa để bổ sung. WordPress của trường, Đoàn trường, Địa chất và các trang thông báo CNTT/Sinh học bổ sung nguồn chính thức. Mỗi lần quét đọc lại tối đa 35 bài đang còn mốc khi bài biến mất khỏi danh sách tin mới. Trạng thái nguồn lưu số ứng viên, số đọc, lỗi liên tiếp và thời điểm lần đọc đủ cuối.
- ĐRL tham khảo từ Phụ lục QĐ 1028 (Sổ tay 2025, trang PDF 128 trở đi), ghi điều kiện, bằng chứng, mã do bài gốc nêu hoặc phương án cần xác nhận. Trường đã cập nhật trang quy chế 2026 theo Thông tư 40/2026; chưa tìm thấy bảng tiểu mục mới cho khóa 2026. Hash phần tiêu chí được kiểm tra mỗi lượt để báo thay đổi; người bảo trì cập nhật quy tắc theo văn bản chính thức trước khi áp dụng. Không tự cộng điểm.
- Ngày lấy từ ngữ cảnh nguồn và giữ căn cứ. Khoảng ngày, ngày mở/hạn đăng ký và hạn minh chứng khác nhau. OCR là mốc cần xác nhận; bài hoãn, dữ liệu cũ/đọc lại thất bại hoặc thiếu ngày phải đối chiếu. Tên biểu mẫu đọc được (nếu có) hiển thị cạnh link; HTTP 200 không xác nhận form đúng hoặc đang mở.
- Báo cáo liệt kê hạn trong 2 ngày, bài cần đối chiếu, nguồn đọc thất bại và thông báo khi workflow lỗi. Website cảnh báo nếu dữ liệu quá 18 giờ chưa cập nhật. Github có thể trì hoãn hoặc tắt lịch do quy định dịch vụ. Nguồn Facebook vẫn cần quyền Meta để tự động đọc, nguồn niêm yết không bảo đảm chứa mọi bài đăng Facebook.
