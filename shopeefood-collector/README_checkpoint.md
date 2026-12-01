# Checkpoint & Resume

Cập nhật từ 6 file Python đã gửi. Chỉ dùng với dữ liệu/lưu lượng được phép thu thập. Không tự replay request, không tự tiếp tục sau lỗi xác thực/giới hạn truy cập.

## Cài đặt (Windows PowerShell)
Sao lưu thư mục source trước. Chép các file Python từ ZIP vào thư mục shopeefood-collector, ghi đè các module cùng tên. Không ghi đè data/. Không chạy patch_collector.py nữa; parser đã tích hợp.

```powershell
python -m unittest -v test_checkpoint
python collector_mvp.py --avd Pixel_6 --restaurants 1 --max-reviews 200
```

Chỉ chạy thử nếu việc thu thập được phép. HTTP Toolkit giữ nguyên 2 webhook. `--max-reviews` không nhỏ hơn MIN_REVIEWS (200). UI-only vẫn có thể chạy riêng.

Khi cần tiếp tục, sử dụng đường dẫn [RUN] đã in trong terminal:

```powershell
python collector_mvp.py --resume "data/run_YYYYMMDD_HHMMSS_xxxxxx"
```

Resume dùng lại cấu hình đã lưu, bao gồm AVD/category/giới hạn. Giữ nguyên vùng thu thập/vị trí trong app vì chương trình không quản lý GPS. Nếu cần, truyền lại `--toolkit-exe`. Chỉ tiếp tục sau khi đã kiểm tra nguyên nhân lỗi, không tiếp tục nếu bị giới hạn/chặn hoặc chưa được cấp phép. Không mở hai phiên cùng lúc.

## Dữ liệu
- `checkpoint.sqlite3`: nguồn chuẩn, transaction mỗi quán. `results` lưu COMPLETED hoặc SKIPPED; `attempts` lưu trạng thái lần chạy và quán đang xử lý nếu chưa xong.
- `attempts/0001/events/`: event đã chuẩn hóa; lần resume mới dùng thư mục tiếp theo. PARTIAL / INTERRUPTED không được đưa vào CSV chính.
- `processed/`: CSV và thống kê có thể dựng lại từ checkpoint (không cần mạng): `python checkpoint.py "data/run_..."`.
- `report.json`: báo cáo các quán đã chốt trạng thái. `attempts/.../partial.json` ghi kết quả chưa hoàn thành nếu pagination trả về stop reason; stop.json ghi loại lỗi.

COMPLETED: dừng target_reached hoặc api_has_no_more và ít nhất 200 review thực tế duy nhất. SKIPPED: below_minimum_reviews theo total của API, hoặc API hết trang liên tiếp từ 0/1 với <200 review. Các stop reason khác giữ PARTIAL và dừng để kiểm tra; không đánh dấu hoàn thành. CSV giới hạn cứng max_reviews, chọn theo thứ tự nhận response. Số review ở log tiến độ có thể cao hơn số lưu. Quán hoàn thành/skip không thu review lại khi ID trùng; có thể phải mở detail để nhận ID. Resume bắt đầu từ danh sách đầu, quán chưa hoàn thành được xử lý lại từ đầu nếu gặp lại; chưa ghép review từng phần giữa các attempt. Không tự nhập các phiên chạy cũ chưa có SQLite và không gộp giữa nhiều run độc lập. Hai CSV được thay riêng; checkpoint dùng để phục hồi nếu crash giữa lúc export. Không lưu token/profile như parser cũ; review vẫn có thể chứa dữ liệu cá nhân ngoài mẫu số điện thoại/email đã che.

Kiểm thử ngoại tuyến gồm 5 unittest (khóa, resume, export, cap, mismatch, webhook giả lập); parser cũng chạy với 2 response mẫu thực tế. Chưa kiểm thử live Android/Windows. Các module điều hướng được giữ nguyên (một vòng c.scroll có thể gồm nhiều gesture; không đổi hành vi). Không kèm dữ liệu review thật trong ZIP.
