# Thu thập dữ liệu ShopeeFood

Collector mở danh mục và trang nhà hàng trên Android, nhận sự kiện từ HTTP Toolkit, rồi lưu thông tin nhà hàng và đánh giá vào SQLite và CSV. Mỗi batch dùng địa chỉ giao hàng đang chọn trong ShopeeFood và chạy tuần tự qua các danh mục.

## Cài đặt

Chuẩn bị Python 3.10 trở lên, Android SDK với `adb` và `emulator` trong PATH, một AVD đã cài ShopeeFood và HTTP Toolkit đã kết nối với emulator. Collector dùng hai webhook hiện có tại `http://127.0.0.1:8765/capture/detail` và `http://127.0.0.1:8765/capture/reviews`. Chạy một collector trên mỗi cặp emulator và cổng nhận sự kiện.

Từ thư mục gốc của repo, chạy các lệnh PowerShell sau.

```powershell
cd shopeefood-collector
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"
python -X utf8 -m unittest discover -s tests -v
```

Các lệnh bên dưới giả định đang ở thư mục `shopeefood-collector/` và đã kích hoạt môi trường ảo. Có thể dùng trực tiếp `.\.venv\Scripts\python.exe` nếu PowerShell chặn script kích hoạt.

## Cấu hình và chạy batch

Trước khi thu thập, mở ShopeeFood trên emulator và vào trang chủ. Collector dùng phiên ShopeeFood đang mở.
Sau khi vào mỗi danh mục, collector chọn tab **Bán chạy** để duyệt danh sách quán.

| Mục trong `config.yaml` | Nội dung |
| --- | --- |
| `project` | Thư mục lưu kết quả và batch |
| `emulator` | Tên AVD, serial của thiết bị và đường dẫn HTTP Toolkit tùy chọn |
| `collection` | Nhãn danh mục đúng theo giao diện, số quán cần hoàn thành mỗi danh mục và giới hạn đánh giá mỗi quán |
| `pagination` | Giới hạn cuộn và số vòng chờ khi danh sách đứng yên |
| `storage` | Đường dẫn cơ sở dữ liệu chung và thư mục CSV tổng hợp |

Các đường dẫn trong YAML được tính từ thư mục chứa file YAML. Dùng một trong hai khóa `collection.category` hoặc `collection.categories`. Mẫu đi kèm chạy ba nhãn `Trà Sữa`, `Bún, Mì, Phở` và `Cơm`, với mục tiêu 50 quán mỗi danh mục và tối đa 300 đánh giá mỗi quán. Mỗi quán cần ít nhất 200 đánh giá duy nhất để được tính là hoàn thành. Quán đã đủ dữ liệu trong kho chung được bỏ qua và không tính vào mục tiêu quán mới.

```powershell
# Kiểm tra kế hoạch trước khi mở emulator
python collect_current_location.py --dry-run --restaurants 1 --max-reviews 200

# Chạy tất cả danh mục theo kế hoạch, có tự phục hồi lỗi tạm thời
python collect_current_location.py --restaurants 1 --max-reviews 200

# Chọn một hoặc nhiều danh mục theo đúng thứ tự muốn chạy
python -X utf8 -m shopeefood.batch --config config.yaml --category "Cơm" --restaurants 1 --max-reviews 200
```

`collect_current_location.py` mặc định đọc `config.yaml` cùng thư mục và bật `--auto-recover`. Khi chạy trực tiếp `python -m shopeefood.batch`, có thể bật tùy chọn này để chạy lại tiến trình collector từ checkpoint tối đa ba lần mỗi task với lỗi tạm thời được nhận diện. Nếu ShopeeFood vẫn ở tiền cảnh nhưng bị đơ sau khi bấm mở một quán, collector đóng và mở lại app trước khi batch thử tiếp tục. Batch dừng khi task không đạt mục tiêu hoặc collector trả mã lỗi sau khi áp dụng chính sách phục hồi. Lỗi xác thực, từ chối truy cập và giới hạn tần suất vẫn dừng để kiểm tra thủ công.

Để chạy độc lập một danh mục, dùng `python -m shopeefood.collection` với các tham số CLI hoặc YAML chỉ có một danh mục.

```powershell
python -X utf8 -m shopeefood.collection --avd Pixel_6 --category "Cơm" --restaurants 1 --max-reviews 200
```

## Xem trạng thái và tiếp tục

Thay các đường dẫn mẫu bằng đường dẫn thực tế trong log `[BATCH]` hoặc `[RUN]`.

```powershell
python -X utf8 -m shopeefood.batch --status "data/batches/batch_..."
python collect_current_location.py --resume "data/batches/batch_..."
python -X utf8 -m shopeefood.collection --resume "data/run_..."
```

Resume dùng cấu hình đã lưu trong manifest hoặc checkpoint. Batch bỏ qua task đã hoàn thành và đồng bộ. Task đã đủ quán nhưng còn thiếu bước đồng bộ có thể xuất dữ liệu mà không cần mở app. Quán đang thu thập dở được xử lý lại khi gặp lại. Batch cũ có cấu hình tự đổi vị trí cần bắt đầu batch mới nếu còn task chưa đạt mục tiêu. Dữ liệu đã ghi trong checkpoint cũ vẫn có thể đồng bộ.

## Dữ liệu và lệnh bảo trì

- `data/batches/batch_.../` chứa `manifest.json`, `status.json` và các task dưới `tasks/`. Khi bật tự phục hồi, lịch sử được ghi vào `recovery.jsonl` nếu có sự kiện phục hồi.
- Mỗi task hoặc run có `checkpoint.sqlite3`, dữ liệu xuất trong `processed/` và các lần thử trong `attempts/`. Xem `stop.json` hoặc `partial.json` trong thư mục lần thử khi cần xác định lý do dừng.
- `data/dataset.sqlite3` hợp nhất nhà hàng theo ID và đánh giá theo cặp ID nhà hàng, ID đánh giá. `data/global_processed/` chứa CSV nhà hàng, đánh giá, đánh giá chưa có thông tin nhà hàng và thống kê.
- Cột `category` trong cả CSV nhà hàng và CSV đánh giá lấy nhãn danh mục của task, ví dụ `Cơm` hoặc `Bún, Mì, Phở`. Khi xuất hoặc đồng bộ checkpoint cũ, collector dùng danh mục đã lưu trong cấu hình của checkpoint.

```powershell
# Dựng lại CSV của một run từ checkpoint
python -X utf8 -m shopeefood.checkpoint "data/run_..."

# Đồng bộ một run hoặc toàn bộ checkpoint bên dưới data
python -X utf8 -m shopeefood.dataset sync-run "data/run_..."
python -X utf8 -m shopeefood.dataset sync-all data

# Nhập CSV cũ hoặc xuất lại kho chung
python -X utf8 -m shopeefood.dataset import-csv --restaurants "data/run_.../processed/restaurants.csv" --reviews "data/run_.../processed/reviews.csv"
python -X utf8 -m shopeefood.dataset export
```

Với đường dẫn lưu trữ tùy chỉnh, đặt `--db` và `--out` trước lệnh con của `python -m shopeefood.dataset`. Có thể chạy lại đồng bộ mà không sinh bản ghi trùng.

## Cấu trúc mã

| File hoặc thư mục | Trách nhiệm |
| --- | --- |
| Các script ở thư mục gốc collector | Lệnh chạy batch, chạy đơn, đồng bộ, xuất lại dữ liệu và chụp XML giao diện |
| `shopeefood/batch.py`, `collection.py`, `config.py` | Lập lịch danh mục, luồng thu thập của một task và kiểm tra YAML |
| `shopeefood/android.py`, `restaurant_pagination.py`, `review_pagination.py`, `tab_detector.py` | Nhận diện màn hình, điều hướng và phân trang |
| `shopeefood/capture.py`, `parser.py` | Nhận và ghép sự kiện, chuẩn hóa dữ liệu và định dạng CSV |
| `shopeefood/checkpoint.py`, `dataset.py` | Tiến độ theo run, đồng bộ kho chung và xuất dữ liệu |
| `tests/` | Kiểm thử ngoại tuyến cho capture, checkpoint, dataset và batch |

Khi giao diện app đổi, kiểm tra các selector trong `android.py`, `restaurant_pagination.py` và `tab_detector.py`. Có thể dùng `python android_xml.py` để lưu XML màn hình vào `screens/`. Khi cập nhật thư viện, sửa phiên bản trong `requirements.txt`, cài lại trong môi trường ảo rồi chạy bộ test và dry-run ở trên.
