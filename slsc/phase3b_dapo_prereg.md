# Tiền đăng ký Pha 3b (2026-12-03): SLSC-DAPO — Dynamic-Filtering GRPO khắc phục Zero-Variance Collapse trên `Qwen/Qwen3-8B` (`fp16`)

> **Mục đích:** Ở Pha 3 (`SLSC-GRPO`, `G = 4`, `T = 0.8`, `120` rollout thô), **`74%` (`89/120`, s0) và `65%` (`78/120`, s1)** số bước có `std_r = 0` nên bị bỏ qua — mô hình mới thực sự học `31–42` bước gradient, đạt `44,7%`/`43,9%` `All` ở `k=1` vs `Base 41,5%` (`not_distinguishable`). Pha 3b áp dụng **Dynamic Filtering kiểu DAPO** (`G = 6`, `T = 1.0`, chạy tới khi đủ **`80` bước cập nhật gradient thật**) để kiểm tra xem việc giải phóng tín hiệu gradient có giúp RL vượt có ý nghĩa thống kê `Base` và `SLSC-STaR` trên `123` hội thoại FANToM niêm phong hay không.

## 1. Dữ liệu & Tách tập (khớp tuyệt đối Pha 3, 0 giao nhau)
- **Tập train:** Đúng `441` mục thuộc `130` `conv_id` đã mở (`hạng 0..129`, SHA-256 `fantom_v1.json` không đổi).
- **Tập test niêm phong:** Đúng `123` `conv_id` cuối (`hạng 130..252`), cache sẵn `eval_base/parses.jsonl`.

## 2. Cấu hình DAPO-GRPO (`Qwen/Qwen3-8B` `fp16`, Kaggle `2×T4`)
- **LoRA & Tối ưu:** 8 lớp cuối (`28..35`), 7 ma trận chiếu, `r = 8`, `lora_alpha = 160`, LoRA `float32`, `Adam(lr = 2e-5)`, `grad_clip = 1.0`, KL $\beta = 0{,}04$ (so với `base` qua `disable_adapter()`), `2` seed độc lập (`seed 0`, `seed 1`).
- **Dynamic Filtering:** Nhóm **`G = 6`**, `temp = 1.0`, `top_p = 0.95`, `max_new_tokens = 220`. Bỏ qua mọi nhóm có $\sigma_R < 10^{-6}$ (không tính vào số bước cập nhật), dừng khi đạt đủ **`TARGET_UPDATES = 80`** bước cập nhật gradient thật (hoặc chạm trần an toàn `MAX_ROLLOUTS = 240`).
- **Hàm thưởng tất định (giữ nguyên Pha 3):**
  $$R = 1{,}0 \cdot \mathbb{I}[\text{All}=\text{True}] + 0{,}5 \cdot \text{binary\_acc} - 0{,}5 \cdot \mathbb{I}[\text{parse\_empty hoặc hard\_conflict}]$$

## 3. Giả thuyết & Quy tắc đọc (McNemar hai phía, Holm–Bonferroni $\alpha = 0{,}05$ qua 2 seed)
- **H-P3b-a (Training effect — `k = 1`):** `SLSC-DAPO (k = 1)` vượt `Base (k = 1)` trên strict **`All`** (`123` hội thoại).
- **H-P3b-b (Hiệu quả — `k = 1` vs `k = 5`):** `SLSC-DAPO (k = 1)` vs `Base (k = 5, whole_structure_vote)`.
- **H-P3b-c (Kết hợp RL + Verifier — `k = 5`):** `SLSC-DAPO (k = 5)` vs `Base (k = 5)` và duy trì khoảng cách hiệu chuẩn bất định `low − verified` trên `binary`.
- **Theo dõi cơ chế:** Ghi lại `actual_updates`, `total_rollouts`, `zero_var_rate`, và `length_split_All` (`short` vs `long`, `median = 19` lượt).
