# Kết quả thí nghiệm H5: Tái lập chéo họ mô hình (`allenai/Llama-3.1-Tulu-3-8B`, `fp16`)

**Ngày hoàn tất đo & phân tích:** 2026-11-28 (tải về & kiểm định 2026-12-01, `audit/llama31_trace_source_20261127/run_llama31_h5/results.json`)
**Tiền đăng ký:** `docs/llama31_trace_source_prereg.md` (commit `cde0bc75`) và bản bổ sung đổi checkpoint `docs/llama31_trace_source_prereg_amendment_20261127.md` (soạn & đóng gói vào bundle trước khi chạy `Tulu-3-8B`, commit sau khi chạy).
**Mô hình & phần cứng:** `allenai/Llama-3.1-Tulu-3-8B` (`LlamaForCausalLM`, 32 lớp, không có `<think>` bẩm sinh), `torch.float16` trên Kaggle `2× NVIDIA T4` (tham số LoRA giữ `float32` khi tối ưu Adam, gộp về `fp16` khi suy luận).
**Tập huấn luyện (`check.json`):** Quét 400 câu ứng viên GSM8K sạch `Calc:`, giữ **$K = 239$ cặp** (`self` vs. `human`, `problems = []`, `bad_strict = 0`, `over_512 = 0`, độ dài trung bình `203,5` vs. `189,1` token; loại 25 `wrong_calc`, 41 `step_without_calc`, 68 `bad_format`, 27 `wrong_answer`).
**Tập đánh giá:** 500 câu đầu của `data/gsm_plus_v1/holdout_819.jsonl` (`sha256 = d079e99a...`).

---

## 1. Kết luận trung thực theo quy tắc đọc (Phương án a)

1. **H5 (phép kiểm chính B1, `self` vs. `human`, McNemar chính xác hai phía, Holm–Bonferroni $\alpha = 0{,}05$) — KHÔNG TÁI LẬP ĐẦY ĐỦ (HỖN HỢP 1/2 SEED):**
   - **Seed 0 ($n = 101$ câu chung B1):** `self` đạt **88/101 (87,1%)** vs. `human` đạt **78/101 (77,2%)**; cặp bất đồng `13 / 3`, chênh lệch **+9,9 đ%** (95% CI `[+2,4; +17,4]`), **$p = 0{,}0213 < 0{,}025$** (đạt ngưỡng Holm bậc 1, cùng chiều Qwen3-8B).
   - **Seed 1 ($n = 110$ câu chung B1):** `self` đạt **91/110 (82,7%)** vs. `human` đạt **94/110 (85,5%)**; cặp bất đồng `3 / 6`, chênh lệch **−2,7 đ%** (95% CI `[−8,0; +2,6]`), **$p = 0{,}5078$** (ngược dấu nhẹ, không có ý nghĩa thống kê).
   - **Ghi nhận minh bạch về khe hở quy tắc đọc giữa code và văn bản:** Hàm `holm_reading_two_seeds` trong `hf_runner.py` xuất nhãn `supported_one_seed_holm` vì chỉ kiểm $p_{\min} < 0{,}025$ đúng chiều và $p_{\max} \ge 0{,}05$. Tuy nhiên, Luật 2 trong văn bản `docs/llama31_trace_source_prereg.md` đòi seed còn lại **cùng chiều**, trong khi Luật 4 chỉ kích hoạt nếu seed ngược chiều đạt ý nghĩa thống kê. Kết quả rơi đúng vào khe hở này; ta chọn cách đọc chặt và trung thực hơn: **không tái lập sạch qua 2 seed (hiệu ứng hỗn hợp, chỉ xuất hiện ở 1/2 seed)**.

2. **H5b (phép kiểm cơ chế tiền đăng ký: Derailment vs. Bypass trên B1) — KHÔNG PHÂN BIỆT ĐƯỢC:**
   - **Derailment (`human` vs. `self`):** Seed 0: `5 vs. 2` (`3 / 0`, +3,0 đ%, $p = 0{,}250$); Seed 1: `4 vs. 8` (`1 / 5`, −3,6 đ%, $p = 0{,}219$). Nhãn Holm: `not_distinguishable` (`derail_diff_exceeds_bypass_both_seeds = False`).
   - **Bypass / revert (`human` vs. `self`):** Seed 0: `8 vs. 4` (`6 / 2`, +4,0 đ%, $p = 0{,}289$); Seed 1: `5 vs. 5` (`1 / 1`, 0,0 đ%, $p = 1{,}000$).
   - Không có bằng chứng xác nhận cơ chế trật đường ray chiếm ưu thế trên `Llama-3.1-Tulu-3-8B`.

---

## 2. Chỉ số phụ & kiểm tra độ nhạy (McNemar theo cặp `self` vs. `human`)

| Phép kiểm | Seed | $n$ chung | `self` vs. `human` | Bất đồng (chỉ S / chỉ H) | Chênh lệch (95% CI) | McNemar $p$ |
|---|---|---:|---|---:|---|---:|
| **Chính: B1 (`expected != None`)** | **0** | **101** | **88 (87,1%) vs. 78 (77,2%)** | **13 / 3** | **+9,9 đ% [+2,4; +17,4]** | **0,0213** |
| **Chính: B1 (`expected != None`)** | **1** | **110** | **91 (82,7%) vs. 94 (85,5%)** | **3 / 6** | **−2,7 đ% [−8,0; +2,6]** | **0,5078** |
| Phụ: Chỉ số gốc (mọi câu có kế hoạch) | 0 | 111 | 91 (82,0%) vs. 79 (71,2%) | 16 / 4 | +10,8 đ% [+3,2; +18,4] | 0,0118 |
| Phụ: Chỉ số gốc (mọi câu có kế hoạch) | 1 | 121 | 98 (81,0%) vs. 94 (77,7%) | 10 / 6 | +3,3 đ% [−3,1; +9,8] | 0,4545 |
| Độ nhạy: `originally_correct == True` (B1) | 0 | 87 | 77 (88,5%) vs. 72 (82,8%) | 8 / 3 | +5,7 đ% [−1,6; +13,1] | 0,2266 |
| Độ nhạy: `originally_correct == True` (B1) | 1 | 95 | 80 (84,2%) vs. 82 (86,3%) | 2 / 4 | −2,1 đ% [−7,1; +2,9] | 0,6875 |

*(Lưu ý: trên chỉ số gốc gộp cả `expected = None`, cả hai seed đều dương vì `human` có tỷ lệ vết bị gắn cờ `expected = None` cao hơn gấp đôi so với `self`: 24/192 và 24/188 so với 11/220 và 9/218.)*

---

## 3. Bảng mô tả đầy đủ 5 mô hình trên 500 câu GSM-Plus

| Mô hình | `Fmt` (/500) | `Acc` (/500, Wilson 95% CI) | `Trn` | `Pln` | `Flg` | `B1%` | `All%` | `fol` | `rnd` | `app` | `rev` | `oth` | `mov` | `noa` | `Byp` | `Der` |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `base_prefill` | 393 | 401 (80,2% [76,5–83,5]) | 1 | 258 | 7 | 86,1 | 83,7 | 216 | 17 | 2 | 10 | 8 | 5 | 0 | 10 | 6 |
| `self_s0` | 301 | 392 (78,4% [74,6–81,8]) | 1 | 220 | 11 | 86,1 | 81,8 | 180 | 9 | 3 | 13 | 7 | 8 | 0 | 10 | 7 |
| `human_s0` | 318 | 333 (66,6% [62,4–70,6]) | 6 | 192 | 24 | 76,2 | 66,7 | 128 | 11 | 4 | 13 | 14 | 21 | 1 | 12 | 13 |
| `self_s1` | 297 | 385 (77,0% [73,1–80,5]) | 5 | 218 | 9 | 82,3 | 78,9 | 172 | 10 | 4 | 11 | 14 | 7 | 0 | 10 | 13 |
| `human_s1` | 294 | 336 (67,2% [63,0–71,2]) | 5 | 188 | 24 | 83,5 | 72,9 | 137 | 12 | 2 | 5 | 9 | 23 | 0 | 6 | 7 |

### Quan sát mô tả nổi bật (ngoài phép kiểm chính)
- **Độ chính xác tụt mạnh và nhất quán ở cả 2 seed khi huấn luyện bằng vết người:** `human` giảm xuống `66,6%` và `67,2%` (so với `self`: `78,4%` và `77,0%`, chênh **−10,8 đ%** trung bình; `base_prefill`: `80,2%`), trong khi độ hợp lệ định dạng gần tương đương (`294–318/500`).
- **Tỷ lệ vết bị gắn cờ (`expected = None`) tăng gấp đôi ở `human` (`24` vs. `9–11`),** kéo theo tập giao B1 chung chỉ còn `101` và `110` câu (~50% số câu có kế hoạch), khiến lực kiểm định McNemar nhỏ hơn đáng kể so với H3/H4 trên Qwen3-8B (`n = 140–152`).
