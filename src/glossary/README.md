# glossary

Owner: bảng thuật ngữ cho người mới (bước 3, `docs/plans/glossary-step3.md`): định nghĩa một câu
bằng tiếng Việt thông thường, ví dụ đời thường, vì sao quan trọng, cấp độ (cơ bản / chuyên sâu).

**Boundary:** dữ liệu thuật ngữ viết tay, tra cứu, phát hiện thuật ngữ trong văn bản, đề xuất của
AI chờ duyệt, cấp độ giải thích của chủ dự án. Không gọi AI (agent đề xuất ở `ai/agents`, PR 3B),
không chứa luật thesis/watchlist/portfolio.

**Contract `glossary-independent`:** chỉ import `src.platform` (db, logging; không `bootstrap`)
và `src.stats.language` (bộ lọc câu chữ). api/bot gọi `service.GlossaryService`, không import
`repository` / `models`.

| Module | Vai trò |
|---|---|
| `terms.py` | `Term`, `TermMatch`, `GlossaryIndex` (tra cứu không phân biệt hoa/thường và dấu; tìm thuật ngữ trong văn bản: dài nhất trước, theo ranh giới từ, giữ dấu) |
| `terms_vi.py` | `SEED_TERMS`: bộ thuật ngữ viết tay (`source="seed"`), chủ dự án sửa trực tiếp |
| `models.py` | `glossary_suggestions` (đề xuất AI: pending / approved / rejected), `user_settings` (`explain_level`) — migration `0017_glossary` |
| `repository.py` | Truy cập DB, chỉ `service` dùng |
| `service.py` | `GlossaryService`: `get`, `list_terms`, `find_terms`, `add_pending`, `list_suggestions`, `approve`, `reject`, `get_level`, `set_level` |

Luật:

- Định nghĩa đúng một câu, qua `stats.language.check_plain_language`; không dự báo, không khuyên
  mua/bán. Thuật ngữ hiển thị theo `docs/glossary.md`.
- Đề xuất AI luôn lưu `pending`; chỉ chủ dự án duyệt qua API. Đề xuất đã duyệt hiện như thuật ngữ
  với `ai_explained=True` (nhãn “AI giải thích”). Trùng key / term / alias của seed bị từ chối.
- Cấp độ mặc định `co_ban`.
- Thêm thuật ngữ vào `docs/glossary.md` thì thêm vào `terms_vi.py` trong cùng PR
  (`tests/glossary/test_terms_coverage.py` kiểm tra).
