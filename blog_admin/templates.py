BASE_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>{title}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: #f7f7fb; color: #111; }}
    header {{ background: #111; color: #fff; padding: 14px 18px; display:flex; align-items:center; justify-content:space-between; gap: 10px; flex-wrap:wrap; }}
    header a {{ color:#fff; text-decoration:none; font-weight:600; }}
    header .links a {{ margin-left: 12px; font-weight:500; opacity: .9; }}
    main {{ padding: 18px; max-width: 980px; margin: 0 auto; }}
    .card {{ background:#fff; border-radius:12px; padding: 14px; box-shadow: 0 1px 10px rgba(0,0,0,.06); margin-bottom: 14px; }}
    .row {{ display:flex; gap:12px; flex-wrap:wrap; }}
    .row > * {{ flex: 1; min-width: 220px; }}
    input[type="text"], textarea {{ width: 100%; padding: 10px 12px; border: 1px solid #ddd; border-radius: 10px; font-size: 14px; }}
    label {{ font-size: 12px; color:#444; display:block; margin: 6px 0 6px; }}
    button {{ background:#111; color:#fff; border:0; border-radius: 10px; padding: 10px 12px; cursor:pointer; }}
    button.secondary {{ background:#efefef; color:#111; }}
    .pill {{ display:inline-block; padding: 3px 10px; border-radius:999px; background:#efefef; font-size: 12px; margin-right:6px; }}
    .muted {{ color:#666; font-size: 12px; }}
    table {{ width:100%; border-collapse: collapse; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid #eee; vertical-align: top; }}
    th {{ text-align:left; font-size: 12px; color:#444; }}
    .actions a {{ margin-right: 10px; }}
    .danger {{ color: #b00020; }}
    .topbar {{ display:flex; gap:10px; align-items:center; justify-content:space-between; margin-bottom: 12px; flex-wrap:wrap; }}
    .topbar form {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; }}
    .flash {{ padding: 10px 12px; border-radius: 10px; background: #fff7d6; border: 1px solid #ffe08a; margin-bottom: 12px; }}
    .preview {{ border:1px solid #eee; border-radius: 12px; padding: 12px; background: #fff; }}
    .auth-card {{ max-width: 420px; margin: 40px auto; padding: 24px; }}
    .auth-card h1 {{ margin: 0 0 10px; }}
    .auth-muted {{ color:#666; font-size: 13px; margin-bottom: 16px; }}
    .tabs {{ display:flex; gap:8px; padding: 10px; align-items:center; }}
    .tab {{ padding: 8px 12px; border-radius: 10px; background:#f0f0f5; color:#111; text-decoration:none; font-weight:600; }}
    .tab.active {{ background:#111; color:#fff; }}
    .gallery {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap:12px; }}
    .upload-card {{ background:#fff; border:1px solid #eee; border-radius: 12px; overflow:hidden; display:flex; flex-direction:column; box-shadow: 0 1px 6px rgba(0,0,0,.05); }}
    .upload-img {{ background:#fafafa; padding:8px; text-align:center; }}
    .upload-img img {{ max-width:100%; border-radius:10px; max-height:160px; object-fit:contain; }}
    .upload-meta {{ padding: 10px 12px 12px; display:flex; flex-direction:column; gap:8px; }}
    .upload-name {{ font-weight:700; }}
    .copy-row {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
    .copy-row input {{ flex:1; min-width: 140px; }}
    .secondary-link {{ color:#111; text-decoration:none; padding: 8px 10px; border-radius: 10px; background:#efefef; }}
  </style>
  {head_extra}
</head>
<body>
<header>
  <div>
    <a href="/admin">Mini Blog Admin</a>
    <span class="muted" style="margin-left:10px;">Disk-backed • Starlette • Single file</span>
  </div>
  <div class="links">
    <a href="/admin/uploads">Uploads</a>
    <a href="/admin/portfolio">Portfolio</a>
    <a href="/docs">API Docs</a>
    <a href="/admin/logout" style="margin-left:12px;">Logout</a>
  </div>
</header>
<main>
  {body}
</main>
</body>
</html>
"""

ADMIN_LIST_BODY = """
<div class="topbar">
  <form method="get" action="/admin">
    <input type="text" name="q" placeholder="Search titles, tags, and text..." value="{q}" />
    <input type="text" name="tags" placeholder="Tags (comma separated)" value="{tags}" />
    <button type="submit" class="secondary">Search</button>
  </form>
  <div>
    <a href="/admin/new"><button>+ New post</button></a>
  </div>
</div>

<div class="card">
  <table>
    <thead>
      <tr>
        <th style="width:38%">Title</th>
        <th>Description</th>
        <th>Slug</th>
        <th>Updated</th>
        <th style="width:18%">Actions</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>

  <div class="muted" style="margin-top:10px;">
    Page {page} of {page_count} • Total {total} •
    <a href="/admin?{prev_qs}">Prev</a> |
    <a href="/admin?{next_qs}">Next</a>
  </div>
</div>
"""

ADMIN_LOGIN_BODY = """
<div class="card auth-card">
  <h1>Welcome back</h1>
  <div class="auth-muted">Sign in to manage your posts securely.</div>
  {flash}
  <form method="post" action="/admin/login">
    <div>
      <label>Username</label>
      <input type="text" name="username" placeholder="admin" required />
    </div>
    <div style="margin-top:10px;">
      <label>Password</label>
      <input type="password" name="password" placeholder="••••••••" required />
    </div>
    <input type="hidden" name="next" value="{next}" />
    <div style="margin-top:16px; display:flex; gap:10px; align-items:center;">
      <button type="submit">Sign in</button>
      <span class="auth-muted">Uses a secure, http-only cookie.</span>
    </div>
  </form>
</div>
"""

ADMIN_LIST_ROW = """
<tr>
  <td>
    <div><strong>{title}</strong></div>
    <div>{tags}</div>
  </td>
  <td class="muted">{description}</td>
  <td class="muted">{slug}</td>
  <td class="muted">{updated_at}</td>
  <td class="actions">
    <a href="/admin/edit/{slug}">Edit</a>
    <a href="/p/{slug}" target="_blank">View</a>
    <a class="danger" href="/admin/delete/{slug}" onclick="return confirm('Delete this post?')">Delete</a>
  </td>
</tr>
"""

ADMIN_EDIT_BODY = """
{flash}
<div class="card">
  <form method="post" action="{action}" enctype="multipart/form-data">
    <div class="row">
      <div>
        <label>Title</label>
        <input type="text" name="title" value="{title}" required />
      </div>
      <div>
        <label>Slug (optional)</label>
        <input type="text" name="slug" value="{slug}" placeholder="auto-from-title" />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Description (short)</label>
        <input type="text" name="description" value="{description}" placeholder="Used in list + SEO" />
      </div>
      <div>
        <label>Tags (comma separated)</label>
        <input type="text" name="tags" value="{tags}" placeholder="news, python, travel" />
      </div>
    </div>

    <div class="row" style="align-items:flex-start;">
      <div style="flex: 1 1 0%;">
        <label style="margin-top:10px;">Content (HTML)</label>
        <textarea id="content_html" name="content_html" rows="14">{content_html}</textarea>
      </div>
      <div style="max-width:260px;">
        <label style="margin-top:10px;">Upload HTML file</label>
        <input type="file" name="content_html_file" accept=".html,text/html" />
        <div class="muted">If provided, the upload replaces the editor content on save.</div>
        {download_link}
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Published at (ISO 8601)</label>
        <input type="text" name="created_at" value="{created_at_input}" placeholder="YYYY-MM-DDTHH:MM:SS+00:00" />
        <div class="muted">Leave blank to keep the current publication date.</div>
      </div>
    </div>

    <div style="display:flex; gap:10px; margin-top: 12px; flex-wrap:wrap;">
      <button type="submit">Save</button>
      <a href="/admin"><button type="button" class="secondary">Back</button></a>
      {maybe_view}
    </div>

    <div class="muted" style="margin-top:10px;">
      Created: {created_at_display} • Updated: {updated_at}
    </div>
  </form>
</div>

<div class="card">
  <div class="muted" style="margin-bottom:8px;">Preview</div>
  <div class="preview" id="preview"></div>
</div>

<script>
  function updatePreview() {{
    const html = tinymce.get('content_html')?.getContent() || document.getElementById('content_html').value;
    document.getElementById('preview').innerHTML = html;
  }}
  setInterval(updatePreview, 700);
</script>
  """

ADMIN_UPLOADS_ROW = """
<tr>
  <td>
    <div><strong>{filename}</strong></div>
    <div class="muted">{size}</div>
  </td>
  <td>
    <a href="{url}" target="_blank">{url}</a>
  </td>
  <td class="muted">{updated_at}</td>
</tr>
"""

ADMIN_UPLOADS_GALLERY_CARD = """
<div class="upload-card">
  <div class="upload-img">
    <img src="{url}" alt="{filename}" loading="lazy" />
  </div>
  <div class="upload-meta">
    <div class="upload-name">{filename}</div>
    <div class="muted">{size} • {updated_at}</div>
    <div class="copy-row">
      <input type="text" readonly value="{url}" />
      <button type="button" class="secondary" onclick="copyUploadUrl('{url}')">Copy</button>
      <a class="secondary-link" href="{url}" target="_blank">Open</a>
    </div>
  </div>
</div>
"""

ADMIN_UPLOADS_TABS = """
<div class="card tabs">
  <a class="tab {upload_active}" href="/admin/uploads?tab=upload">Upload</a>
  <a class="tab {gallery_active}" href="/admin/uploads?tab=gallery">Gallery view</a>
</div>
"""

ADMIN_UPLOADS_BODY_UPLOAD = """
{tabs}
<div class="card">
  <h2 style="margin:0 0 10px;">Upload an asset</h2>
  {flash}
  <form method="post" action="/admin/uploads" enctype="multipart/form-data">
    <div class="row" style="align-items:flex-start;">
      <div>
        <label>Select image</label>
        <input type="file" name="upload" accept="image/*" required />
      </div>
      <div>
        <label>Optional label/prefix</label>
        <input type="text" name="prefix" placeholder="hero-image" />
        <div class="muted">Used when generating the stored filename.</div>
      </div>
    </div>
    <div style="margin-top:12px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
      <button type="submit">Upload</button>
      <span class="muted">Uploaded files are served from the public uploads directory.</span>
    </div>
  </form>
  <div class="muted" style="margin-top:10px;">API: POST /api/uploads (multipart/form-data with <code>upload</code> and optional <code>prefix</code>), list via GET /api/uploads. Requires admin auth.</div>
</div>

<div class="card">
  <div class="topbar" style="margin-bottom:4px;">
    <h2 style="margin:0;">Recent uploads</h2>
  </div>
  <table>
    <thead>
      <tr>
        <th style="width:36%">File</th>
        <th>URL</th>
        <th style="width:22%">Uploaded</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>
</div>
"""

ADMIN_UPLOADS_BODY_GALLERY = """
{tabs}
{flash}
<div class="card">
  <div class="topbar" style="margin-bottom:4px;">
    <h2 style="margin:0;">Uploads gallery</h2>
    <div class="muted">Click copy to grab the URL for article HTML.</div>
  </div>
  {maybe_empty}
  <div class="gallery">
    {items}
  </div>
</div>

<script>
  async function copyUploadUrl(url) {
    try {
      await navigator.clipboard.writeText(url);
      alert('URL copied: ' + url);
    } catch (err) {
      alert('Copy failed: ' + err);
    }
  }
</script>
"""

PORTFOLIO_LIST_ROW = """
<tr>
  <td>
    <div><strong>{title}</strong></div>
    <div class="muted">{industries}</div>
  </td>
  <td class="muted">{status}</td>
  <td class="muted">{publish_date}</td>
  <td class="muted">{slug}</td>
  <td class="actions">
    <a href="/admin/portfolio/{slug}">Edit</a>
    <a class="danger" href="/admin/portfolio/{slug}/delete" onclick="return confirm('Delete this material?')">Delete</a>
  </td>
</tr>
"""

PORTFOLIO_LIST_BODY = """
<div class="topbar">
  <form method="get" action="/admin/portfolio">
    <input type="text" name="industry" placeholder="Industry" value="{industry}" />
    <input type="text" name="technology" placeholder="Technology" value="{technology}" />
    <input type="text" name="solution" placeholder="Solution" value="{solution}" />
    <input type="text" name="service" placeholder="Service" value="{service}" />
    <select name="status">
      <option value="">Any status</option>
      <option value="active" {status_active}>Active</option>
      <option value="inactive" {status_inactive}>Inactive</option>
    </select>
    <button type="submit" class="secondary">Filter</button>
  </form>
  <div>
    <a href="/admin/portfolio/new"><button>+ New portfolio item</button></a>
  </div>
</div>

<div class="card">
  <table>
    <thead>
      <tr>
        <th style="width:34%">Title</th>
        <th>Status</th>
        <th>Publish date</th>
        <th>Slug</th>
        <th style="width:18%">Actions</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>

  <div class="muted" style="margin-top:10px;">
    Page {page} of {page_count} • Total {total} •
    <a href="/admin/portfolio?{prev_qs}">Prev</a> |
    <a href="/admin/portfolio?{next_qs}">Next</a>
  </div>
</div>
"""

PORTFOLIO_EDIT_BODY = """
{flash}
<div class="card">
  <form method="post" action="{action}" enctype="multipart/form-data">
    <div class="row">
      <div>
        <label>Title</label>
        <input type="text" name="title" value="{title}" required />
      </div>
      <div>
        <label>SEO Slug (URL)</label>
        <input type="text" name="slug" value="{slug}" placeholder="portfolio-item" />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Description</label>
        <textarea name="description" rows="3">{description}</textarea>
      </div>
      <div>
        <label>Status</label>
        <select name="status">
          <option value="active" {status_active}>Active</option>
          <option value="inactive" {status_inactive}>Inactive</option>
        </select>
        <label style="margin-top:10px;">Publish date (ISO 8601)</label>
        <input type="text" name="publish_date" value="{publish_date}" placeholder="YYYY-MM-DDTHH:MM:SS+00:00" />
      </div>
    </div>

    <div class="row" style="align-items:flex-start;">
      <div style="flex: 1 1 0%;">
        <label style="margin-top:10px;">Content (HTML)</label>
        <textarea id="content_html" name="content_html" rows="14">{content_html}</textarea>
      </div>
      <div style="max-width:260px;">
        <label style="margin-top:10px;">Upload HTML file</label>
        <input type="file" name="content_html_file" accept=".html,text/html" />
        <div class="muted">If provided, the upload replaces the editor content on save.</div>
        {download_link}
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Industries (comma separated)</label>
        <input type="text" name="industries" value="{industries}" />
        <label style="margin-top:10px;">Technologies (comma separated)</label>
        <input type="text" name="technologies" value="{technologies}" />
      </div>
      <div>
        <label>Solutions (comma separated)</label>
        <input type="text" name="solutions" value="{solutions}" />
        <label style="margin-top:10px;">Services (comma separated)</label>
        <input type="text" name="services" value="{services}" />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Primary image</label>
        <input type="file" name="image" accept="image/*" />
        <div class="muted">Current: {image_current}</div>
        <input type="text" name="image_alt" value="{image_alt}" placeholder="Image ALT text" />
      </div>
      <div>
        <label>SEO image (Open Graph)</label>
        <input type="file" name="seo_image" accept="image/*" />
        <div class="muted">Current: {seo_image_current}</div>
        <input type="text" name="seo_image_alt" value="{seo_image_alt}" placeholder="SEO image ALT text" />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>SEO title</label>
        <input type="text" name="seo_title" value="{seo_title}" />
        <label style="margin-top:10px;">SEO description</label>
        <textarea name="seo_description" rows="3">{seo_description}</textarea>
      </div>
      <div>
        <label>SEO keywords</label>
        <input type="text" name="seo_keywords" value="{seo_keywords}" placeholder="keyword1, keyword2" />
        <label style="margin-top:10px;">Canonical SEO slug</label>
        <input type="text" name="seo_slug" value="{seo_slug}" placeholder="slug-for-open-graph" />
      </div>
    </div>

    <div style="display:flex; gap:10px; margin-top: 12px; flex-wrap:wrap;">
      <button type="submit">Save</button>
      <a href="/admin/portfolio"><button type="button" class="secondary">Back</button></a>
    </div>

    <div class="muted" style="margin-top:10px;">
      Created: {created_at_display} • Updated: {updated_at}
    </div>
  </form>
</div>

<div class="card">
  <div class="muted" style="margin-bottom:8px;">Preview</div>
  <div class="preview" id="preview"></div>
</div>

<script>
  function updatePreview() {{
    const html = tinymce.get('content_html')?.getContent() || document.getElementById('content_html').value;
    document.getElementById('preview').innerHTML = html;
  }}
  setInterval(updatePreview, 700);
</script>
"""

POST_VIEW_BODY = """
<div class="card">
  <div class="muted">{created_at} • tags: {tags}</div>
  <h1 style="margin-top:8px;">{title}</h1>
  <p class="muted" style="font-size: 14px; margin-top: 6px;">{description}</p>
  <div>{content_html}</div>
</div>
"""

TINYMCE_HEAD = """
<script src="https://cdn.jsdelivr.net/npm/tinymce@6/tinymce.min.js" referrerpolicy="origin"></script>
<script>
  tinymce.init({
    selector: '#content_html',
    height: 420,
    menubar: false,
    plugins: 'link lists code table autoresize',
    toolbar: 'undo redo | blocks | bold italic underline | bullist numlist | link table | code',
    content_style: 'body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; font-size: 14px; }'
  });
</script>
"""

__all__ = [
    "BASE_HTML",
    "ADMIN_LOGIN_BODY",
    "ADMIN_LIST_BODY",
    "ADMIN_LIST_ROW",
    "ADMIN_EDIT_BODY",
    "ADMIN_UPLOADS_BODY_UPLOAD",
    "ADMIN_UPLOADS_BODY_GALLERY",
    "ADMIN_UPLOADS_ROW",
    "ADMIN_UPLOADS_GALLERY_CARD",
    "ADMIN_UPLOADS_TABS",
    "POST_VIEW_BODY",
    "TINYMCE_HEAD",
]
