# Tiền đăng ký Pha 2 (2026-12-02): SLSC-STaR — Huấn luyện `Qwen/Qwen3-8B` (`fp16`) bằng chuỗi chuyển trạng thái đã kiểm chứng tất định

> **Mục đích (Chương 3 — Thiết kế mô hình có năng lực State-Centric Reasoning):**
> Trên `N = 100` hội thoại FANToM độc lập (`audit/slsc_v01_holdout100_20261202/`), `Qwen3-8B` đóng băng chỉ đạt `42%` `All` (`k = 1`) và `45%` `All` (`k = 5`, `whole_structure_vote`), trong khi bộ kiểm chứng tất định SLSC (`slsc/runtime.py`) tách lỗi rất mạnh (`verified` `16,9%` vs `low` `56,7%`). Pha 2 kiểm tra xem **tự huấn luyện có lọc bằng bộ kiểm chứng tất định (SLSC-STaR / Rejection-Sampling SFT)** có biến `Qwen/Qwen3-8B` thành mô hình dịch trạng thái mạnh hơn rõ rệt trên **123 hội thoại FANToM niêm phong** hay không.

## 1. Dữ liệu & Tách tập tuyệt đối (0 giao nhau theo `conv_id`)
- **Nguồn chính thức:** `data/fantom/fantom_v1.json` (SHA-256 `6a898e95df9fa48608232e45a8eb8f531e4d633aaf1a023a2b910991a6bc7c6e`, `253` `conv_id` phân biệt).
- **Tập huấn luyện (`72` hội thoại sạch):** Lọc từ `130` hội thoại đã chạy ở Pha 1 (`conv_id` hạng `0..129`), chỉ giữ các hội thoại có ít nhất 1 vết tự sinh đạt **`All = True`, `0` hard conflicts, `0` implicit assumptions** dưới `slsc/runtime.py` (`72` hội thoại). Mỗi hội thoại lấy đúng **1 vết sạch ngắn nhất** (JSON chuẩn hoá gọn) để tránh lệch trọng số.
- **Tập kiểm thử niêm phong (`123` hội thoại):** Toàn bộ `123` `conv_id` còn lại (`hạng 130..252`), **0 giao nhau** với tập train/dev và chưa từng mở/chạy trước khi tiền đăng ký này được ghi.

## 2. Huấn luyện & Suy luận (`Qwen/Qwen3-8B`, `fp16`, Kaggle `2×T4`)
- **LoRA:** 8 lớp cuối (`layers 28..35`), đủ 7 ma trận chiếu tuyến tính, `r = 8`, `lora_alpha = 160`, `lora_dropout = 0.0`, tham số LoRA giữ `float32`, tối ưu `Adam(lr = 5e-5)`, `batch_size = 1`, **`iters = 144`** (đúng 2 epoch trên 72 hội thoại), **assistant-only cross-entropy loss** (chỉ tính loss trên phần JSON đầu ra), `2` seed độc lập (`seed 0`, `seed 1`).
- **Suy luận (`max_new_tokens = 256`, `enable_thinking = False`):** đánh giá 3 mô hình (`base`, `star_s0`, `star_s1`) trên cùng `123` hội thoại niêm phong với cả `k = 1` (`T = 0.0`) và `k = 5` (`T = 0.7`, `top_p = 0.9`, `whole_structure_vote`).

## 3. Giả thuyết & Quy tắc đọc (McNemar hai phía, Holm–Bonferroni $\alpha = 0{,}05$ qua 2 seed)
- **H-P2a (cải thiện trực tiếp ở `k = 1`):** `SLSC-STaR (k = 1)` vượt `Base (k = 1)` trên strict **`All`** (`123` hội thoại):
  - `supported_both_seeds`: cả 2 seed `star > base`, $p_{\min} < 0{,}025$ và $p_{\max} < 0{,}05$.
  - `supported_one_seed_same_dir`: $p_{\min} < 0{,}025$ (`star > base`), seed còn lại cùng chiều nhưng $p_{\max} \ge 0{,}05$.
  - `not_distinguishable`: $p_{\min} \ge 0{,}025$.
  - `opposite_or_inconsistent`: có seed đạt ý nghĩa thống kê theo chiều `base > star`.
- **H-P2b (hiệu quả tính toán):** So sánh `SLSC-STaR (k = 1)` (chi phí `1×`) với `Base (k = 5, whole_structure_vote)` (chi phí `5×`) trên `All`.
- **H-P2c (trần chất lượng & hiệu chuẩn ở `k = 5`):** So sánh `SLSC-STaR (k = 5)` vs `Base (k = 5)` trên `All` và kiểm tra chênh lệch lỗi `low − verified` trên `binary` của `SLSC-STaR (k = 5)`.
