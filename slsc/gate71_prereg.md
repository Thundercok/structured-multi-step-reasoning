# Tiền đăng ký Cổng 7.1 (2026-12-02): Thí nghiệm thử SLSC trên FANToM (`Qwen3-8B`, $k = 5$)

> **Mục đích:** Thực thi đúng Cổng 7.1 trong [`specs/2026-12-01-state-level-self-consistency-design.md`](specs/2026-12-01-state-level-self-consistency-design.md) trước khi đầu tư vào Formal Spec v0.1 và prototype đầy đủ. Nếu FAIL → dừng hoặc đổi hướng ngay.

## 1. Dữ liệu & Tách tập (cố định trước khi chạy)
- **Nguồn chính thức:** AI2 Mosaic FANToM v1 (`data/fantom/fantom_v1.json`, SHA-256 `6a898e95df9fa48608232e45a8eb8f531e4d633aaf1a023a2b910991a6bc7c6e`, 870 mục).
- **Tập pilot Cổng 7.1:** **30 hội thoại đầu tiên có `conv_id` phân biệt** (`short_context`), 1 mục đầu tiên mỗi `conv_id`. Toàn bộ các `conv_id` còn lại được giữ kín cho các đánh giá sau.
- **Tập câu hỏi chấm tất định (trong schema):** Toàn bộ bộ câu hỏi liên kết của mỗi mục: `infoAccessibilityQA_list`, `answerabilityQA_list`, `infoAccessibilityQAs_binary`, `answerabilityQAs_binary`.
- **Chỉ số chính (`All`):** Một mục tính là đúng **`All`** khi và chỉ khi **tất cả** các câu hỏi trong bộ trên (cả dạng `list` khớp chính xác tập nhân vật lẫn toàn bộ câu `binary` `yes/no`) đều đúng đồng thời.

## 2. Mô hình & Giao thức sinh bản dịch
- **Mô hình:** `Qwen3-8B-4bit` (MLX local, cùng snapshot dùng trong H1–H4; không fine-tune).
- **Schema sự kiện cố định (đóng):**
  - `present_init(agent)`: nhân vật có mặt từ đầu đoạn hội thoại (turn `-1`).
  - `join(turn, agent)`: nhân vật bước vào / quay lại ở lượt nói `turn`.
  - `leave(turn, agent)`: nhân vật rời đi ở lượt nói `turn`.
  - `inform(turn, speaker)`: lượt nói `turn` mà thông tin mục tiêu (từ câu hỏi `factQA`) được chia sẻ — mọi nhân vật đang có mặt tại `turn` đều biết thông tin đó.
- **Các hệ so sánh (trên cùng prompt & cùng `Qwen3-8B-4bit`):**
  1. `single_greedy` (`k = 1`, `T = 0.0`): một lần dịch duy nhất + replay tất định.
  2. `whole_structure_vote` (`k = 5`, `T = 0.7`): replay độc lập 5 bản dịch rồi bỏ phiếu đa số trên cả tập nhân vật biết thông tin (đối chứng kiểu Structured Self-Consistency).
  3. `slsc_event_merge` (`k = 5`, `T = 0.7`, `τ_high = 0.8` tức $\ge 4/5$, `τ_low = 0.4` tức $\ge 2/5$): gộp & bỏ phiếu ở mức **từng sự kiện**, lắp giao dịch theo độ ủng hộ giảm dần (sửa thiếu tiền điều kiện ngầm bằng `assumption`, bác mâu thuẫn cứng), rồi replay tất định.

## 3. Ngưỡng quyết định Go / Kill (chốt trước khi chạy)
- **Tiêu chí (a) — Đồng thuận dự báo lỗi (nhãn nhận thức có thông tin):**
  - Tỷ lệ sai (trên `All` và trên từng câu `binary`) ở nhóm có nhãn nhận thức thấp (`hypothesis` / `assumption`) phải **cao hơn nhóm `verified` ít nhất `+10 pp`**.
  - Nếu không đạt → **KILL** giả thuyết nhãn nhận thức sinh từ đồng thuận.
- **Tiêu chí (b) — Gộp từng sự kiện vượt đối chứng:**
  - Trên chỉ số **`All`** (30 hội thoại), `slsc_event_merge` phải **vượt `single_greedy`** và **cao hơn `whole_structure_vote` ít nhất `+3 pp`** (tức ít nhất `+1/30` hội thoại trên 30 hội thoại, không thua trên bất kỳ câu nào bị bất đồng có thể sửa).
  - Nếu `slsc_event_merge` không vượt `whole_structure_vote` → bỏ phần gộp từng mục và xem lại đóng góp chính của SLSC.
