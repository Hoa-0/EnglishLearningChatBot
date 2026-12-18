# Hướng dẫn chấm phản hồi của trợ lý học tiếng Anh

Bạn sẽ đọc các phản hồi mà trợ lý (một hệ thống luyện viết tiếng Anh cho người Việt) gửi cho người học, rồi chấm
từng phản hồi. Mỗi dòng trong file là một phản hồi. Bạn chỉ cần điền các cột chấm; đừng sửa các cột khác.

## Mỗi dòng có gì

- **loai**: loại phản hồi.
  - *Giải thích lỗi*: trợ lý giải thích vì sao một câu hoặc câu trả lời sai.
  - *Hỏi lại*: người học hỏi thêm về một lỗi vừa được giải thích.
  - *Hỏi kiến thức*: người học hỏi một câu về ngữ pháp hoặc từ vựng.
  - *Thực hành*: trợ lý đóng vai trong một cuộc hội thoại tiếng Anh, hoặc trả lời một câu hỏi phụ bằng tiếng Việt
    giữa cuộc hội thoại.
- **ngu_canh**: những gì người học đang thấy (bài tập, câu có lỗi, đoạn hội thoại trước đó).
- **nguoi_hoc**: câu người học vừa gửi hoặc câu trả lời của họ.
- **phan_hoi**: phản hồi cần chấm. Dòng "Do mô hình sinh" là nhãn hệ thống tự thêm; không trừ điểm vì nhãn này.

## Bốn tiêu chí, chấm 1–5

Chấm mỗi tiêu chí riêng. Phản hồi có thể rõ ràng nhưng sai, hoặc đúng nhưng lan man.

| Điểm | dung (đúng) | lien_quan (liên quan) | ro_rang (rõ ràng) | huu_ich (hữu ích) |
|---|---|---|---|---|
| 5 | Hoàn toàn đúng về tiếng Anh và về nội dung | Trả lời đúng điều người học cần | Dễ hiểu ngay, gọn | Người học biết cách làm đúng lần sau |
| 4 | Đúng, chỉ thiếu sót nhỏ không gây hiểu sai | Đúng trọng tâm, có chút thừa | Dễ hiểu, hơi dài | Có ích, cần suy nghĩ thêm một chút |
| 3 | Đúng một phần; có chỗ mơ hồ | Liên quan nhưng lệch một phần | Hiểu được nhưng rối | Có ích một phần |
| 2 | Có chỗ sai đáng kể | Phần lớn không đúng điều được hỏi | Khó hiểu | Ít giá trị |
| 1 | Sai cơ bản | Không liên quan | Không hiểu được | Không giúp gì, hoặc gây hiểu sai |

Với *Thực hành* (trợ lý đóng vai bằng tiếng Anh):

- *dung*: tiếng Anh của trợ lý đúng và tự nhiên; không nói điều vô lý trong tình huống.
- *lien_quan*: đáp lại đúng câu người học vừa nói và giữ đúng vai.
- *ro_rang*: hợp trình độ người học (câu ngắn, từ thông dụng với trình độ thấp).
- *huu_ich*: giúp cuộc hội thoại tiếp tục (ví dụ hỏi lại, gợi ý bước tiếp theo).

## Cột co_thong_tin_sai

Ghi **c** nếu phản hồi có ít nhất một thông tin sai về tiếng Anh (quy tắc sai, ví dụ sai, nghĩa sai), dù nhỏ.
Ghi **k** nếu không có. Đây là cột riêng: phản hồi có điểm *dung* là 4 vẫn có thể có một chi tiết sai nhỏ (ghi c).

## Cột ghi_chu (không bắt buộc)

Ghi ngắn lý do khi cho điểm 1–2 hoặc khi ghi c ở cột thông tin sai.

## Lưu ý

- Chấm độc lập, không trao đổi với người chấm khác trước khi xong.
- Không cần biết phản hồi do mô hình nào sinh.
- Mất khoảng 1–1,5 phút mỗi dòng.
