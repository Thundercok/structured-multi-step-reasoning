# Design: Self-consistency ở mức trạng thái cho reasoning Theory of Mind (SCCR)

- **Ngày:** 2026-12-01
- **Trạng thái:** bản thiết kế hướng đi, chờ duyệt. Chưa phải Formal Specification v0.1 (deliverable 2 trong
  [`docs/brief.md`](../../brief.md)).
- **Quan hệ với brief:** không đổi quyết định nào đã chốt. Tài liệu này chọn miền (Theory of Mind), chọn đóng góp chính
  (một phương pháp suy luận mới), và ghi lại các hướng đã bỏ cùng lý do. Thứ tự deliverable của brief giữ nguyên.
- **Tên tạm của phương pháp:** State-level Self-Consistency (SLSC). Tên tạm, chưa kiểm trùng.

## 1. Ý định và lý do

Người làm đề tài muốn **thiết kế một phương pháp suy luận mới**, đủ mới cho tạp chí Q1, làm cho câu trả lời của LLM nhất quán
hơn. Bài đo lường thuần đã được cân nhắc và bị bỏ theo lựa chọn của người làm đề tài; phần đo nhất quán được giữ làm phần
đánh giá.

Luận điểm nền (đã sửa từ trực giác ban đầu "code có trần, CoT vô hạn", vốn sai theo nghĩa đen: code là Turing-complete; CoT
đa thức bước chỉ đạt lớp P theo Merrill & Sabharwal, ICLR 2024; lợi ích của CoT tập trung ở toán và logic theo Sprague et
al., ICLR 2025):

> **Code kiểm được, nhưng chỉ trên khái niệm đã có trong schema. CoT diễn đạt được cả khái niệm ngoài schema, nhưng không
> kiểm được.** Một đánh đổi trên cùng trục schema đóng ↔ schema mở.

## 2. Phương pháp trong một đoạn

LLM dịch câu chuyện **k lần** thành k trạng thái trên một domain cố định. Các mục (sự kiện, vị từ, niềm tin) được **chuẩn hoá
và ghép** giữa k bản, rồi **bỏ phiếu ở mức từng mục**. Mức đồng thuận quyết định **nhãn nhận thức** của mục; code kiểm
invariant và suy diễn để nâng mục lên `verified`. Trạng thái được lắp **theo kiểu giao dịch**: mục ủng hộ cao vào trước, mục
gây vi phạm invariant bị loại và ghi lại. Câu hỏi **trong schema** được trả lời bằng **truy vấn tất định** trên trạng thái đã
lắp; câu hỏi **ngoài schema** do LLM trả lời có điều kiện trên trạng thái, và đáp án mang nhãn `hypothesis`.

Hệ quả mong đợi (giả thuyết cần đo): mọi câu hỏi về cùng một câu chuyện được trả lời từ **cùng một trạng thái**, nên nhất
quán giữa các câu hỏi theo cách xây dựng; các bản nhiễu cho cùng trạng thái thì cho cùng đáp án; và chỗ các lần dịch bất đồng
chỉ ra chỗ hệ có thể sai.

## 3. Prior art và định vị

Rà soát ngày 2026-12-01. PDDL-Mind đọc toàn văn một phần (trang bị cắt ở khoảng 40k/87k ký tự); các bài còn lại ở mức
abstract. Lit review phải kiểm lại tất cả.

| Công trình | Làm gì | SLSC khác ở đâu |
|---|---|---|
| PDDL-Mind (arXiv 2604.17819) | Một lần dịch (nhiệt độ 0, 3 lượt gọi LLM), domain PDDL cố định, kiểm precondition tất định; **đáp án cuối do LLM trả lời bằng CoT** trên trace đã kiểm. Tự nhận chỉ số "All" của FANToM (nhất quán giữa các câu hỏi) là "một năng lực riêng" và chỉ báo trung bình theo câu. Không kiểm độ bền trước nhiễu (theo bản tóm tắt). | k lần dịch, gộp từng mục; đáp án trong schema tính tất định; nhắm thẳng vào "All" và nhiễu |
| Structured Self-Consistency (arXiv 2602.00611) | Sample nhiều đầu ra có cấu trúc, chuẩn hoá, bỏ phiếu **chọn một** cấu trúc | Gộp **từng mục**; trạng thái gộp có thể đúng hơn mọi bản đơn lẻ; cho bất định ở mức mục |
| Li et al., NeurIPS 2024 (arXiv 2410.20936) | Gom các bản hình thức hoá tương đương bằng theorem prover, **chọn một** bản | Như trên |
| ROVER (nhận dạng tiếng nói; cần kiểm citation) | Gộp nhiều bản ASR theo từng từ | Gộp trên trạng thái có ràng buộc logic; xung đột được sửa bằng invariant, không chỉ đếm phiếu |
| AutoToM (NeurIPS 2025, arXiv 2502.15676) | Mô hình Bayes mở rộng được, độ tin do LLM ước lượng | Không dùng độ tin LLM tự báo (quyết định 4); kiểm cứng |
| PAGR (arXiv 2609.06127) | Tầng hypothesis mà LLM không tự nâng ra được (miền truy hồi) | Nhãn sinh ra từ đồng thuận giữa các lần dịch, áp cho trạng thái niềm tin |
| SymbolicToM (ACL 2023) | Đồ thị niềm tin tường minh | Không có bỏ phiếu, nhãn, hay giao dịch |

**Đóng góp được nhận:** (1) self-consistency ở mức trạng thái, với ghép mục và sửa xung đột theo invariant; (2) nhãn nhận
thức sinh từ đồng thuận thay cho độ tin LLM tự báo; (3) trả lời tất định trên trạng thái chung, cho nhất quán giữa các câu hỏi
theo cách xây dựng. Phần mới thật nằm ở **ghép mục và sửa xung đột**, không nằm ở việc "bỏ phiếu".

## 4. Các cách đã cân nhắc

| | Cách | Kết cục |
|---|---|---|
| 1 | Hybrid đề xuất → kiểm → commit nhiều lượt, CoT tạo giả thuyết, code nâng hạng ("hướng B") | Bỏ làm đóng góp chính: phần lõi trùng PDDL-Mind; nhãn kiểu tầng trùng PAGR |
| 2 | Mở rộng schema có kiểm chứng (thành phần E) | Bỏ làm đóng góp chính: AutoToM làm trong ToM, nhiều bài làm trong planning (Guan et al. 2023, LODGE, arXiv 2607.06501) |
| 3 | Bài đo lường "cấu trúc nào mua được nhất quán" | Người làm đề tài chọn không làm; giữ làm phần đánh giá |
| **4** | **SLSC** | **Chọn** (2026-12-01) |
| 5 | Trạng thái đã kiểm ràng buộc giả thuyết ngoài schema (ví dụ ý định phải tương thích với niềm tin `verified`) | Hoãn: mở rộng sau khi SLSC qua cổng thí nghiệm thử; rủi ro luật liên tầng trông như làm tay |

## 5. Phạm vi, mục tiêu, phi mục tiêu, phản mục tiêu

**Phạm vi:** Theory of Mind dạng văn bản. SCCR là đề tài riêng, không thuộc đề tài NCKH *"Thiết kế Mô hình Ngôn ngữ lớn
hướng tới khả năng suy luận nhiều bước có cấu trúc"*; LLM bị đóng băng.

**Mục tiêu**
1. Phương pháp SLSC: đặc tả, runtime nhỏ test được, chạy trên Qwen3-8B.
2. Vượt PDDL-Mind về nhất quán (chỉ số "All" của FANToM, độ bền trước nhiễu) mà không mất độ chính xác theo câu.
3. Chứng minh nhãn nhận thức mang thông tin: đáp án `verified` đúng và ổn định hơn đáp án `hypothesis`.

**Phi mục tiêu**
- Tinh chỉnh mô hình, RL trên mô hình (việc của NCKH).
- Mở rộng schema (cách 2), vòng phản hồi nhiều lượt (cách 1), ràng buộc liên tầng (cách 5) trước khi SLSC qua cổng.
- Giả định SLSC rẻ hơn: k lần dịch tốn hơn một lần; chi phí là thứ phải báo cáo.

**Phản mục tiêu**
- SLSC thắng chỉ vì tiêu nhiều token hơn (không khống chế ngân sách).
- SLSC thắng chỉ nhờ bước trả lời tất định, còn phần gộp từng mục không đóng góp gì (phải tách được bằng ablation, mục 7.4).
- Gộp từng mục không hơn bỏ phiếu chọn cả cấu trúc.
- Nhãn chỉ để trang trí.
- Ranh giới trong/ngoài schema vẽ sau khi thấy kết quả.
- Viết vào bài rằng CoT "vô hạn".

## 6. Phương pháp chi tiết (đề xuất v0, sẽ phản biện trong Formal Spec)

### 6.1 Domain và trạng thái

- Domain cố định cho ToM: vị trí vật, vị trí người, có mặt, quan sát, lời nói, niềm tin bậc 1 và bậc 2. Dùng domain của
  PDDL-Mind nếu được công bố (bản tóm tắt nhắc tên `tom_general`, chưa kiểm), nếu không thì tự viết. Lý do giữ domain cố định:
  ablation của chính PDDL-Mind cho thấy bỏ domain định nghĩa trước còn tệ hơn bỏ bước kiểm; và tập vị từ đóng là thứ làm việc
  ghép mục khả thi.
- **Thông tin dạng hội thoại (FANToM)** (đã cập nhật 2026-12-02): niềm tin trong FANToM xoay quanh cả *ai biết* (awareness) lẫn *nội dung bị cập nhật lúc vắng mặt* (false belief content). Biểu diễn phát ngôn chứa thông tin bằng bộ ba `inform(speaker, topic, value)` neo vào lượt nói $t$: `topic` chuẩn hoá thành khoá chủ đề, `value` là đoạn trích nội dung. Khi lượt sau cập nhật cùng `topic`, bộ replay chỉ ghi đè niềm tin của người đang có mặt; người vắng mặt giữ nguyên `value` cũ. Nhờ đó cả câu hỏi *Answerability / Information-Access* lẫn *BeliefQ* đều nằm trong schema.
- **Tầng bỏ phiếu và tầng suy diễn (đã chốt 2026-12-02):** SLSC bỏ phiếu ở **tầng sự kiện đầu vào** (`enter`, `exit`, `move`, `inform`, ...), KHÔNG bỏ phiếu độc lập trên tầng niềm tin $B_t$. Toàn bộ trạng thái thế giới $W_t$ và kho niềm tin $B_t$ được sinh ra bằng **deterministic replay** từ chuỗi sự kiện đã lắp, bảo đảm nhất quán nhân quả tuyệt đối. Mỗi mục mang đủ trường của quyết định 4: giá trị, trạng thái nhận thức, nguồn gốc (các lần dịch ủng hộ, đoạn trích neo), trạng thái kiểm, phiên bản.

### 6.2 Sinh k bản dịch

k lần gọi LLM, nhiệt độ lớn hơn 0 (có thể thêm biến thể prompt để đa dạng). Mỗi bản: danh sách sự kiện theo thứ tự, mỗi sự
kiện neo vào một câu và một đoạn trích của câu chuyện.

### 6.3 Chuẩn hoá và ghép mục

- **Thực thể:** ánh xạ tên/đại từ về id chuẩn bằng cách neo vào đề cập trong văn bản (cùng đoạn trích → cùng thực thể).
- **Vị từ:** domain cố định nên tên vị từ đã bị giới hạn; biến thể đồng nghĩa nằm ngoài domain bị loại ngay ở bước kiểm cú pháp.
- **Thời gian:** khoá ghép của một sự kiện là `(chỉ số câu neo, loại sự kiện, tham số chuẩn hoá)`. Neo văn bản vì thế vừa là
  bằng chứng vừa là khoá ghép.
- Đây là phần kỹ thuật chính của bài. Formal Spec phải định nghĩa khi nào hai mục "là một" và chứng minh (hoặc phác thảo) rằng
  quan hệ đó không phụ thuộc thứ tự các bản dịch.

### 6.4 Bỏ phiếu và nhãn

- Độ ủng hộ `s(m)` = số bản dịch chứa mục m, chia k. Đây là đếm, không phải xác suất (quyết định 4).
- `s ≥ τ_cao` và qua kiểm neo → `inferred`; sau đó qua kiểm invariant và suy được bằng phép toán lõi từ các mục `verified` →
  `verified`.
- `τ_thấp ≤ s < τ_cao` → `hypothesis`.
- `s < τ_thấp` → không đưa vào trạng thái, nhưng ghi vào lịch sử để truy vết.
- Ngưỡng chọn trên tập dev, cố định trước khi chạy tập test.

### 6.5 Lắp chuỗi sự kiện theo giao dịch & Deterministic Replay (đã chốt 2026-12-02)

- Lắp các sự kiện vào chuỗi tạm theo thứ tự độ ủng hộ `s(e)` giảm dần, rồi chạy **deterministic replay** theo thứ tự thời gian câu neo để kiểm precondition và invariant (một vật ở một chỗ; người vắng mặt không quan sát được; niềm tin chỉ đổi qua quan sát hoặc `inform` khi có mặt).
- **Tách rạch ròi 2 loại vi phạm precondition:**
  1. **Thiếu tiền điều kiện ngầm** (ví dụ sự kiện `5/5: exit(Bob, kitchen)` nhưng truyện chưa từng nêu `enter(Bob, kitchen)`): chèn tối thiểu tiền điều kiện còn thiếu với nhãn **`assumption`** (abductive repair), cho sự kiện chạy tiếp, và lan truyền nhãn `assumption` xuống mọi niềm tin phụ thuộc vào nó.
  2. **Mâu thuẫn trực tiếp (hard conflict)** với sự kiện có phiếu cao hơn đã commit (ví dụ `5/5` đặt vật ở `A`, `2/5` đòi `move` từ `B`): **bác bỏ sự kiện** và ghi xung đột vào lịch sử.
- Lắp xong thì commit nguyên tử (quyết định 3). Nhãn nhận thức của mỗi niềm tin trong $B_T$ được lan truyền theo nguyên tắc mắt xích yếu nhất (`min` nhãn trên chuỗi sự kiện nhân quả tạo ra niềm tin đó).
- v0 là tham lam. Phương án chính xác hơn để Formal Spec cân nhắc: chọn tập con sự kiện nhất quán có tổng độ ủng hộ lớn nhất (MaxSAT có trọng số).

### 6.6 Trả lời

- **Phân loại câu hỏi lúc chạy:** LLM dịch câu hỏi thành truy vấn trên vị từ của domain. Nếu dịch được thành truy vấn hợp lệ
  (cũng bằng k lần dịch và bỏ phiếu) thì câu hỏi là **trong schema**; nếu không thì **ngoài schema**.
- Trong schema: chạy truy vấn tất định trên trạng thái; nhãn đáp án = nhãn yếu nhất trong các mục tham gia suy diễn
  (`verified` > `inferred` > `hypothesis`).
- Ngoài schema: LLM trả lời bằng CoT, được cho trạng thái kèm nhãn; nhãn đáp án = `hypothesis`.
- Không hệ nào được từ chối trả lời.

## 7. Đánh giá

### 7.1 Cổng thí nghiệm thử (chạy trước mọi thứ khác)

- **Giả thuyết:** chỗ các lần dịch bất đồng trùng với chỗ hệ sai.
- **Phiên bản tối thiểu:** vài chục câu chuyện FANToM; Qwen3-8B dịch k = 5 lần, nhiệt độ lớn hơn 0, domain kiểu PDDL-Mind.
  Đo (a) lỗi rơi vào mục bất đồng nhiều hơn mục đồng thuận không; (b) trạng thái gộp có hơn bản dịch đơn lẻ tốt nhất và hơn
  bỏ phiếu chọn cả cấu trúc không.
- **Ngưỡng:** người làm đề tài ghi *trước khi chạy*. GO nếu (a) cho liên hệ rõ. KILL phương pháp nếu đồng thuận không dự báo
  được lỗi. Nếu (b) không hơn bỏ phiếu chọn cả cấu trúc, bỏ phần gộp từng mục và xem lại đóng góp.

### 7.2 Dữ liệu

FANToM (chủ lực, vì có chỉ số "All"), OpenToM, Hi-ToM, BigToM, phần văn bản của MMToM-QA nếu có. Bộ nhiễu của Nickel et al.
(arXiv 2602.22072) nếu công khai, nếu không thì dựng lại theo các lớp nhiễu họ mô tả; mỗi lớp phải có luật biết trước đáp án
đúng đổi hay giữ, và một mẫu được kiểm bằng tay. Không dùng ToMi làm bộ chính. Tất cả phải được lit review xác nhận về tồn
tại, giấy phép, định dạng.

### 7.3 Chỉ số

- Độ chính xác theo câu.
- **Chỉ số "All" của FANToM** (chủ lực).
- **Nhất quán mức 1:** đồng thuận đáp án qua các bản nhiễu giữ nguyên đáp án đúng; với bản nhiễu làm đổi đáp án đúng, đáp án
  có đổi theo không.
- **Nhất quán mức 2 (can thiệp):** sửa một mục trong trạng thái, kiểm đáp án có đổi đúng như luật dự đoán không.
- **Độ đáng tin của nhãn:** độ chính xác và độ dao động tách theo nhãn đáp án.
- **Chi phí:** token, lượt gọi LLM. Báo cáo cạnh mọi con số nhất quán.
- Tất cả tách theo trong / ngoài schema.

### 7.4 Baseline và ablation

**Baseline:** CoT; CoT + self-consistency khớp ngân sách token với SLSC; PDDL-Mind (dựng lại nếu không có code); PDDL-Mind +
self-consistency ở mức đáp án; AutoToM (có code: github.com/SCAI-JHU/AutoToM).

**Ablation, mỗi bậc tách một thành phần:**

| Biến thể | Tách được gì |
|---|---|
| k = 1, trả lời tất định | Lợi ích của riêng bước trả lời tất định so với PDDL-Mind (trả lời bằng CoT) |
| k bản, bỏ phiếu chọn cả cấu trúc | Đối chứng cho gộp từng mục (kiểu Structured Self-Consistency) |
| k bản, gộp từng mục, không sửa xung đột | Giá trị của lắp theo giao dịch |
| SLSC, trả lời bằng CoT thay cho truy vấn | Giá trị của trả lời tất định khi đã có gộp |
| SLSC, bỏ nhãn | Nhãn có làm gì không |
| SLSC đầy đủ | |

Mọi biến thể dựng trên cùng một pipeline gốc (cùng domain, cùng prompt dịch, cùng mô hình) để mỗi bậc khác bậc trước đúng một
thành phần.

## 8. Ràng buộc

- Bốn quyết định đã chốt của brief.
- Thứ tự deliverable: lit review → Formal Spec v0.1 → tính chất hình thức → prototype → giao thức thực nghiệm. Cổng thí
  nghiệm thử (7.1) được chạy sớm hơn prototype đầy đủ vì nó quyết định có làm tiếp hay không.
- Bắt đầu làm thật sau 2026-12-15 và sau khi `bounded-reasoning-harness` xong.

## 9. Để lại cho người làm

- k, nhiệt độ, biến thể prompt.
- Định dạng đầu ra của bản dịch (PDDL thuần, JSON, DSL nhỏ).
- Ngưỡng `τ_cao`, `τ_thấp` (chọn trên dev).
- Tham lam hay MaxSAT cho bước lắp (6.5).
- Mô hình. Đề xuất của Claude: Qwen3-8B local (MLX) cho mọi hệ, thêm một mô hình lớn qua API để kiểm kết luận có giữ khi đổi
  mô hình.

## 10. Rủi ro đã biết

- **Ghép mục không đáng tin:** nếu các bản dịch khác nhau ở cách chia sự kiện (một câu thành hai sự kiện ở bản này, một ở bản
  kia), khoá ghép theo câu neo có thể hỏng. Thí nghiệm thử phải đo tỉ lệ ghép thành công.
- **Đồng thuận sai:** cả k bản cùng dịch sai một chỗ (lỗi hệ thống của mô hình). Bỏ phiếu không bắt được loại lỗi này; bước
  kiểm invariant chỉ bắt được một phần.
- **Chi phí:** k lần dịch. So với PDDL-Mind 3 lượt gọi, SLSC tốn hơn nhiều; bài phải cho thấy phần nhất quán mua được đáng
  giá chi phí.
- **Code PDDL-Mind không có link công khai** trong phần đã đọc; dựng lại thì phải chứng minh bản dựng trung thành.
- **Mô hình nhỏ:** kết quả gốc của PDDL-Mind dùng GPT-4o; trên Qwen3-8B các hệ có thể yếu hơn.
- **Khoảng trống chưa chắc:** khẳng định chưa ai gộp từng mục trên trạng thái ToM mới dựa trên vài lượt tìm kiếm.
