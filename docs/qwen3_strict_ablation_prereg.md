# Tiền đăng ký H6 (2026-12-01): Ablation lọc sạch `Calc:` (194 cặp) trên `Qwen/Qwen3-8B` (`fp16`, `2×T4`)

> **Mục đích (Gỡ dứt điểm Limitation #1 và lượng tử hóa 4-bit trên Qwen3-8B):**
> Trong H3/H4, có 8/229 vết `human` thiếu `Calc:` ở bước cuối (`answer_from_last_calc = False`) và 28/229 vết có ít nhất một `Step` không kèm `Calc:`. H6 lọc bỏ toàn bộ các cặp này ở **cả hai phía** `self` và `human`, đồng thời chạy trên `Qwen/Qwen3-8B` ở độ chính xác **`fp16` (16-bit không lượng tử hóa)** trên `2× NVIDIA T4`.

## 1. Dữ liệu & Huấn luyện
- **Tập huấn luyện (194 cặp sạch tuyệt đối):** Lọc từ đúng 229 cặp của `audit/trace_source_20261117/data/{self,human}/train.jsonl`, chỉ giữ các câu mà **cả `self` lẫn `human`** đều thỏa `is_strict_trace_clean` (`format_valid`, `calc_accuracy = 1.0`, `answer_from_last_calc = True`, mọi `Step` có $\ge 1$ `Calc:`, $\le 512$ token) $\Rightarrow$ **$K = 194$ cặp** (0 dòng nhiễu ở cả hai phía).
- **Siêu tham số LoRA (khớp H3/H4/H5):** `Qwen/Qwen3-8B` (`torch.float16`, `device_map="auto"` trên `2×T4`), 8 lớp cuối (`layers 28..35`), đủ 7 ma trận chiếu tuyến tính, `r = 8`, `lora_alpha = 160` (`scale = 20.0`), tham số LoRA giữ `float32` khi tối ưu `Adam(lr = 5e-5)`, `batch_size = 1`, `iters = 200`, 4 adapter `{self, human} × {seed 0, seed 1}`, gộp về `fp16` khi suy luận.
- **Tập đánh giá mới hoàn toàn:** **319 câu còn lại** của `data/gsm_plus_v1/holdout_819.jsonl` (`items[500:819]`, **0 câu giao** với 500 câu H3 và **0 câu giao** với 500 câu H4).

## 2. Giả thuyết & quy tắc đọc (đã vá khe hở Luật 2)
- **H6 chính (`self` vs. `human` trên B1):** McNemar chính xác hai phía cho Seed 0 và Seed 1, Holm–Bonferroni $\alpha = 0{,}05$:
  - `replicated_both_seeds`: `self > human` ở cả 2 seed, $p_{\min} < 0{,}025$ và $p_{\max} < 0{,}05$.
  - `supported_one_seed_same_dir`: $p_{\min} < 0{,}025$ (`self > human`), seed còn lại cùng chiều (`self > human`) nhưng $p_{\max} \ge 0{,}05$.
  - `mixed_one_seed_opposite_ns`: $p_{\min} < 0{,}025$ (`self > human`), seed còn lại ngược dấu nhưng không có ý nghĩa thống kê ($p_{\max} \ge 0{,}05$).
  - `not_distinguishable`: $p_{\min} \ge 0{,}025$.
  - `opposite_or_inconsistent`: có seed đạt ý nghĩa thống kê theo chiều `human > self`.
- **H6b cơ chế (`human` vs. `self` trên B1):** McNemar chính xác hai phía cho `derailed_after_using_new` (Holm 2 seed) so với `bypass_or_revert`.
- **Ý nghĩa phản chứng:** Nếu H6 tái lập trên 194 cặp sạch `Calc:` ở `fp16`, nhiễu 8/229 dòng thiếu `Calc:` và lượng tử hóa 4-bit **không phải** nguyên nhân chính của hiệu ứng trên Qwen3-8B; nếu khoảng cách sụp đổ về 0, nhiễu cấu trúc là nguyên nhân chính.
