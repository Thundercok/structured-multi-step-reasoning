# Bản đồ repo

Đọc file này trước mọi file khác. Mục đích: biết repo **đang bảo vệ claim nào**, mỗi claim lấy số từ đâu, và phần nào
có thể bỏ qua. File này không thay `docs/research_plan.md`; nó chỉ trỏ vào đó.

Lập ngày 2026-12-01 (cập nhật 2026-12-02: bổ sung H5–H7 `fp16`). Mọi con số bên dưới đã được dò lại tới file kết quả gốc (cột "Nguồn"), không chép từ bài báo.

## 1. Hai đích + kiểm chứng `fp16` sau đóng băng

| Đích | Hạn / Trạng thái | File | Claim trung tâm |
| --- | --- | --- | --- |
| EACL 2027 SRW | 2026-12-15 (đóng băng `eacl2027-srw-final`) | `docs/paper/eacl2027_srw/main.tex` | Nguồn trace (self / human) quyết định mô hình có làm theo bước bị sửa không, theo liều (H3, H4 trên `Qwen3-8B-4bit` MLX) |
| Kiểm chứng `fp16` (H5–H7) | Hoàn thành `2026-12-01` | `docs/llama31_trace_source_prereg.md`, `docs/qwen3_strict_ablation_prereg.md`, `docs/qwen3_fp16_229_control_prereg.md` | H5 (`Llama-3.1-8B` `fp16`): hỗn hợp `1/2` seed (`+9,9 pp`, `p=0,021`; `−2,7 pp`, `p=0,508`). H6 (`Qwen3-8B` `fp16`, 194 cặp sạch) & H7 (`Qwen3-8B` `fp16`, 229 cặp gốc): cả hai `not_distinguishable` (`p ≥ 0,109`) → hiệu ứng H3/H4 nhạy với `4-bit` MLX vs `fp16`. |
| **SLSC / State-Centric Model** | Đang mở (`slsc/`) | `slsc/brief.md`, `slsc/specs/2026-12-01-state-level-self-consistency-design.md`, `slsc/smsr_motivation.md` | Pha 1: kiểm chứng State-Level Self-Consistency (bỏ phiếu sự kiện + replay tất định trên FANToM, Cổng 7.1). Pha 2: dùng verifier SLSC luyện mô hình nhỏ có năng lực state-centric reasoning. |
| NCKH | chưa rõ | `docs/paper/nckh_structured_reasoning.tex`, `docs/nckh_defense_guide.md` | Chương trình độc lập bắt lỗi lập luận tốt hơn chương trình dịch ("Circular Confirmation Trap") |

**Trạng thái bài EACL: đã xong, đóng băng 2026-12-01** (tag `eacl2027-srw-final`; 367/367 số khớp file thô, xem
`audit/eacl_table_check_20261201/RESULTS.md`). Chỉ còn bước nộp. Bài NCKH chưa xong.

**Hai bài chỉ chung nhóm E1–E3.** Bài NCKH không nhắc H3/H4, trong khi đó là kết quả tiền đăng ký mạnh nhất của repo.
Claim trung tâm của NCKH (N3) chỉ có trên tập dev, 24 lỗi, nhãn tự động, chưa có người rà. Đây là quyết định cần chốt
trước khi bảo vệ: xem mục 5.

## 2. Claim của bài EACL

Cột "Loại": **prereg** = ngưỡng ghi và commit trước khi chấm; **post-hoc** = quyết định sau khi xem kết quả.

| ID | Claim | Loại | Tiền đăng ký | Nguồn | Số |
| --- | --- | --- | --- | --- | --- |
| E1 | CF SFT làm theo bước sửa nhiều hơn Plain SFT trên GSM8K test niêm phong | prereg, test niêm phong (đã dùng, không chấm lại) | `docs/sealed_test_gsm8k_prereg.md` | `audit/gsm8k_sealed_test_20261111/RESULTS.md:19` | +4,8 điểm, p = 0,0018 |
| E2 | Lợi thế CF > Plain **không** lặp lại trên GSM-Plus | prereg | `docs/gsm_plus_replication_prereg.md`, `docs/gsm_plus_h1_holdout_prereg.md` | `audit/gsm_plus_replication_20261114/RESULTS.md:16`; `audit/gsm_plus_h1_holdout_20261115/RESULTS.md:16` | p = 0,689; p = 0,512 |
| E3 | Plain SFT làm theo bước sửa kém hơn mô hình gốc (lặp lại được) | ý tưởng post-hoc, lần lặp lại là prereg | `docs/gsm_plus_replication_prereg.md` | `audit/gsm_plus_replication_20261114/RESULTS.md:17` | −9,2 điểm, p = 0,0076 |
| E4 | Trace tự sinh (`self`) giữ việc làm theo bước tốt hơn trace người viết (`human`) | prereg, 2 seed | `docs/trace_source_prereg.md`; `audit/trace_source_seed1_20261119/PREREG.md` | `audit/trace_source_20261117/RESULTS.md:26`; `audit/trace_source_seed1_20261119/results.json` | +8,6 điểm, p = 0,023; +9,7 điểm, p = 0,0066 |
| E5 | Càng nhiều trace human, việc làm theo bước càng giảm (theo liều) | prereg + amendment trước khi chấm | `docs/trace_dose_prereg.md`, `docs/trace_dose_prereg_amendment_20261123.md` | `audit/trace_dose_20261120/RESULTS.md:30` | b = −0,649, p = 0,00103 |
| E6 | Mức giảm đến từ việc **lệch hướng sau khi đã dùng số bị sửa**, không phải bỏ qua bước | **post-hoc** | không có | `audit/trace_dose_20261120/EXPLORATORY_continuation_derailment.md:36-37` | bỏ qua: p = 0,335; lệch hướng: p = 0,00136 |

Giới hạn đã ghi trong bài, cần thuộc: adapter 0% và 100% của H4 chính là adapter của H3, nên nếu chỉ dùng 6 adapter
mới thì độ dốc không có ý nghĩa (p = 0,25); 8/229 trace human thiếu dòng `Calc` ở bước cuối.

## 3. Claim riêng của bài NCKH

| ID | Claim | Loại | Nguồn | Số |
| --- | --- | --- | --- | --- |
| N1 | Fine-tune `Step`/`Calc` trên GSM8K: mô hình làm theo bước sửa, nhưng độ đúng thấp hơn mô hình gốc | dev | `audit/lora_gsm8k_enriched_20261107/README.md:47` | 61/65 (93,8%) làm theo |
| N2 | Kiểm tra đẳng thức trong trace gần như không bắt được lỗi trên MATH | prereg, **không đạt** | `audit/math_dev200_20261103/README.md:17` | 2/82 |
| N3 | Chương trình độc lập bắt lỗi lập luận gấp ~5 lần chương trình dịch | prereg, **chỉ dev**, nhãn tự động | `audit/math_final_20261104/README.md:19,30` | 10/24 so với 2/24, p = 0,0215 |
| N4 | Trace phẳng trên MATH bị cắt cụt và lặp | dev, mô tả | `audit/lora_math_20261107/README.md:52,60` | 40/55 đúng khi không cắt; 34/45 lặp |

**Câu nói quá cần sửa trước khi bảo vệ:** `docs/nckh_defense_guide.md:43` ghi "Chứng minh cạm bẫy xác nhận vòng lặp
(Theorem 1)", và dòng 328 ghi "chứng minh bằng toán học". Số liệu chỉ cho phép nói "thấy trên một lượt dev". Dòng 20
của cùng file đã viết đúng; nên viết theo dòng 20.

## 4. Đang chạy, chưa có kết quả

- **H5, Llama-3.1-8B lặp lại E4:** `docs/llama31_trace_source_prereg.md` (+ amendment 2026-11-27),
  `audit/llama31_trace_source_20261127/`. Thư mục này đang có thay đổi chưa commit. Nếu không kịp 15/12 thì đưa vào
  Limitations, không đưa vào claim.

## 5. Có thể bỏ qua khi bảo vệ

Các thư mục `audit/` sau không xuất hiện trong abstract của bài nào (đối chiếu theo abstract, chưa mở từng thư mục):
`rat_lite_*`, `rat_mini_*` (RAT đã chuyển sang `deterministic-local-assistant`), `lora_msra_*` (MSRA là future work),
`probe_*`, `base_lens_*`, `revert_logit_lens_*`, `final_layer_soften_*`, `adapter_drift_*`, `recheck_edit_*`,
`steer_vector` (chỉ có prereg), `sft_dose_response_*`, `h3_truncation_*`. Không xóa: chúng là bằng chứng của các
nhánh đã thử. Chỉ là không cần đọc chúng để hiểu hai bài.

**Quyết định còn mở:** bài NCKH có nên lấy E4–E6 (giống EACL) làm trung tâm, đưa N3 xuống thành kết quả thăm dò phụ
không? Hiện tại hai bài kể hai chuyện, nên Hội đồng và reviewer EACL sẽ thấy hai đề tài khác nhau.

## 6. Mỗi claim trong một câu, tự viết

Bản nháp do agent viết ngày 2026-12-01. Tập nói lại từng câu mà không nhìn: câu nào chưa nói lại được thì claim đó
chưa sẵn sàng để bảo vệ.

- **E4:** Fine-tune bằng trace do chính mô hình sinh thì mô hình đi theo bước bị sửa nhiều hơn khoảng 9–10 điểm so với
  trace người viết, trên GSM-Plus, ở cả hai seed.
- **E5:** Trộn càng nhiều trace người viết (0% đến 100%), tỷ lệ đi theo bước bị sửa càng giảm (khoảng 89% xuống 80%),
  nhưng không giảm đều ở từng mức.
- **E6 (post-hoc):** Mô hình học trace người viết vẫn dùng số bị sửa; nó sai vì đi lệch ở các bước sau, không phải vì bỏ
  qua bước đó.
- **N3 (chỉ dev):** Trên một lượt dev MATH, viết chương trình độc lập từ đề bắt được nhiều lỗi lập luận hơn dịch trace
  sang code (10 so với 2 trên 24 lỗi, nhãn tự động).
