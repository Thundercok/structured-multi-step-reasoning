# Đăng ký trước: vector "CF trừ Plain" có đưa mức bám bước của Plain trở lại không (bản nháp)

Ghi ngày 2026-11-19. Bản nháp, chưa commit. Chưa chạy `extract` hay `run`. **Người làm đề tài chưa chấp nhận quy tắc
đọc nào**; chỗ để `[ ]` là quyết định của người làm đề tài, trợ lý không điền. Mã: `structured_llm/steer.py`,
`tests/test_steer.py`. Mục Backlog trong [research_plan.md](research_plan.md) ghi hướng này; khảo sát tính mới ở đó
cho thấy chỗ còn trống hẹp.

## Câu hỏi

Trên bộ test niêm phong, trong 671 câu cả hai đều có kế hoạch can thiệp, CF `follows` 544 (81,1%) còn Plain 512
(76,3%) ([RESULTS](../audit/gsm8k_sealed_test_20261111/RESULTS.md)). Bộ đó đã dùng xong, chỉ chẩn đoán và chỉnh trên
dev. Câu hỏi: **phần chênh giữa CF và Plain có nằm trên một hướng tuyến tính không?** Nếu có, cộng vector
(trạng thái ẩn CF trừ Plain) vào Plain sẽ đưa `follows` của Plain về gần CF, còn một hướng ngẫu nhiên cùng độ lớn
thì không.

## Đã biết trước

- Đo trên dev và valid (199 câu, 114 câu có kế hoạch): CF `follows` 93, Plain 81, p = 0,0227. Là kết quả thăm dò, valid
  không còn sạch và dev đã được đọc ([CORRECTION](../audit/scaleup_eval_300_20261109/CORRECTION.md)).
- Với 114 kế hoạch, khoảng tin cậy của một tỉ lệ rộng cỡ ±8 đến 10 điểm, nên chênh nhỏ (như 4,8 điểm ở bộ niêm phong)
  sẽ không phân biệt được. Chênh 12/114 (khoảng 10,5 điểm) là mức lớn nhất mà bộ này còn có thể thấy.
- Mô hình: CF `adapters/gsm8k_cf_enriched_2000_s0`, Plain `adapters/gsm8k_enriched_2000_s0`, chế độ `tuned`, greedy.
  Kiểm lại `manifest.json` của `eval_cf` trước khi chạy.

## Thiết kế

- **Câu dùng để rút vector (`extract`):** 101 câu `split == "heldout_tail"` của
  `audit/scaleup_eval_300_20261109/data/dev_300.jsonl`. Các câu này nằm trong tập huấn luyện nên không dùng để đo
  được, nhưng rút vector thì không cần held-out. Hai mô hình đọc cùng vết của Plain, nên khác biệt đến từ weight.
- **Câu dùng để đo (`run`):** 199 câu `dev` và `valid` cùng bộ đó. Không giao với tập rút vector.
- **Không dùng bộ niêm phong, không dùng GSM-Plus holdout** cho phép đo này.
- **Vị trí lấy trung bình (`positions`):** cả dòng `Calc` bị sửa, lùi một token ở ranh giới. Chọn ngày 2026-11-19
  khi viết `positions()`, trước khi chạy gì: `[ ]` người làm đề tài chấp nhận.
- **Đối chứng:** `--control`, vector ngẫu nhiên cùng norm, 5 hạt giống (0 đến 4, chọn 2026-12-12), ghi từng hạt; mỗi hạt phải thỏa D5.
- **Điều kiện tiên quyết:** alpha 0 phải cho lại đúng `tuned_interventions.jsonl` đã lưu của Plain trên cùng câu, cùng
  `--max-tokens`. Không đọc alpha nào khác nếu bước này không khớp.

### Việc còn thiếu trong mã

`edited_prompts(run_dir)` đọc cả `tuned.jsonl`, không lọc theo `split`. Nếu giữ nguyên, `extract` và `run` dùng cùng
300 câu và vector được rút từ chính câu đem đo. Cần thêm lựa chọn lọc theo `split` (ví dụ `--splits heldout_tail` cho
`extract`, `--splits dev valid` cho `run`) và một test cho nó. `[ ]` người làm đề tài viết hoặc duyệt thay đổi này.

## Quyết định còn mở

| Mã | Câu hỏi | Lựa chọn | Chọn |
| --- | --- | --- | --- |
| D1 | Cộng vector ở đâu | (a) mọi vị trí, như mã hiện tại; (b) chỉ token của dòng bị sửa và token sinh ra; (c) chỉ token sinh đầu tiên | Chọn 2026-12-12: (b). Khi nạp prompt, cộng đúng các vị trí `positions()` đã dùng lúc rút vector; khi sinh, cộng ở mọi token sinh ra. Mã hiện tại đang làm (a), cần sửa và thêm test `[ ]` |
| D2 | Lớp | `12 18 24` như ví dụ trong mã, hoặc chọn theo `vector_norm / state_norm` rồi ghi trước | Chọn 2026-12-12: rút ở `12 18 24`; lớp chạy theo quy tắc ở D4 |
| D3 | Alpha | `0 1 4` như ví dụ trong mã, hoặc khác | Chọn 2026-12-12: alpha 0 (mốc) và 1 (khai báo); alpha 4 chỉ khám phá |
| D4 | Chọn (lớp, alpha) | (a) khai báo trước đúng một cặp; (b) quét hết và hiệu chỉnh Holm cho số ô; (c) chọn trên `valid`, xác nhận trên `dev` (mỗi nửa chỉ khoảng 57 kế hoạch) | Chọn 2026-12-12: lai. Chọn lớp theo `vector_norm / state_norm` từ `extract` (không dùng kết quả `follows`), rồi khai báo đúng một lớp và alpha 1. Alpha 4 chỉ là khám phá. Quy tắc chọn lớp (chọn 2026-12-12, trước khi chạy `extract`): trong `12 18 24`, lấy lớp có `vector_norm / state_norm` gần 0,5 nhất; hòa thì lấy lớp nhỏ hơn. `[ ]` người làm đề tài xác nhận lần cuối |
| D5 | Ngưỡng "vector có tác dụng" | tăng `follows` của Plain ít nhất `[ ]` điểm so với alpha 0, và mức tăng của đối chứng ngẫu nhiên không quá `[ ]` điểm | Chọn 2026-12-12: tăng ≥ 6 điểm; mỗi hạt giống đối chứng tăng ≤ 2 điểm |
| D6 | Phép kiểm | McNemar chính xác hai phía trên các câu có kế hoạch ở mọi điều kiện, α = `[ ]` | Chọn 2026-12-12: α = 0,05, một ô đã khai báo nên không hiệu chỉnh |
| D7 | Ngưỡng tác hại | số câu Plain vốn `follows` mà bị đẩy sang `reverted` hoặc `other` tối đa `[ ]` | Chọn 2026-12-12: tối đa 3 câu |

## Quy tắc đọc (chờ chấp nhận)

- **Chỉ số:** `follows` khớp chính xác, trên các câu có kế hoạch can thiệp ở mọi điều kiện so sánh.
- **Mốc so sánh:** Plain alpha 0 (đã kiểm khớp), CF (`eval_cf`), và vector ngẫu nhiên cùng norm.
- **Đạt:** theo D5 và D6, cho đúng ô khai báo ở D4, **và** D7 không bị vượt.
- **Cách đọc nếu đạt:** hiệu ứng của LoRA phản thực lên việc bám bước có một thành phần tuyến tính ở lớp đó. Không nói
  "hướng này là cơ chế".
- **Cách đọc nếu không đạt:** không phân biệt được trên cỡ mẫu này. Với 114 kế hoạch, đây là kết luận hợp lệ, không phải
  bằng chứng chống lại giả thuyết.
- Mọi ô, lớp hay alpha khác chỉ là mô tả và ghi là khám phá.

## Chỉ số phụ (chỉ mô tả)

- Đủ bảy loại kết quả của `intervene.tally` ở từng ô, kèm số kế hoạch.
- Độ đúng của đáp án gốc (`originally_correct`) trước và sau khi cộng vector.
- `vector_norm` và `state_norm` ở từng lớp (đã in bởi `extract`).
- Thời gian ước tính `[ ]` giờ; một lệnh MLX tại một thời điểm (xem CLAUDE.md).

## Hạn chế đã biết trước

- Vector rút từ câu thuộc tập huấn luyện: hai mô hình đã thấy các câu này, nên khác biệt có thể phản ánh việc ghi nhớ
  chứ không phải hướng tổng quát. Đo trên câu không thuộc tập huấn luyện là phép kiểm đó.
- Một hạt giống cho mỗi adapter (`s0`). Không có phương sai giữa các lần huấn luyện.
- Hook chỉ chạy trên lớp đã chọn; không kết luận gì về lớp khác.
