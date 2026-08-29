# Reflection Questions

## Câu 1 — `interrupt_before` hay `interrupt_after`?

Tình huống: muốn con người rewrite một retention email vừa được generate, **trước khi** nó
di chuyển tới một routing node.

**Trả lời: dùng `interrupt_after` trên node generate email** (không phải `interrupt_before`
trên node routing), vì hai lý do:

- `interrupt_before=["routing_node"]` chỉ đảm bảo graph dừng trước khi `routing_node` chạy —
  về mặt cơ học nó dừng ở đúng "khe" mong muốn (sau generate, trước routing), nhưng nó gắn
  chặt logic interrupt vào một node *tiêu thụ* email mà bản thân không phải là thứ ta muốn
  kiểm soát. Nếu sau này graph thay đổi (thêm một node validate giữa generate và routing),
  interrupt sẽ "trôi" theo topology mới một cách không tường minh.
- `interrupt_after=["generate_email"]` gắn interrupt trực tiếp vào node tạo ra artifact cần
  review — đúng bản chất: ta muốn dừng lại **ngay sau khi có output cần sửa**, bất kể sau đó
  graph định route nó đi đâu. Đây là cách diễn đạt rõ ràng và bền vững hơn về mặt thiết kế.

Quy tắc chung: nếu mục tiêu là "cho người sửa OUTPUT của node X" → `interrupt_after=[X]`.
Nếu mục tiêu là "chặn INPUT trước khi một hành động rủi ro chạy" (như
`execute_high_risk_action` trong lab này) → `interrupt_before=[node đó]`.

## Câu 2 — Alert Fatigue khi 500 `send_email`/ngày kẹt ở confidence 0.82

Việc 500 action dồn ngay dưới ngưỡng 0.85 là dấu hiệu **model bị miscalibrated** ở vùng biên,
không chỉ là vấn đề ngưỡng. Các thay đổi cụ thể:

1. **Ngưỡng theo loại action (risk-weighted threshold), không dùng một ngưỡng chung.**
   `send_email` có blast-radius thấp và có thể đảo ngược — hạ ngưỡng auto-execute riêng cho
   action này (vd 0.75) trong khi giữ nguyên 0.85+ cho các action tài chính. Hard rule
   (Policy Override) vẫn giữ nguyên cho `increase_credit_limit`.
2. **Batch review + sampling audit thay vì review từng cái một.** Gom các `send_email` có
   confidence trong khoảng biên (0.75–0.85) thành một "digest" hằng ngày, cho phép
   "Approve all" một lượt, đồng thời audit ngẫu nhiên (vd 10%) để phát hiện sai sót thay vì
   bắt người review đọc từng email.
3. **Auto-expire an toàn:** nếu sau N giờ không ai reject, tự động approve các action low-risk
   đang chờ (khác với `increase_credit_limit`, vốn luôn cần người quyết).
4. **Fix gốc rễ — recalibrate confidence:** dùng lịch sử approve/reject thực tế để hiệu chỉnh
   lại confidence (Platt scaling/isotonic regression) và bổ sung tín hiệu ngoài confidence
   (giá trị khách hàng, mức độ reversible của action) để tính risk score tổng hợp, giảm số
   lượng thực sự cần rơi vào hàng chờ.

## Câu 3 — Vì sao chỉ dựa vào self-reported confidence của LLM là nguy hiểm?

Confidence do LLM tự báo **không phải xác suất đã được hiệu chỉnh (calibrated)** — nó là mức
độ "tự tin" được model diễn đạt bằng ngôn ngữ, thường không tương quan chặt với độ chính xác
thật. Với các fact không thể tự kiểm chứng (như thu nhập thực tế của khách hàng), model có xu
hướng overconfident — nó có thể nói "confidence 0.95" trong khi con số thu nhập nó dùng để suy
luận là sai. Hậu quả: một action tài chính sai lại được "đóng dấu" bởi một con số tự tin cao,
làm vô hiệu hoá chính cơ chế an toàn (confidence gate) mà ta dựng ra.

Cách calibrate trước khi routing:

1. **Đối chiếu số liệu đầu vào với nguồn sự thật (ground truth)** — không dùng con số thu nhập
   do LLM ước lượng, mà lấy trực tiếp từ hệ thống lõi (core banking / CRM) trước khi cho vào
   bước routing. Confidence chỉ nên tính trên phần *quyết định*, không thay thế được việc xác
   minh *dữ liệu đầu vào*.
2. **Hiệu chỉnh thống kê (Platt scaling / isotonic regression)** dựa trên lịch sử: so sánh
   confidence agent tự báo với tỷ lệ human approve thực tế ở mỗi mức confidence, để suy ra một
   hàm ánh xạ confidence thô → xác suất calibrated.
3. **Self-consistency / ensemble:** chạy lại việc đánh giá nhiều lần (hoặc nhiều model) và dùng
   tỷ lệ đồng thuận giữa các lần chạy làm tín hiệu tin cậy bổ sung, thay vì tin một con số duy
   nhất do chính model đó tự chấm cho mình.
4. **Không bao giờ để confidence một mình quyết định** — đây chính là lý do hard policy rule
   trong lab này luôn override confidence cho `increase_credit_limit`: defense-in-depth, không
   đặt cược toàn bộ vào một con số mà bản thân nó có thể sai.
