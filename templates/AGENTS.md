# templates/ - Jinja2 Template Layer

**Stack:** Flask 3.1 + Jinja2 + Tailwind CSS 3 (static CSS output in `main.css`)

## OVERVIEW

9 standalone HTML pages + 5 reusable partials in `modules/`. No template inheritance chain. `base.html` is unused. Pages are self-contained `<html>` docs that share state via `{% include %}` and `global.js`.

## STRUCTURE

```
templates/
├── index.html          # Landing page (generic, not wired to search, placeholder)
├── search.html         # Main search interface: tag input, exact/NLP checkboxes, upload trigger
├── results.html        # Image grid + pagination + preview modal + multi-select toolbar
├── gallery.html        # Dual-mode: gallery listing (ingallery=false) | gallery detail (ingallery=true)
├── login.html          # Flask-WTF login form, flash messages, dark mode toggle
├── admin.html          # Liked images display + admin-only user CRUD
├── 404.html            # Error page with bounce animation
├── base.html           # ORPHANED, not extended by any template
└── modules/
    ├── navBar.html         # Nav with search bar, upload, exact/NLP toggles, dark mode, logout
    ├── imageCard.html      # Image card: thumbnail + tags + like + more menu + tag CRUD
    ├── moreMenu.html       # Image context menu: like, delete, add-to-gallery, set-cover, remove
    ├── galleryMoreMenu.html# Gallery context menu: rename, delete (hidden for protected galleries)
    └── toast.html          # Toast + prompt overlay HTML structure (JS-driven)
```

## WHERE TO LOOK

| Task | Template | Notes |
|------|----------|-------|
| Add search UI | `search.html` | Form posts to `/search/` with `tags`, `exact_match`, `nlp_match` |
| Add image card feature | `modules/imageCard.html` | Context: `image`, `gallery_name` from parent |
| Add pagination | `results.html`, `gallery.html` | Duplicated logic, uses `search_endpoint`/`into_gallery` |
| Change nav links | `modules/navBar.html` | Included by results/gallery/admin |
| Add context menu action | `modules/moreMenu.html` | Receives `id`, `like`, `gallery_name` via `{% with %}` |
| Change toast/prompt UI | `modules/toast.html` | Structure only, logic in `global.js` |
| Add gallery CRUD | `gallery.html` + `modules/galleryMoreMenu.html` | Protected galleries enforced server-side |
| Add admin features | `admin.html` | Conditionally shows user list for `Username == 'admin'` |

## CONVENTIONS

- **No template inheritance**: every page is `<!DOCTYPE html>` with `{% include './modules/...' %}` for reuse. `base.html` is dead code.
- **Dark mode**: `<html {% if darkmode %}class="dark"{% endif %}>` + inline `toggleDarkMode()` fetching `/toggle_darkmode` POST.
- **JS integration**: `global.js` provides toast, prompt, confirm, like, multi-select, tag/gallery CRUD. `search.html` has its own inline `showToast()` duplicate.
- **Variable passing to partials**: `imageCard.html` receives `gallery_name` via `{% with %}`; `moreMenu.html` receives `id`, `like`, `gallery_name`.
- **CSS loading**: Most templates link `../static/css/main.css` (relative path, not `url_for`).
- **Image grid**: `static/css/image-grid.css` defines `.image-grid`（按可用宽度自适应列数）和 `.image-card`（填满列宽、2:1 比例）；卡片根节点保持 `overflow` 可见，左右圆角由 `.image-card-image` / `.image-card-tags` 提供，避免裁切上下文菜单。
- **Pagination**: Shared pattern: `current_page`, `total_pages`, `start_page`, `end_page`, `total_count`. `search_endpoint` is dynamic (`'search'` or `'into_gallery'`).
- **Gallery dual-mode**: `gallery.html` switches between listing and detail via the `ingallery` boolean flag.
- **Protected galleries**: Names "所有图片", "未归类", "上传图片" enforced server-side; `galleryMoreMenu.html` checks `is_special` to hide rename/delete.

## ANTI-PATTERNS

- `base.html` is orphaned, all pages are standalone with duplicated `<head>` boilerplate
- Inline `showToast()` in `search.html` duplicates `global.js` version, two implementations
- Pagination and modal preview (zoom + pan) logic copy-pasted across results, gallery, and admin
- Hardcoded `../static/css/main.css` paths instead of `url_for('static', ...)` in most templates
- `index.html` is a generic placeholder page unrelated to PicSearcher functionality
- CSS `<style>` blocks duplicated in every template; `search.html` posts checkbox forms but JS cancels submission with `preventDefault()`
