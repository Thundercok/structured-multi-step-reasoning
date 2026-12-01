# Brief: SCCR (State-Centric Computational Reasoning)

> Chuyển nguyên văn từ `~/github/BACKLOG.md` ngày 2026-12-01, lúc tạo repo. Đây là đề bài, chưa phải spec.

- **Ghi ngày:** 2026-12-01
- **Mở khi:** sau EACL 2027 SRW (hạn 2026-12-15) và sau khi `bounded-reasoning-harness` xong (2026-12-05).
- **Repo dự kiến:** `~/github/state-centric-reasoning` (repo mới; không đặt trong harness hay multi-step, lý do bên dưới).
- **Tên đề tài tạm:** *An Extensible State-Transition Computational Substrate for Efficient and Reliable LLM Reasoning.*
  "SCCR" là tên tạm, không phải thuật ngữ có sẵn.

### Câu hỏi nghiên cứu

Có thể tổ chức reasoning thành một quá trình tính toán có trạng thái, thực thi độc lập, thay vì chủ yếu là chuỗi
token ngôn ngữ, để giảm token và tăng tính nhất quán không? Ngôn ngữ tự nhiên vẫn là giao diện vào/ra; LLM không bị
loại bỏ mà tương tác với một môi trường tính toán bên ngoài theo vòng phản hồi có kiểm soát. **Không giả định SCCR rẻ
hơn**: chi phí là câu hỏi cần đo.

### Quyết định đã chốt (không tự ý đổi; muốn đổi phải nêu lý do lý thuyết hoặc thực nghiệm trước)

1. **Mô hình state-centric:** reasoning = chuỗi trạng thái tường minh + chuyển trạng thái đã kiểm tra.
2. **Hybrid:** lõi phép toán tin cậy cố định + cơ chế mở rộng + kiểm tra trước khi cho phép phép toán mới chạy.
3. **Cập nhật trạng thái kiểu giao dịch:** chạy trên trạng thái tạm, kiểm tra pre/post/invariant, commit nguyên tử
   hoặc rollback; không trạng thái nào chưa kiểm tra đủ được thành trạng thái chính thức.
4. **Bất định tường minh:** mỗi mục thông tin có giá trị, trạng thái nhận thức (fact / assumption / hypothesis /
   inferred / verified), nguồn gốc, độ tin (khi có nghĩa), trạng thái kiểm tra, phiên bản. Không coi confidence do LLM
   tự báo là xác suất đã hiệu chỉnh.

### Mô hình sơ bộ (cần phản biện, chưa chốt)

- `SCCR = (S, O, T, V, M, E, P)`: không gian trạng thái, tập phép toán, hệ chuyển, kiểm tra, bộ nhớ, mở rộng, chính
  sách điều khiển.
- `S_t = (G_t, F_t, C_t, D_t, Q_t, U_t)`: mục tiêu, sự kiện, ràng buộc, quyết định, việc chờ, bất định.
- `S_{t+1} = T(S_t, o_t)`, yêu cầu `Pre(S_t, o_t)` và `Post(S_t, o_t, S_{t+1})`.
- Kiến trúc: giao diện NL → lớp diễn giải neural → runtime (state manager, operation registry, transition engine,
  verification engine, persistent memory, control policy) → lớp sinh câu trả lời. LLM có thể gọi runtime nhiều lần.

### Bảy vấn đề lý thuyết mở

Bùng nổ trạng thái; grounding ngữ nghĩa (trạng thái đầu sai ý người dùng); độ tin của phép toán mở rộng; lan truyền
bất định; ngữ nghĩa giao dịch (rollback, cập nhật đồng thời, xung đột); điều kiện dừng; khi nào chi phí duy trì và
kiểm tra trạng thái vượt reasoning thường.

### Năm deliverable, làm theo thứ tự

1. **Literature review có kiểm citation:** PAL, PoT, neuro-symbolic, bộ nhớ / trừu tượng trạng thái của agent, kiểm
   chứng hình thức cho agent LLM, kiến trúc agent có trạng thái. Nêu rõ phần nào đã có, phần nào có thể là khoảng
   trống.
2. **Formal Specification v0.1:** cấu trúc trạng thái, schema phép toán, luật chuyển, pre/post, invariant, commit /
   rollback, biểu diễn bất định, ngữ nghĩa event history, phép toán lõi và mở rộng, control policy. Ghi mọi giả định.
3. **Tính chất hình thức:** bảo toàn tính hợp lệ, tính nguyên tử, truy vết được, tất định của lõi, an toàn mở rộng,
   bảo toàn / lan truyền bất định. Phát biểu định lý + phác thảo chứng minh; không gọi là "đã chứng minh" khi chưa có.
4. **Prototype Python tối thiểu:** runtime nhỏ, test được; không làm framework agent tự trị.
5. **Giao thức thực nghiệm:** baseline CoT, PAL/PoT, agent có bộ nhớ, SCCR đầy đủ; ablation bỏ verification /
   persistent state / extension / control policy / explicit uncertainty. **Phải tách được lợi ích của SCCR khỏi lợi
   ích của việc chỉ dùng Python bên ngoài.**

Phản hồi đầu tiên khi mở lại: (1) hiểu hướng nghiên cứu, (2) phản biện mô hình hiện tại, (3) năm công trình gần nhất,
(4) vấn đề lý thuyết quan trọng nhất chưa giải, (5) dàn ý Formal Spec v0.1. Chưa viết paper.

### Đọc trước khi mở

- **Gần nhất, phải so sánh trực tiếp** (đã có trong `structured-multi-step-reasoning/docs/research_plan.md`, chưa đọc
  toàn văn): [Breaking the Chain](https://arxiv.org/abs/2603.16475): đưa ánh xạ ra công cụ ngoài gần như xóa khoảng cách
  trung thực; [Structural CoT](https://arxiv.org/abs/2610.15107): đồ thị thực thi được, cùng nhóm tác giả.
- **Bằng chứng nội bộ làm động lực:** multi-step H4 (trace bằng token bị lệch sau khi tiếp nhận bước sửa) và luận điểm
  "chương trình độc lập bắt lỗi tốt hơn chương trình dịch"; harness: `think=1024` tốt hơn `4096` (thêm token reasoning
  không phải lúc nào cũng tốt hơn).
- **Kiến trúc tương tự đã có:** `archetype-symbolic-reasoning` (tuple hình thức, kernel tất định, MCP).

### Vì sao repo riêng

- `bounded-reasoning-harness`: kết quả của một cuộc thi, nên gắn tag và đóng băng khi xong; đề tài khác (agent SWE).
- `structured-multi-step-reasoning`: đối tượng là chính mô hình (LoRA); SCCR lấy runtime bên ngoài làm đối tượng.
  Đưa vào sẽ là lần đổi hướng thứ tư của đề tài NCKH.
- Viết spec trước rồi mới code, để repo không phình nhanh hơn tốc độ hiểu nó.
