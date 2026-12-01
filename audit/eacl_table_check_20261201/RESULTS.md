# Kiểm lại số liệu bài EACL từ file thô (2026-12-01)

Chạy: `bash audit/eacl_table_check_20261201/run.sh` từ gốc repo. Chỉ dùng CPU, khoảng 3 phút. Đầu ra mới nằm ở `out/`,
bảng đối chiếu ở `check.txt`.

## Tái tạo

Chạy lại mọi script phân tích trên file eval và intervention thô cho kết quả **giống hệt** mọi file kết quả đã commit:
`git diff` rỗng trên các file ghi đè tại chỗ (GSM-Plus 500 và 819, trace source seed 0, trace dose `results.json` và
`decomposition.json`, `posthoc_base.json`), và so sánh sâu cho kết quả giống hệt với `results_primary.json`,
`results.json` của test niêm phong và `results.json` của trace source seed 1.

## Đối chiếu với `docs/paper/eacl2027_srw/main.tex`

So khớp chính xác ở số chữ số bài in ra, làm tròn half-up, không cho lệch chữ số cuối.

338 con số: **333 khớp, 5 lệch, 0 không có nguồn.** (Lần kiểm đầu là 336 số với 9 số không có nguồn; cặp "90.4 / 80.8" nay được tách thành hai số nên tổng tăng thêm 2.)

### Lệch

| Chỗ trong bài | Bài ghi | Tính lại | Nguyên nhân |
| --- | --- | --- | --- |
| Mục H4, câu về chỉ số gốc: "Spearman ρ = −1.0, p = 0.00074" | p = 0,00074 | p = 1,4e−24 (scipy) | 0,00074 là p của OLS chỉ số gốc (0,000739), không phải của Spearman. Với 5 điểm và ρ = −1, p chính xác hai phía theo hoán vị là 2/120 ≈ 0,017; giá trị scipy là xấp xỉ t không dùng được khi n = 5 |
| Mục Diagnostics: "94.2%–96.8% of B1 continuations causally consume `new`" | 94,2–96,8% | 96,9–97,8% | 94,2–96,8% thật ra là (follows + derailed) / B1, tức đã bỏ các trường hợp `reverted_after_using_new` và `other` có dùng `new`. Tỷ lệ "có dùng `new`" đúng nghĩa là 96,9–97,8% |

### Số chưa có script (đã viết `unsourced.py`)

Bản kiểm đầu tiên có 9 số mà không script nào đã commit sinh ra. `unsourced.py` tính lại chúng bằng chính các hàm của
repo (`adapter_level_test`, `paired` của test niêm phong, luật vòng lặp trong `audit/lora_math_20261107/compare_math.py`)
và ghi ra `out/unsourced.json`.

**Cả ba đều là post-hoc.** Định nghĩa được chọn ngày 2026-12-01, *sau khi* đã biết số trong bài: thử vài cách đọc hợp lý
và giữ cách khớp. Việc này chứng minh số có nguồn, không chứng minh định nghĩa được chọn trước.

| Số trong bài | Định nghĩa khớp | Kết quả |
| --- | --- | --- |
| Bảng OLS, "Post-hoc: `originally_correct` (B1)": b = −0,452, SE = 0,189, t = −2,40, p = 0,0475 | OLS cấp adapter trên intervention B1 mà câu hỏi được adapter trả lời đúng trước khi sửa | **khớp** b, t, p; **lệch** SE: tính lại 0,18847, làm tròn thành 0,188 chứ không phải 0,189 |
| Cặp 0% với 100% trên câu vốn đúng: seed 0 90,4% / 80,8% (p = 0,0018); seed 1 91,5% / 86,0% (p = 0,0391) | McNemar chính xác trên câu **B1 và vốn đúng ở cả hai adapter** (n = 125 và 129) | **khớp** cả 6 số |
| "57/85" câu bị cắt cụt rơi vào vòng lặp ở 100% human | Luật vòng lặp đã commit của repo | **lệch**: 67/85 (seed 0: 23/35, seed 1: 44/50) |

Các cách đọc gần khác cho số khác hẳn, nên bài cần ghi rõ định nghĩa. Ví dụ seed 0, chỉ lọc vốn đúng: 90,7% / 78,3%,
p = 0,0001; lọc vốn đúng ở một trong hai adapter: 89,8% / 80,5%. Với số 57: chỉ dùng nửa "dòng lặp ≥ 5 lần" của luật cho
51, chỉ dùng nửa "đoạn lặp ≥ 3 lần" cho 58. Không cách nào cho 57, và tôi dừng ở đó thay vì đi tìm luật cho ra 57.
Số 57 xuất hiện lần đầu ở commit `11b3114a` cùng bản nháp bài, không kèm script.

## Kiểm thêm: Diagnostics, Limitations, Method, hình (2026-12-01)

`unsourced.py` mục 4–5 tính thêm, `check_tables.py` đối chiếu. Sau khi sửa abstract ("94%–97%" → "97%–98%", cùng lỗi
với mục Diagnostics): **367/367 khớp** (gồm cả số 10/37 thêm sau).

- "80% of the drop": tăng derailed 7,4 điểm / giảm `follows` 9,3 điểm = 79,8%. Khớp.
- "8 cases at 100% (vs. 0 at 0%)": submode `hit_expected_overstepped` = 8 và 0. Khớp.
- 8/229 trace human có đáp án không lấy từ `Calc` cuối, 0/229 self, McNemar p = 0,0078; theo tỷ lệ 0/1/3/3/8; dòng có
  `Step` thiếu `Calc`: 28 với 8. Đều khớp. Script gốc chỉ nằm trong scratch, nay đã có trong repo.
- 229 dòng, 0 sai format, 0 dòng > 512 token, trung bình 209,4 với 210,2 token: khớp `audit/trace_source_20261117/check.json`.
- Hình `fig_dose_response.pdf`: `make_figures.py` chỉ đọc `results.json` và `decomposition.json`, hai file đã tái tạo
  chính xác, và đúng các trường mà bảng dùng. Chưa xem ảnh bằng mắt.

### Cần sinh viên quyết định: câu "0/37"

Bài viết: "0/37 `other` continuations at 100% human omit `Calc:`", dùng để nói confound 8/229 không lộ ra lúc test.
Đúng theo nghĩa đen: 0/37 continuation không có dòng `Calc:` nào. Nhưng đo **đúng thước đo của confound** (đáp án
không lấy từ `Calc` cuối) thì là **10/37**. Tức là dạng lỗi mà 8 dòng huấn luyện dạy lại có xuất hiện ở 27% continuation
`other`. Câu hiện tại làm confound có vẻ nhẹ hơn thực tế. Sinh viên chọn ghi cả hai số: bài nay viết 0/37 không có `Calc:` nào, nhưng 10/37 có đáp án không lấy từ `Calc` cuối.

## Sau khi sửa bài (2026-12-01)

Đã sửa `main.tex` theo các chỗ lệch trên: SE 0,189 → 0,188; "57/85" → "67/85"; 94,2–96,8% → 96,9–97,8%; p của
Spearman 0,00074 → p hoán vị chính xác 0,017; câu về câu vốn đúng nay ghi rõ định nghĩa và n = 125, 129. `check_tables.py`
đã đổi số "bài ghi" theo bản mới và tính p hoán vị chính xác. Kết quả: **338/338 khớp.**
