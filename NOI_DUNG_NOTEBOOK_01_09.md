# Từ đánh giá ShopeeFood đến gợi ý quán ở Bình Thạnh

Chín notebook triển khai quy trình gợi ý quán từ nhu cầu viết bằng tiếng Việt. Hệ thống tìm quán phù hợp với món và khu vực, sau đó xếp hạng theo những khía cạnh người dùng quan tâm. Chẳng hạn, với yêu cầu “trà sữa ngon, giá vừa phải”, hệ thống tìm quán có nhắc đến trà sữa, dùng hồ sơ hương vị và giá cả để tính điểm, rồi trích review để người dùng đối chiếu.

Các số liệu bên dưới lấy từ đầu ra đã lưu của notebook và [metadata của bước lập hồ sơ](data/restaurant_profiling_output/profile_metadata.json). Trong tài liệu, **Keep** là tập review được giữ lại để phân tích. **Cặp review–khía cạnh** là một lần ghi nhận một khía cạnh trong một review. Một review nói về cả vị và giá tạo ra hai cặp, mỗi cặp có nhãn cảm xúc riêng.

## 01. Khảo sát dữ liệu ShopeeFood

[Notebook 01](notebooks/01_EDA.ipynb) đọc hai tệp trong `data/processed/`: `restaurants.csv` gồm **252 quán** và `reviews.csv` gồm **46.334 review**. Notebook kiểm tra khóa, giá trị thiếu và khả năng nối review với thông tin quán qua `restaurant_id`.

Phần khám phá mô tả phân bố quán theo danh mục và địa bàn, độ lệch của rating, số review thu thập ở từng quán và phân bố theo thời gian. Với văn bản, notebook khảo sát nội dung rỗng, trùng lặp, ký tự kéo dài và dùng từ khóa để ước lượng những khía cạnh thường được nhắc đến. Kết quả xuất hiện ngay trong notebook dưới dạng thống kê, ví dụ và biểu đồ. Bước 02 đọc lại hai tệp nguồn để thực hiện việc lọc.

## 02. Làm sạch và giới hạn phạm vi Bình Thạnh

[Notebook 02](notebooks/02_data_cleaning.ipynb) chuẩn hóa kiểu dữ liệu, kiểm tra khóa và đối chiếu tên quận với mã quận trước khi lọc. Với review, notebook kiểm tra liên kết đến quán, nội dung rỗng, danh mục, rating và thời gian đăng so với thời điểm thu thập. Mỗi dòng bị loại được ghi nhận theo lý do.

Sau khi khoanh vùng có **97 quán và 18.094 review**. Sau làm sạch còn **17.838 review**. Danh sách quán vẫn bao gồm một quán chưa có review sạch. Ba tệp kết quả trong `data/data_cleaning_output/` là `restaurants_cleaned.csv`, `reviews_cleaned.csv` và `cleaning_audit.csv`.

## 03. Chuẩn bị từ điển tiếng Việt

[Notebook 03](notebooks/03_dictionary_preparation.ipynb) kiểm tra kho từ điển trong `normalization/dictionaries/`. Kho này gồm tài nguyên tiếng Việt bên ngoài và các danh sách tùy chỉnh cho teencode, viết tắt, lỗi chính tả, từ tiếng Anh, từ mượn, tên riêng và thuật ngữ ẩm thực.

Notebook đối chiếu tài nguyên với danh mục nguồn `sources.csv`, kiểm tra nội dung ánh xạ và dùng ví dụ từ ViLexNorm để rà soát các cách viết phụ thuộc ngữ cảnh. Hàm tải tài nguyên có thể chạy thủ công khi cần bổ sung dữ liệu. Bước 04 sử dụng kho từ điển này để chuẩn hóa review.

## 04. Chuẩn hóa văn bản review

[Notebook 04](notebooks/04_text_preprocessing.ipynb) đọc `reviews_cleaned.csv`, xử lý nhiễu theo cấu hình, nhận diện từ và cụm từ trong từ điển, chuẩn hóa cách viết và xử lý ký tự lặp. Văn bản gốc được giữ cùng trường `review_text_clean` để có thể kiểm tra lại một phép thay thế hoặc trích đúng lời người đánh giá.

Trong `data/text_preprocessing_output/`, tệp `reviews_normalized.csv` cung cấp văn bản cho bước lọc. Tệp `unknown_vocabulary.csv` ghi từ chưa nhận diện cùng tần suất và ngữ cảnh thực tế để rà soát từ điển. Tệp `normalization_audit.csv` tổng hợp các chỉ số của lần chuẩn hóa.

## 05. Chọn review có thông tin để phân tích

[Notebook 05](notebooks/05_review_filtering.ipynb) kết hợp quy tắc, nhãn thủ công và bộ phân loại Logistic Regression dùng đặc trưng TF-IDF của từ và ký tự. Mô hình được đánh giá trên các tập chia theo nhóm văn bản. Ngưỡng tự động giữ review được chọn trên tập validation với mục tiêu precision từ 0,90 và ít nhất 20 mẫu được chấp nhận.

Quyết định cuối cùng có ba trạng thái: giữ, loại hoặc chờ rà soát. Nhãn thủ công đã xác nhận được ưu tiên, còn nội dung trùng trong cùng một quán được xử lý trước khi xuất. Bước này giữ **12.055 review** trong `data/review_filtering_output/reviews_filtered.csv`. Tệp `review_filtering_audit.csv` ghi quyết định và lý do cho từng review. Khi còn mẫu chờ xử lý, notebook xuất thêm `reviews_pending.csv`.

## 06. Nhận diện các khía cạnh trong mỗi review

[Notebook 06](notebooks/06_aspect_Identification.ipynb) nhận diện tám khía cạnh: **hương vị, chất lượng nguyên liệu, khẩu phần, giá cả, đóng gói, giao hàng, dịch vụ và xử lý đơn, vệ sinh**. Một review có thể nhận nhiều nhãn. Ví dụ, câu “trà ngon nhưng giao chậm” có thể đề cập đồng thời đến hương vị và giao hàng.

Notebook so sánh quy tắc từ khóa, mô hình Logistic Regression theo từng khía cạnh và phương án kết hợp bằng đánh giá chéo 5 phần theo nhóm văn bản. Khi áp dụng cho tập Keep, hệ thống lấy hợp các khía cạnh mà quy tắc hoặc mô hình nhận diện được. Với review đã gán nhãn thủ công, hệ thống dùng bộ nhãn thủ công.

Trong **12.055 review Keep**, có **11.210 review** được xác định ít nhất một khía cạnh, tạo thành **23.405 cặp**. Tệp `data/aspect_identification_output/review_aspect_pairs.csv` lưu từng cặp và phương pháp nhận diện. Tệp `sentiments_to_label.csv` trong cùng thư mục phục vụ gán nhãn cảm xúc ở bước 07.

## 07. Phân loại cảm xúc theo khía cạnh

[Notebook 07](notebooks/07_aspect_sentiment_classification.ipynb) xử lý từng cặp review–khía cạnh để phân biệt cảm xúc tích cực, trung tính và tiêu cực. Nhờ vậy, cùng một review có thể khen hương vị nhưng chê giao hàng. Notebook đối chiếu nhãn với văn bản hiện tại và dẫn chứng thủ công. Trong 809 cặp đã chú thích, **808 cặp** đủ điều kiện dùng để học.

Mô hình Logistic Regression kết hợp TF-IDF từ, ký tự và đặc trưng tương tác giữa khía cạnh với từ trong review. Đánh giá chéo 5 phần giữ văn bản trùng nhau và các khía cạnh của cùng một review trong cùng nhóm. Notebook so sánh với cách luôn chọn lớp phổ biến nhất và theo dõi macro-F1 vì lớp trung tính có ít mẫu.

Sau khi huấn luyện lại trên các nhãn đủ điều kiện, notebook xuất `data/sentiment_classification_output/sentiment_predictions.csv` cho **23.405 cặp**. Kết quả phân biệt nguồn nhãn thủ công với dự đoán của mô hình và ghi cờ cho các dự đoán có độ tin cậy thấp.

## 08. Xây dựng hồ sơ quán và tập review dẫn chứng

[Notebook 08](notebooks/08_restaurant_aspect_profiling.ipynb) nối thông tin quán với review sạch, tập Keep, các khía cạnh và nhãn cảm xúc. Với mỗi quán và từng khía cạnh, notebook đếm số review đề cập, tính tỷ lệ ba lớp cảm xúc và độ phủ trên tổng số review Keep của quán. Điểm cảm xúc được điều chỉnh về mức chung khi số đề cập ít. Notebook cũng tính lại điểm sau khi bỏ các cặp bị gắn cờ để kiểm tra độ nhạy.

Thư mục `data/restaurant_profiling_output/` chứa bốn đầu ra dùng ở bước 09:

- `restaurant_aspect_profiles.csv` có **776 dòng** tương ứng với 97 quán × 8 khía cạnh, kể cả những khía cạnh chưa có đề cập.
- `restaurant_profiles.csv` có **97 dòng**, mỗi dòng kết hợp thông tin một quán với độ phủ và điểm theo khía cạnh.
- `aspect_review_evidence.csv` có **2.865 dòng dẫn chứng**. Với mỗi quán và khía cạnh, notebook chọn tối đa ba review cho mỗi lớp cảm xúc, ưu tiên nhãn thủ công rồi đến dự đoán đủ điều kiện.
- `profile_metadata.json` lưu tham số tổng hợp, số lượng đầu vào, số dòng đầu ra và mã kiểm tra của các tệp nguồn.

## 09. Gợi ý quán theo nhu cầu và giải thích kết quả

[Notebook 09](notebooks/09_context_aware_explainable_recommendation.ipynb) kết hợp hồ sơ quán với truy vấn tiếng Việt để tạo danh sách Top-K qua ba bước.

1. **Hiểu yêu cầu.** Notebook nhận diện món, loại quán, khu vực và các khía cạnh ưu tiên. Người dùng có thể truyền trực tiếp tọa độ, bán kính, rating tối thiểu hoặc trọng số khía cạnh.
2. **Tìm quán phù hợp.** Một món được coi là khớp khi cụm từ xuất hiện trong tên quán hoặc trong ít nhất hai review Keep khác nhau. Notebook áp dụng các bộ lọc được yêu cầu và tính khoảng cách đường thẳng khi có tọa độ. Nếu thiếu thông tin cần thiết hoặc không có ứng viên, demo hiển thị trạng thái tương ứng.
3. **Xếp hạng và giải thích.** Điểm tổng kết hợp mức phù hợp theo khía cạnh, độ đầy đủ của dữ liệu theo ưu tiên, tín hiệu món, rating và khoảng cách khi có. Demo tương tác trình bày bằng văn bản gồm tên quán, địa chỉ, điểm tổng trên 10, rating nền tảng trên 5, khoảng cách nếu có, căn cứ khớp món, điểm khía cạnh và review nổi bật. Tùy chọn LLM cục bộ mặc định tắt. Khi bật, mô hình chọn thứ tự ưu tiên từ các dữ kiện và review có sẵn.

Notebook kiểm tra các kịch bản truy vấn và so sánh Top-K với hai cách xếp hạng tham chiếu: chỉ dùng rating và dùng hồ sơ đã loại cặp bị gắn cờ. Khi chạy ô xuất kết quả, `data/recommendation_output/` nhận `top_k_recommendations.csv`, `scenario_evaluation.csv`, `scenario_top_k.csv` và `recommendation_explanations.json`. Tệp JSON giữ ngữ cảnh, điểm, mã review, dẫn chứng và cảnh báo để truy lại cơ sở của từng gợi ý.

### Phạm vi diễn giải

Kết quả phản ánh các quán và review ShopeeFood đã thu thập trong phạm vi Bình Thạnh. Điểm hương vị và giá cả mô tả cảm nhận ở cấp quán. Việc khớp tên món trong review chỉ cho biết món từng được nhắc đến. Các kịch bản ở bước 09 kiểm tra bộ lọc và mức thay đổi thứ hạng giữa các cách tính điểm. Để đánh giá mức phù hợp với người dùng thực tế, cần thêm phản hồi của người dùng hoặc nhãn đánh giá độ liên quan.
