# Tiền đăng ký H7 (2026-12-01): Đối chứng 229 cặp gốc trên `Qwen/Qwen3-8B` (`fp16`, `2×T4`)

> **Mục đích (Tách nguyên nhân sau kết quả âm tính H6):**
> Trong H6 (194 cặp sạch `Calc:`, `Qwen/Qwen3-8B` `fp16`, 319 câu GSM-Plus mới), hiệu ứng `self > human` trên B1 biến mất (`not_distinguishable`: Seed 0: `-3,3 pp`, $p = 0{,}508$; Seed 1: `-1,3 pp`, $p = 1{,}000$). Vì H6 thay đổi đồng thời 2 yếu tố so với H3/H4 (**lọc 35 cặp nhiễu `Calc:`** và **chuyển `4-bit MLX` → `fp16 PyTorch`**), H7 giữ nguyên *toàn bộ* cấu hình H6 và chỉ khôi phục lại **229 cặp huấn luyện gốc** của H3/H4 để tách riêng 2 nguyên nhân.

## 1. Dữ liệu & Huấn luyện (khớp tuyệt đối H6, chỉ đổi 194 → 229 cặp)
- **Tập huấn luyện (229 cặp gốc):** Toàn bộ 229 cặp từ `audit/trace_source_20261117/data/{self,human}/train.jsonl`, **không lọc bỏ** 35 cặp nhiễu `Calc:`.
- **Siêu tham số LoRA & suy luận:** Y hệt H6 (`Qwen/Qwen3-8B` `fp16`, `2×T4`, `hf_runner.py`, 8 lớp cuối `28..35`, 7 ma trận chiếu tuyến tính, `r = 8`, `lora_alpha = 160`, `Adam(lr = 5e-5)`, `batch_size = 1`, `iters = 200`, 4 adapter `{self, human} × {seed 0, seed 1}`).
- **Tập đánh giá:** Đúng **319 câu** `data/gsm_plus_v1/holdout_819.jsonl[500:819]` của H6 (SHA-256 giống hệt H6).

## 2. Quy tắc đọc & Chẩn đoán 2×2
- **H7 chính (`self` vs. `human` trên B1):** McNemar chính xác hai phía cho Seed 0 và Seed 1, Holm–Bonferroni $\alpha = 0{,}05$ (cùng 5 mức đọc như H6: `replicated_both_seeds`, `supported_one_seed_same_dir`, `mixed_one_seed_opposite_ns`, `not_distinguishable`, `opposite_or_inconsistent`).
- **H7b cơ chế:** McNemar hai phía cho `derailed_after_using_new` so với `bypass_or_revert`.
- **Phân định nguyên nhân so với H6 (`fp16`, 194 cặp):**
  - **Nếu H7 tái lập `self > human`** (đặc biệt kèm chênh lệch `derailed` ở `human` > `self`): **35 cặp nhiễu `Calc:`** (Limitation #1) là nguyên nhân trực tiếp gây ra hiệu ứng trên Qwen3-8B; việc làm sạch dữ liệu triệt tiêu hiệu ứng.
  - **Nếu H7 cũng `not_distinguishable`** (`self ≈ human`): 35 cặp nhiễu `Calc:` **không phải** nguyên nhân chính; khác biệt giữa H3/H4 và H6/H7 nằm ở **ngăn xếp `4-bit MLX` vs. `fp16 PyTorch`** (hoặc đặc trưng tập 319 câu).
