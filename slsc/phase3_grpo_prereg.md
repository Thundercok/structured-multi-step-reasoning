# Tiền đăng ký Pha 3 (2026-12-02): SLSC-GRPO — Huấn luyện RL có bộ kiểm chứng tất định trên `Qwen/Qwen3-8B` (`fp16`)

> **Mục đích:** Pha 2 (`SLSC-STaR`, SFT dương tính 72 câu) đạt `43,1%–46,3%` `All` ở `k=1` vs `Base 41,5%` (`not_distinguishable`), vì chỉ học từ vết đúng mà không bị phạt khi xả `inform` sau `join`. Pha 3 kiểm tra xem **GRPO với phần thưởng xác định từ bộ replay SLSC** (có cả thưởng dương lẫn **phạt âm trực tiếp** trên cùng một hội thoại) có vượt rõ rệt cả `Base` lẫn `SLSC-STaR` trên **123 hội thoại FANToM niêm phong** hay không.

## 1. Dữ liệu & Tách tập tuyệt đối (0 giao nhau theo `conv_id`)
- **Tập huấn luyện GRPO (`441` mục):** Toàn bộ các `part_id` thuộc `130` `conv_id` đã mở (`hạng 0..129` trong `data/fantom/fantom_v1.json`, SHA-256 `6a898e95df9fa48608232e45a8eb8f531e4d633aaf1a023a2b910991a6bc7c6e`).
- **Tập kiểm thử niêm phong (`123` hội thoại):** Chính xác `123` `conv_id` cuối (`hạng 130..252`), khớp 100% với tập test Pha 2 (`0` giao nhau với tập train).

## 2. Thuật toán GRPO & Hàm thưởng tất định (`Qwen/Qwen3-8B` `fp16`, Kaggle `2×T4`)
- **LoRA:** 8 lớp cuối (`28..35`), 7 ma trận chiếu, `r = 8`, `lora_alpha = 160`, tham số LoRA `float32`, `Adam(lr = 2e-5)`, `grad_clip = 1.0`, `steps = 120`, nhóm `G = 4` (`T = 0.8`, `top_p = 0.95`, `max_new_tokens = 220`), hệ số KL $\beta = 0{,}04$ (so với `base` qua `disable_adapter()`), `2` seed độc lập (`seed 0`, `seed 1`).
- **Hàm thưởng tất định từ `slsc/runtime.py`:**
  $$R = 1{,}0 \cdot \mathbb{I}[\text{All}=\text{True}] + 0{,}5 \cdot \text{binary\_acc} - 0{,}5 \cdot \mathbb{I}[\text{parse\_empty hoặc hard\_conflict}]$$
- **Chuẩn hoá advantage theo nhóm:** $A_j = (R_j - \mu_R)/(\sigma_R + 10^{-4})$; bỏ qua bước cập nhật nếu $\sigma_R < 10^{-6}$ (cả 4 mẫu bằng điểm nhau).

## 3. Giả thuyết & Quy tắc đọc (McNemar hai phía, Holm–Bonferroni $\alpha = 0{,}05$ qua 2 seed)
- **H-P3a (Training effect — `k = 1`, không dùng bỏ phiếu lúc suy luận):** `SLSC-GRPO (k = 1)` vượt `Base (k = 1)` trên strict **`All`** (`123` hội thoại).
- **H-P3b (Vượt trần SFT — `k = 1`):** `SLSC-GRPO (k = 1)` vượt `SLSC-STaR (k = 1)` cùng seed trên **`All`** và **`binary`**.
- **H-P3c (Training vs Verifier — hiệu quả):** `SLSC-GRPO (k = 1)` vs `Base (k = 5, whole_structure_vote)`.
- **H-P3d (Kết hợp RL + Verifier — `k = 5`):** `SLSC-GRPO (k = 5)` vs `Base (k = 5)` và giữ nguyên khoảng cách hiệu chuẩn bất định `low − verified` trên `binary`.
- **Phân tích theo độ dài (Điểm #5):** Báo cáo riêng độ chính xác `All` theo 2 nửa độ dài hội thoại (`short` $\le$ trung vị số lượt nói vs `long` $>$ trung vị).
