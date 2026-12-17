# Vai trò

Bạn là một Senior Data Engineer và NLP Engineer, có kinh nghiệm xử lý dữ liệu văn bản tiếng Việt trên mạng xã hội và các nền tảng thương mại điện tử.

Hãy phân tích project hiện tại và tái cấu trúc toàn bộ quy trình Data Preprocessing cho hệ khuyến nghị ẩm thực dựa trên dữ liệu đánh giá ShopeeFood.

# 1. Bối cảnh dự án

Tên đề tài: Context-Aware & Aspect-Based Explainable Food Recommender System.

Dữ liệu được thu thập từ ShopeeFood, bao gồm thông tin quán và đánh giá của người dùng thuộc hai danh mục đồ ăn và đồ uống.

Phạm vi nghiên cứu được giới hạn tại khu vực quận Bình Thạnh, TP.HCM theo thông tin quận trong dữ liệu nguồn.

Mục tiêu của quá trình tiền xử lý là tạo ra bộ dữ liệu văn bản tiếng Việt có chất lượng tốt, giảm nhiễu, bảo toàn thông tin ngữ nghĩa và phục vụ Aspect-Based Sentiment Analysis (ABSA).

Ưu tiên các phương pháp đơn giản, dễ giải thích, có khả năng tái lập và phù hợp với phạm vi đồ án sinh viên.

# 2. Yêu cầu chung

- Đọc và phân tích toàn bộ notebook, source code, cấu trúc thư mục và các file dữ liệu hiện tại trước khi sửa đổi.
- Tận dụng các hàm và từ điển đã xây dựng nếu chúng phù hợp với yêu cầu mới.
- Không tự ý thay đổi định nghĩa nhãn thủ công.
- Không ghi đè dữ liệu gốc.
- Không loại bỏ review chỉ vì có nội dung giống nhau.
- Không tự ý thay thế từ khi chưa xác định được cách chuẩn hóa phù hợp.
- Tách riêng dữ liệu từ điển khỏi source code Python.
- Sử dụng đường dẫn tương đối, phù hợp với cấu trúc project.
- Đảm bảo các notebook có thể chạy tuần tự và tái lập kết quả.
- Không tạo các file trung gian không cần thiết.
- Các kết quả thống kê phải được tính từ dữ liệu thực tế, không sử dụng số liệu giả định.

# 3. Quy trình xử lý dữ liệu

## Giai đoạn 1 — Geographical Filtering và Data Cleaning

Sử dụng hai file dữ liệu gốc restaurants.csv và reviews.csv.

Thực hiện:

- Chỉ giữ các quán thuộc khu vực Bình Thạnh.
- Lọc các review tương ứng bằng restaurant_id.
- Kiểm tra tính nhất quán giữa district và district_id.
- Kiểm tra và xử lý Missing Values.
- Loại bỏ các thuộc tính không cần thiết.
- Chuẩn hóa kiểu dữ liệu.
- Kiểm tra khóa chính và khóa ngoại.
- Loại các dòng trùng khóa chính không hợp lệ.
- Kiểm tra rating, tọa độ và thời gian.
- Loại review rỗng hoặc không hợp lệ về cấu trúc.

Không xóa review trùng nội dung nếu chúng có review_id khác nhau.

Xuất:

- restaurants_cleaned.csv
- reviews_cleaned.csv
- cleaning_audit.csv

## Giai đoạn 2 — Basic Text Normalization

Thực hiện:

- Chuẩn hóa Unicode NFC.
- Giải mã HTML Entity.
- Loại bỏ các ký tự điều khiển không cần thiết.
- Loại bỏ ký tự ẩn không cần thiết.
- Chuẩn hóa khoảng trắng.
- Loại bỏ khoảng trắng đầu và cuối văn bản.
- Chuẩn hóa xuống dòng và dấu câu.
- Bảo toàn dấu tiếng Việt.
- Bảo toàn số liệu có ý nghĩa như giá tiền, phần trăm đường, dung tích, khẩu phần và thời gian.

Không thực hiện Stopword Removal, Stemming, Lemmatization hoặc xóa toàn bộ dấu câu.

## Giai đoạn 3 — Noise Processing

Thực hiện:

- Loại bỏ hoàn toàn emoji.
- Loại bỏ hoàn toàn emoticon.
- Xử lý các dạng biểu cảm như :))), :(((, =))), =(((, :v, :D, :P, ^^ và những biến thể tương tự.
- Loại bỏ các đoạn nội dung Gboard đã xác định.
- Loại bỏ các đoạn spam mẫu không chứa thông tin hữu ích.
- Xử lý các đoạn nội dung nhận xu mang tính chất mẫu.
- Xử lý URL và thông tin cá nhân không cần thiết.
- Phát hiện các nội dung quảng cáo hoặc spam chưa thể xác định chắc chắn.

Không cần lưu emoji hoặc emoticon vào thuộc tính riêng.

Chỉ loại bỏ đoạn nhiễu khi xác định được phạm vi của đoạn văn. Nếu review chứa cả nội dung nhiễu và thông tin đánh giá hữu ích thì phải bảo toàn phần đánh giá hữu ích.

Nếu chưa chắc chắn một review có phải spam hay không, hãy gắn cờ để xử lý tại giai đoạn Review Filtering.

## Giai đoạn 4 — Structural Text Normalization

Thực hiện:

- Chuẩn hóa ký tự kéo dài.
- Chuẩn hóa dấu câu lặp liên tiếp.
- Thu gọn các từ lặp bất thường.
- Xử lý các trường hợp cấu trúc từ bất thường đã biết.

Ví dụ:

- ngonnnnn → ngon
- quáaaaaa → quá
- ngon ngon ngon ngon → ngon ngon

Không áp dụng quy tắc thu gọn một cách máy móc đối với chữ số, tên riêng, thuật ngữ tiếng Anh hoặc các từ có ký tự lặp hợp lệ.

Các trường hợp dính từ hoặc tách từ sai chỉ được sửa nếu có ánh xạ đã xác nhận trong kho từ điển.

## Giai đoạn 5 — Dictionary Preparation

Xây dựng kho từ điển chuẩn hóa gồm hai nhóm.

External Dictionaries:

- vietnamese_words.txt
- vietnamese_syllables.txt
- english_words.txt
- english_vietnamese.db (tùy chọn)

Custom Dictionaries:

- teencode.csv
- abbreviations.csv
- spelling_errors.csv
- english_translation.csv
- domain_terms.txt
- proper_nouns.txt
- loanwords.txt

Sử dụng spam_patterns.json để quản lý các quy tắc nhận diện nội dung nhiễu.

Ưu tiên sử dụng:

- Viet74K hoặc Underthesea Dictionary cho tiếng Việt.
- SCOWL/ESDB cho tiếng Anh.
- ViLexNorm để tham khảo và xây dựng ánh xạ chuẩn hóa.
- Từ điển Anh–Việt để tra cứu nghĩa ứng viên.

Chỉ sử dụng các tài nguyên bên ngoài thực sự tồn tại và ghi nhận nguồn, phiên bản, giấy phép.

Nếu chưa tải được tài nguyên, hãy tạo hướng dẫn tải và thông báo rõ tài nguyên còn thiếu. Không tự tạo danh sách giả để thay thế.

Chuẩn hóa các từ điển về UTF-8 và Unicode NFC.

Các file TXT dùng cho danh sách từ.

Các file CSV dùng cho ánh xạ từ, nguồn gốc và trạng thái xác nhận.

Các file JSON dùng cho cấu hình và quy tắc xử lý.

Không lưu kho từ điển dưới dạng Python source code.

## Giai đoạn 6 — Lexical Identification

Phân tích token và cụm từ trong review.

Sử dụng các nhóm nhận diện sau:

- VI_VALID
- EN_VALID
- TEENCODE
- ABBREVIATION
- DOMAIN_TERM
- PROPER_NOUN
- LOANWORD
- NUMERIC
- SUSPECTED_NON_WORD_ERROR
- UNKNOWN

Ưu tiên nhận diện các cụm từ nhiều âm tiết và thuật ngữ được bảo vệ trước khi phân tích từng token.

Lưu ý rằng khoảng trắng trong tiếng Việt không nhất thiết là ranh giới của từ hoàn chỉnh.

Không mặc định tất cả token không xuất hiện trong từ điển tiếng Việt là từ sai chính tả.

Các trường hợp một token có thể thuộc nhiều nhóm cần được xử lý bảo thủ hoặc gắn cờ để đánh giá.

## Giai đoạn 7 — Teencode và Abbreviation Normalization

Sử dụng teencode.csv và abbreviations.csv để chuẩn hóa các ánh xạ đã được xác nhận.

Ví dụ:

- khum → không
- hok → không
- đc → được
- cx → cũng

Chỉ áp dụng ánh xạ khi khớp ranh giới token hoặc cụm từ.

Không thay thế tự động các từ viết tắt đa nghĩa chưa được xác nhận.

## Giai đoạn 8 — Non-word Spelling Error Detection

Chỉ triển khai phát hiện Non-word Error bằng Dictionary Lookup.

Một token được xem là nghi vấn Non-word Error khi không tìm thấy trong các từ điển phù hợp và không thuộc nhóm từ được bảo vệ.

Kiểm tra lần lượt:

1. Thuật ngữ chuyên ngành.
2. Tên riêng.
3. Từ vay mượn.
4. Từ điển tiếng Việt và danh sách âm tiết tiếng Việt.
5. Từ điển tiếng Anh.
6. Từ điển teencode.
7. Từ điển viết tắt.
8. Từ điển lỗi chính tả đã biết.

Nếu token tồn tại trong spelling_errors.csv và ánh xạ đã được xác nhận thì thực hiện chuẩn hóa.

Nếu token không tồn tại trong các từ điển phù hợp, giữ nguyên văn bản và gắn tag SUSPECTED_NON_WORD_ERROR hoặc UNKNOWN.

Không tự động suy đoán từ đúng.

Không triển khai:

- Real-word Error Detection.
- Levenshtein Distance.
- Weighted Edit Distance.
- Phonetic Similarity.
- Keyboard Error Modeling.
- Vietnamese Syllable Validation bằng tập luật ngữ âm.
- N-gram Language Model để sửa chính tả.
- Contextual Spelling Correction.
- PhoBERT hoặc BARTpho để sửa lỗi chính tả.
- LLM-based Spelling Correction.

Những vấn đề này được ghi nhận là hạn chế và hướng phát triển tương lai của nghiên cứu.

## Giai đoạn 9 — English Language Normalization

Nhận diện các từ và cụm từ tiếng Anh bằng English Dictionary và các từ điển bổ trợ.

Sử dụng english_translation.csv để dịch những từ đã có bản dịch được xác nhận trong ngữ cảnh ẩm thực.

Ví dụ:

- delicious → ngon
- deal → ưu đãi

Đối với các từ đa nghĩa như order hoặc ship, chỉ dịch theo ánh xạ đã được xác nhận phù hợp.

Bảo toàn tên riêng, thương hiệu, thuật ngữ ẩm thực và các từ vay mượn cần thiết như latte, matcha, cappuccino, topping.

Đối với từ tiếng Anh chưa có bản dịch được xác nhận, giữ nguyên và gắn tag EN_UNTRANSLATED.

Không chèn các tag trực tiếp vào review_text_clean. Lưu thông tin nhận diện trong thuộc tính hoặc file kiểm tra riêng.

Sau khi dịch, kiểm tra lại từ vựng để phát hiện các từ chưa được xác định.

## Giai đoạn 10 — Normalization Quality Control

Thống kê:

- Tổng số review.
- Số review thay đổi nội dung.
- Số emoji và emoticon được loại bỏ.
- Số đoạn nhiễu được xử lý.
- Số từ viết tắt được chuẩn hóa.
- Số teencode được chuẩn hóa.
- Số lỗi chính tả đã biết được sửa.
- Số từ tiếng Anh được dịch.
- Số từ tiếng Anh chưa được dịch.
- Số token ngoài từ điển.
- Số review chứa token chưa xác định.

Xuất unknown_vocabulary.csv với các thuộc tính:

- token
- frequency
- review_count
- detected_tag
- example_context
- suggested_normalization
- verified

Sắp xếp theo tần suất giảm dần để hỗ trợ kiểm tra thủ công và cập nhật kho từ điển.

Không tự động điền suggested_normalization nếu chưa có nguồn ánh xạ đáng tin cậy.

Hỗ trợ cơ chế cập nhật từ điển và chạy lại pipeline.

Lấy mẫu review trước và sau chuẩn hóa để kiểm tra chất lượng, đặc biệt là khả năng bảo toàn phủ định, cảm xúc, giá cả, khẩu phần và các đối tượng được đánh giá.

## Giai đoạn 11 — Review Filtering

Thực hiện sau khi hoàn thành Text Preprocessing.

Loại bỏ:

- Review rỗng.
- Review chỉ chứa ký tự không có ý nghĩa.
- Review rác.
- Review spam.
- Review quảng cáo không liên quan.
- Review không chứa thông tin đánh giá có giá trị cho bài toán.

Sử dụng phương pháp kết hợp Rule-based Filtering và Machine Learning.

Giữ nguyên định nghĩa nhãn hiện tại:

- Label 0: Review không chứa thông tin đánh giá cụ thể về khía cạnh hoặc không liên quan.
- Label 1: Review chứa ít nhất một thông tin đánh giá cụ thể về khía cạnh phù hợp với bài toán.

Không sử dụng rating hoặc độ dài văn bản làm tiêu chí duy nhất để quyết định nhãn.

Không sử dụng việc trùng nội dung làm căn cứ duy nhất để loại review.

Tận dụng tập 1.000 review đã gán nhãn trước đó. Đồng bộ lại văn bản chuẩn hóa bằng review_id, bảo toàn nhãn gốc và đánh dấu những mẫu có thay đổi ngữ nghĩa cần rà soát.

Chỉ huấn luyện Machine Learning khi dữ liệu gán nhãn hợp lệ và đã được đồng bộ với pipeline mới.

Khi chia tập huấn luyện, validation và test, cần gom nhóm các review giống nhau về nội dung để hạn chế Data Leakage.

# 4. Cấu trúc Notebook

Tái cấu trúc thành các notebook sau:

- EDA.ipynb
- data_cleaning.ipynb
- dictionary_preparation.ipynb
- text_preprocessing.ipynb
- review_filtering.ipynb

Các hàm xử lý có thể tái sử dụng cần được đưa vào module Python riêng.

Không chia thành quá nhiều notebook nếu không cần thiết.

Mỗi notebook cần có Markdown Cell giải thích mục đích, phương pháp, dữ liệu đầu vào, kết quả và hạn chế.

# 5. Dữ liệu đầu ra

Chỉ xuất các file cần thiết cho giai đoạn tiếp theo:

- restaurants_cleaned.csv
- reviews_cleaned.csv
- reviews_normalized.csv
- unknown_vocabulary.csv
- normalization_audit.csv
- reviews_filtered.csv
- reviews_pending.csv (nếu có)
- review_filtering_audit.csv

Bảo toàn review_id, restaurant_id và các metadata cần thiết.

Giữ review_text gốc và review_text_clean sau chuẩn hóa.

Không ghi đè các tập dữ liệu đã gán nhãn trước đó.

# 6. Kiểm thử

Xây dựng các test case để kiểm tra:

- Unicode tiếng Việt.
- Khoảng trắng và xuống dòng.
- Emoji và emoticon.
- Ký tự kéo dài.
- Từ lặp.
- Teencode.
- Từ viết tắt.
- Non-word Error đã biết.
- Token ngoài từ điển.
- Từ tiếng Anh.
- Tên riêng.
- Thuật ngữ ẩm thực.
- Giá tiền và phần trăm.
- Câu phủ định.
- Review vừa chứa spam vừa chứa nội dung hữu ích.
- Các review khác ID nhưng giống nội dung.

Kiểm tra tính ổn định khi chạy lại pipeline trên cùng dữ liệu và cùng phiên bản từ điển.

# 7. Phạm vi nghiên cứu

Mục tiêu là xây dựng một pipeline tiền xử lý dựa trên Dictionary Lookup và Rule-based Normalization, không phải một hệ thống sửa lỗi chính tả tiếng Việt toàn diện.

Các hạn chế được chấp nhận:

- Không phát hiện Real-word Error.
- Không sửa lỗi chính tả theo ngữ cảnh.
- Không tự động suy đoán từ đúng khi gặp từ ngoài từ điển.
- Không giải quyết hoàn toàn từ đa nghĩa.
- Không bảo toàn thông tin cảm xúc từ emoji và emoticon.
- Chất lượng chuẩn hóa phụ thuộc vào độ phủ của kho từ điển.

# 8. Yêu cầu triển khai

Trước tiên, hãy phân tích project hiện tại và lập kế hoạch tái cấu trúc.

Sau đó, trực tiếp chỉnh sửa và triển khai code theo từng giai đoạn.

Ưu tiên tính đơn giản, dễ bảo trì, tính nhất quán và khả năng tái lập.

Chạy kiểm thử và thống kê kết quả thực tế ở mỗi giai đoạn.

Nếu gặp tài nguyên còn thiếu hoặc vấn đề không thể giải quyết, thông báo rõ ràng thay vì giả định hoặc tự tạo dữ liệu thay thế.

Chưa triển khai lại Aspect Identification, Aspect Sentiment Classification hoặc Recommendation System cho đến khi hoàn thành và kiểm chứng Data Preprocessing Pipeline mới.