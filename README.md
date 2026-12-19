# Vietnam food recommendation system

## Pipeline tiền xử lý ShopeeFood

Dùng môi trường Python của dự án và cài các gói trong `notebooks/requirements.txt`. Chọn kernel của môi trường đó và chạy toàn bộ cell theo thứ tự dưới đây. Các notebook nhận diện gốc dự án từ thư mục gốc hoặc `notebooks/`.

Các hàm xử lý nằm trực tiếp trong notebook 03, 04 và 05. Thư mục `normalization/` chứa từ điển và cấu hình quy tắc spam. Khi thiếu tài nguyên từ điển bên ngoài, notebook 03 thông báo để người dùng chủ động gọi hàm `download_resources()`.

| Bước | Notebook | Dữ liệu vào và kết quả |
| --- | --- | --- |
| 1 | [EDA](notebooks/01_EDA.ipynb) | Khảo sát `data/processed/restaurants.csv` và `reviews.csv`. |
| 2 | [Data cleaning](notebooks/02_data_cleaning.ipynb) | Lọc Bình Thạnh, kiểm tra khóa và thời gian. Hai bảng sạch và thống kê loại dòng nằm trong `data/data_cleaning_output/`. |
| 3 | [Dictionary preparation](notebooks/03_dictionary_preparation.ipynb) | Kiểm tra từ điển, nguồn, giấy phép, SHA-256 và số mục khả dụng. |
| 4 | [Text preprocessing](notebooks/04_text_preprocessing.ipynb) | Tạo `reviews_normalized.csv`, `unknown_vocabulary.csv` và `normalization_audit.csv` trong `data/text_preprocessing_output/`. |
| 5 | [Review filtering](notebooks/05_review_filtering.ipynb) | Đọc `reviews_labeled.csv` từ `data/review_filtering_output/` hoặc `data/`. Xuất review giữ lại, review chờ rà soát nếu có và bảng kiểm kê theo ID trong `data/review_filtering_output/`. |

**Cập nhật từ điển.** Tra các mục trong `unknown_vocabulary.csv` theo tần suất và đối chiếu ngữ cảnh. Thêm ánh xạ vào CSV phù hợp trong `normalization/dictionaries/custom/` với các cột `token,normalized,source,status`. Dùng `review` cho ứng viên và `confirmed` sau khi xác minh. Chạy lại từ bước 3 bằng kernel mới để nạp phiên bản đã cập nhật.

**Đồng bộ nhãn.** Nhãn 1 cần ít nhất một nhận xét về khía cạnh phù hợp. Nhãn 0 dành cho review không liên quan hoặc thiếu thông tin khía cạnh cụ thể. Khi văn bản thay đổi ngoài hoa/thường và khoảng trắng, người rà soát có thể đối chiếu `previous_text`, `review_text_clean` và `label_manual` trong `reviews_pending.csv`. Các mẫu này nằm ngoài tập huấn luyện. Khi chưa có tệp nhãn, bước 5 dùng quy tắc.

**Phạm vi.** Pipeline giữ lại từ ngoài từ điển để kiểm tra. Khả năng xử lý từ đa nghĩa phụ thuộc vào ngữ cảnh và độ phủ từ điển. Phát hiện lỗi dùng nhầm từ có thật và sửa chính tả theo ngữ cảnh là hướng phát triển tiếp theo. Ở giai đoạn sau, [Aspect Identification](notebooks/06_aspect_Identification.ipynb) dùng nhãn từ `data/aspect_identification_output/aspects_to_label.csv` để huấn luyện và đánh giá, dự đoán trên tập Keep trong `data/review_filtering_output/reviews_filtered.csv`, và chuẩn bị `sentiments_to_label.csv` từ các khía cạnh đã gán nhãn thủ công.

Chạy kiểm thử từ gốc dự án bằng `python -m unittest discover -s tests -v`.
