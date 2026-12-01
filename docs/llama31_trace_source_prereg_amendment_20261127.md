# Bản bổ sung tiền đăng ký H5 (2026-11-28): Đổi checkpoint thực thi sang bản mở `allenai/Llama-3.1-Tulu-3-8B` (`fp16`, `2×T4`)

> **Trạng thái & mốc thời gian trung thực:**
> - Bản tiền đăng ký gốc `docs/llama31_trace_source_prereg.md` đã được `git commit` và `push` lên `main` trước khi chạy bất kỳ phiên Kaggle nào.
> - Bản bổ sung đổi checkpoint này được soạn cục bộ và đóng gói kèm vào `dist/kaggle_llama31_h5_bundle.zip` ngày **2026-11-28** trước khi sinh dữ liệu từ `allenai/Llama-3.1-Tulu-3-8B` (sau khi `meta-llama/Llama-3.1-8B-Instruct` báo `403 GatedRepoError` ở `config.json`, 0 câu được sinh), nhưng **chưa được `git commit` lên `main` trước lúc chạy** và chỉ được ghi nhận vào git sau khi phiên Kaggle hoàn tất.
> **Bản gốc được bổ sung:** `docs/llama31_trace_source_prereg.md` (commit `cde0bc75`).

## 1. Lý do bổ sung (thuần túy quyền truy cập cổng phân phối, 0 dữ liệu đã sinh)

Khi khởi chạy thực nghiệm H5 trên `2× NVIDIA T4` ngày 2026-11-28:
- Cổng xin quyền truy cập `metaresearch/llama-3.1` trên Kaggle Models đang bị vô hiệu hóa tạm thời (*"Access requests temporarily disabled"*).
- Tài khoản thực thi chưa nằm trong danh sách mở cổng của kho `meta-llama/Llama-3.1-8B-Instruct` trên Hugging Face (`GatedRepoError: 403 Forbidden` ngay tại `config.json`, **0 câu nào được chạy**).

Theo nguyên tắc không lách cơ chế kiểm soát truy cập bằng bản sao bên thứ ba không chính thức, đề tài chuyển sang bản trọng số mở học thuật chính thức của Viện Allen AI (**`allenai/Llama-3.1-Tulu-3-8B`**).

## 2. Nội dung thay đổi duy nhất

- **ID mô hình gốc (`DEFAULT_MODEL`):** Đổi từ `meta-llama/Llama-3.1-8B-Instruct` sang **`allenai/Llama-3.1-Tulu-3-8B`** (cùng kiến trúc `LlamaForCausalLM` 32 lớp của Llama-3.1-8B, không có chế độ `<think>` bẩm sinh, phân phối công khai không khóa cổng bởi Allen Institute for AI).
- **Kỹ thuật số học khi huấn luyện `fp16`:** Mô hình gốc giữ nguyên **`torch.float16`** trên `2× NVIDIA T4` (`device_map="auto"`); riêng các tham số LoRA khả huấn (`r = 8` ở `layers 24..31`) được giữ ở `torch.float32` trong lúc tối ưu hóa `Adam(lr = 5e-5, eps = 1e-8)` để tránh tràn dưới `0/0 = NaN` ở bước 1 do `lora_B = 0`, sau đó gộp tuyến tính chính xác về `torch.float16` khi suy luận đánh giá (`merge_and_unload().to(torch.float16)`).

## 3. Mọi thành phần giữ nguyên 100%

- Phần cứng & kiểu số thực suy luận: **`2× NVIDIA T4` (`torch.float16`, 16-bit không lượng tử hóa)**.
- Bộ lọc `keep_strict` ($K \ge 200$ cặp vết sạch tuyệt đối `1 Step = 1 Calc` và `answer_from_last_calc == True`, $\le 512$ token).
- Toàn bộ cấu hình LoRA: 8 lớp cuối (`layers 24..31`), đủ 7 ma trận chiếu tuyến tính (`q/k/v/o/gate/up/down_proj`), `r = 8`, `lora_alpha = 160` (`scale = 20.0`), `Adam(lr = 5e-5)`, `batch_size = 1`, `iters = 200`, 4 adapter `{self, human} × {seed 0, seed 1}`.
- Tập đo 500 câu đầu của `data/gsm_plus_v1/holdout_819.jsonl` (`sha256 = d079e99a...`), `batch_size = 8`, `max_new_tokens = 1024` (chấm sạch) và `512` (can thiệp).
- Toàn bộ chỉ số chính **H5** (`self` vs. `human` trên B1), phép kiểm cơ chế **H5b** (`derailed_after_using_new` vs. `bypass_or_revert`), và quy tắc đọc **Holm–Bonferroni** ($\alpha = 0{,}05$) trong `docs/llama31_trace_source_prereg.md`.

## 4. Bổ sung lần 2 (2026-11-28, sau lần chạy `2× T4` bị hỏng): chuyển sang Kaggle TPU v5e-8 (`bfloat16`)

> Mục này **thay thế** các dòng về phần cứng và kiểu số thực ở mục 2 và mục 3. Ban hành **trước khi sinh bất kỳ đầu ra nào trên tập đo GSM-Plus** (`eval_500`).

### 4.1 Những gì đã chạy trên `2× T4` (không dùng cho H5)

- `gen-self` đã chạy xong bằng `fp16`: quét 400 ứng viên, giữ 239 vết (`check.json`: `self_train_sha256 = 05043186…`, `human_train_sha256 = 93298099…`).
- `train` hỏng ngay tại `get_peft_model`, **trước bước tối ưu hóa đầu tiên**: `ImportError` do `torchao 0.10.0` cài sẵn trên Kaggle không tương thích với PEFT. Chưa có adapter nào, và **0 câu GSM-Plus nào** được sinh.
- Toàn bộ file của lần chạy này được giữ làm bằng chứng tại `audit/llama31_trace_source_20261127/partial_gen/` và **không** được đóng gói vào lần chạy TPU.

### 4.2 Nội dung thay đổi

- **Phần cứng cho mọi giai đoạn** (`gen-self`, `train`, `eval`, can thiệp): Kaggle **TPU v5e-8** (`TpuV5E8`), `torch_xla` SPMD, chia tensor theo 1 chiều trên 8 chip.
- **Kiểu số thực:** trọng số mô hình gốc ở **`torch.bfloat16`**. Tham số LoRA khả huấn giữ ở `torch.float32` trong lúc tối ưu hóa. Khi đánh giá, adapter được gộp ở `float32` trên CPU (`W + (alpha/r)·B·A`) rồi mới ép về `bfloat16`.
- **Vết `self` được sinh lại trên TPU bằng `bfloat16`.** Lý do: để "self" là đầu ra của đúng mô hình, với đúng kiểu số thực mà nó được huấn luyện và chấm điểm. Bộ ứng viên (`candidates_sha256`), bộ lọc `keep_strict` và lịch quét (400, tăng 200 mỗi lần, tối đa 2000) giữ nguyên.
- **Giải mã có hình dạng cố định** (cần để XLA không biên dịch lại đồ thị): prompt được đệm trái đến 1024 token, KV cache cố định 2048 vị trí, greedy. Khi huấn luyện, mỗi chuỗi được đệm đến 512 token và loss bỏ qua token đệm (`ignore_index = -100`). Trên một mô hình Llama nhỏ chạy CPU, test `tests/test_llama31_h5.py::test_tpu_static_greedy_and_padded_loss_match_exact_llama` cho thấy cả hai cách cho kết quả trùng với cách không đệm.

### 4.3 Khác biệt đã biết

- `bfloat16` có 8 bit mantissa (so với 11 bit của `fp16`), nên greedy có thể chọn token khác so với khi chạy trên GPU. Mọi so sánh trong H5 (`self` vs `human`, cùng seed) đều chạy trên cùng phần cứng và cùng kiểu số thực, nên khác biệt này không nghiêng về nhánh nào.
- Không so sánh trực tiếp kết quả H5 trên TPU với các kết quả MLX `bf16`/`fp16` trước đó.

### 4.4 Giữ nguyên

`batch_size = 8`, `max_new_tokens` (1024 khi chấm sạch, 512 khi can thiệp), toàn bộ cấu hình LoRA ở mục 3, tập đo 500 câu, các chỉ số H5/H5b và quy tắc đọc Holm–Bonferroni.
