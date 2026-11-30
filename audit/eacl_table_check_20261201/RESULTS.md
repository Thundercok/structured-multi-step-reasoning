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

336 con số: **324 khớp, 3 lệch, 9 không có nguồn.**

### Lệch

| Chỗ trong bài | Bài ghi | Tính lại | Nguyên nhân |
| --- | --- | --- | --- |
| Mục H4, câu về chỉ số gốc: "Spearman ρ = −1.0, p = 0.00074" | p = 0,00074 | p = 1,4e−24 (scipy) | 0,00074 là p của OLS chỉ số gốc (0,000739), không phải của Spearman. Với 5 điểm và ρ = −1, p chính xác hai phía theo hoán vị là 2/120 ≈ 0,017; giá trị scipy là xấp xỉ t không dùng được khi n = 5 |
| Mục Diagnostics: "94.2%–96.8% of B1 continuations causally consume `new`" | 94,2–96,8% | 96,9–97,8% | 94,2–96,8% thật ra là (follows + derailed) / B1, tức đã bỏ các trường hợp `reverted_after_using_new` và `other` có dùng `new`. Tỷ lệ "có dùng `new`" đúng nghĩa là 96,9–97,8% |

### Không có nguồn

Không script hay file kết quả nào đã commit sinh ra các số sau. Có thể đúng, nhưng chưa truy được:

- Bảng OLS, dòng "Post-hoc: `originally_correct` (B1)": b = −0,452, SE = 0,189, t = −2,40, p = 0,0475.
- Cặp 0% với 100% trên câu vốn đúng: seed 0 là 90,4% với 80,8% (p = 0,0018); seed 1 là 91,5% với 86,0% (p = 0,0391).
- "57/85" câu bị cắt cụt rơi vào vòng lặp ở 100% human.

## Không kiểm trong lượt này

Các số trong phần Related Work và Method (cỡ dữ liệu 229 dòng, 8/229 trace thiếu `Calc`), câu "8 cases at 100%"
trong Diagnostics, và hình `fig_dose_response.pdf`.
