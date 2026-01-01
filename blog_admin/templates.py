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
    .error {{ color:#b00020; font-size: 13px; }}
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
    <a href="/admin">Posts</a>
    <a href="/admin/materials" style="margin-left:12px;">Portfolio</a>
    <a href="/admin/taxonomies" style="margin-left:12px;">Taxonomies</a>
    <a href="/docs" style="margin-left:12px;">API Docs</a>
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
  <form method="post" action="{action}">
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

    <label style="margin-top:10px;">Content (HTML)</label>
    <textarea id="content_html" name="content_html" rows="14">{content_html}</textarea>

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

ADMIN_MATERIAL_LIST_BODY = """
<div class="topbar">
  <div>
    <h2 style="margin:0;">Portfolio materials</h2>
    <div class="muted">Manage case studies, whitepapers, and other showcase items.</div>
  </div>
  <div>
    <a href="/admin/materials/new"><button>+ New material</button></a>
  </div>
</div>

<div class="card">
  <table>
    <thead>
      <tr>
        <th style="width:40%">Title</th>
        <th>Status</th>
        <th>Published</th>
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
    <a href="/admin/materials?{prev_qs}">Prev</a> |
    <a href="/admin/materials?{next_qs}">Next</a>
  </div>
</div>
"""

ADMIN_MATERIAL_LIST_ROW = """
<tr>
  <td>
    <div><strong>{title}</strong> <span class="pill">{type}</span></div>
    <div class="muted">SEO: {seo_title}</div>
    <div>{taxonomies}</div>
  </td>
  <td class="muted">{status}</td>
  <td class="muted">{published_at}</td>
  <td class="muted">{updated_at}</td>
  <td class="actions">
    <a href="/admin/materials/edit/{slug}">Edit</a>
    <a class="danger" href="/admin/materials/delete/{slug}" onclick="return confirm('Delete this material?')">Delete</a>
  </td>
</tr>
"""

ADMIN_MATERIAL_EDIT_BODY = """
{flash}
<div class="card">
  <form method="post" action="{action}">
    <div class="row">
      <div>
        <label>Title *</label>
        <input type="text" name="title" value="{title}" required />
      </div>
      <div>
        <label>Slug *</label>
        <input type="text" name="slug" value="{slug}" placeholder="auto-from-title" required />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Type *</label>
        <select name="type">
          <option value="case_study" {type_case_selected}>Case study</option>
          <option value="solution" {type_solution_selected}>Solution</option>
        </select>
      </div>
      <div>
        <label>Status *</label>
        <select name="status" required>
          {status_options}
        </select>
      </div>
      <div>
        <label>Published at (ISO 8601)</label>
        <input type="text" name="published_at" value="{published_at}" placeholder="YYYY-MM-DDTHH:MM:SS+00:00" />
        <div class="muted">Controls when the material is visible.</div>
      </div>
    </div>

    <div class="row">
      <div>
        <label>Excerpt *</label>
        <textarea name="excerpt" rows="3" required>{excerpt}</textarea>
      </div>
      <div>
        <label>Cover image URL</label>
        <input type="text" name="cover_image" value="{cover_image}" placeholder="https://..." />
        <label>Cover alt text</label>
        <input type="text" name="cover_alt" value="{cover_alt}" placeholder="Alt text required if image set" />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Industries</label>
        <input type="text" name="industries" value="{industries}" placeholder="fintech, retail" />
      </div>
      <div>
        <label>Solutions</label>
        <input type="text" name="solutions" value="{solutions}" placeholder="data-engineering" />
      </div>
    </div>

    <div class="row">
      <div>
        <label>Technologies</label>
        <input type="text" name="technologies" value="{technologies}" placeholder="python, spark" />
      </div>
      <div>
        <label>Services</label>
        <input type="text" name="services" value="{services}" placeholder="consulting" />
      </div>
    </div>

    <label style="margin-top:10px;">Content (HTML)</label>
    <textarea id="material_content_html" name="content_html" rows="14">{content_html}</textarea>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>SEO title *</label>
        <input type="text" name="meta_title" value="{meta_title}" required />
      </div>
      <div>
        <label>SEO description *</label>
        <input type="text" name="meta_description" value="{meta_description}" required />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Canonical URL</label>
        <input type="text" name="canonical" value="{canonical}" />
      </div>
      <div>
        <label>OG image URL</label>
        <input type="text" name="og_image" value="{og_image}" />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Results (JSON)</label>
        <textarea name="results" rows="3" placeholder='[{"label":"ROI","value":120,"unit":"%"}]'>{results}</textarea>
      </div>
      <div>
        <label>Client name</label>
        <input type="text" name="client_name" value="{client_name}" />
        <label>Project duration</label>
        <input type="text" name="project_duration" value="{project_duration}" />
        <label>Team size</label>
        <input type="number" name="team_size" value="{team_size}" />
        <label><input type="checkbox" name="client_hidden" {client_hidden_checked}/> Hide client</label>
      </div>
    </div>

    <div style="display:flex; gap:10px; margin-top: 12px; flex-wrap:wrap;">
      <button type="submit">Save</button>
      <a href="/admin/materials"><button type="button" class="secondary">Back</button></a>
    </div>

    <div class="muted" style="margin-top:10px;">
      Created: {created_at_display} • Updated: {updated_at}
    </div>
  </form>
</div>
"""

ADMIN_TAXONOMY_LIST_BODY = """
<div class="topbar">
  <div>
    <h2 style="margin:0;">Taxonomies</h2>
    <div class="muted">Organize materials with reusable categories.</div>
  </div>
  <div>
    <a href="/admin/taxonomies/new"><button>+ New taxonomy</button></a>
  </div>
</div>

<div class="card">
  <table>
    <thead>
      <tr>
        <th style="width:40%">Name</th>
        <th>Status</th>
        <th>Updated</th>
        <th style="width:18%">Actions</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>
</div>
"""

ADMIN_TAXONOMY_LIST_ROW = """
<tr>
  <td>
    <div><strong>{name}</strong></div>
    <div class="muted">{slug}</div>
    <div class="muted">SEO: {seo_title}</div>
  </td>
  <td class="muted">{status}</td>
  <td class="muted">{updated_at}</td>
  <td class="actions">
    <a href="/admin/taxonomies/edit/{slug}">Edit</a>
    <a class="danger" href="/admin/taxonomies/delete/{slug}" onclick="return confirm('Delete this taxonomy?')">Delete</a>
  </td>
</tr>
"""

ADMIN_TAXONOMY_EDIT_BODY = """
{flash}
<div class="card">
  <form method="post" action="{action}">
    <div class="row">
      <div>
        <label>Type *</label>
        <select name="type">
          <option value="industry" {type_industry_selected}>Industry</option>
          <option value="solution" {type_solution_selected}>Solution</option>
          <option value="technology" {type_technology_selected}>Technology</option>
          <option value="service" {type_service_selected}>Service</option>
        </select>
      </div>
      <div>
        <label>Sort order</label>
        <input type="number" name="sort_order" value="{sort_order}" />
      </div>
      <div style="align-self:flex-end;">
        <label><input type="checkbox" name="is_active" {is_active_checked}/> Active</label>
      </div>
    </div>

    <div class="row">
      <div>
        <label>Name *</label>
        <input type="text" name="name" value="{name}" required />
      </div>
      <div>
        <label>Slug *</label>
        <input type="text" name="slug" value="{slug}" required />
      </div>
    </div>

    <label style="margin-top:10px;">Description *</label>
    <textarea name="description" rows="4" required>{description}</textarea>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>SEO title *</label>
        <input type="text" name="seo_title" value="{seo_title}" required />
      </div>
      <div>
        <label>SEO description *</label>
        <input type="text" name="seo_description" value="{seo_description}" required />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>SEO H1</label>
        <input type="text" name="seo_h1" value="{seo_h1}" />
      </div>
      <div>
        <label>Canonical URL</label>
        <input type="text" name="canonical" value="{canonical}" />
      </div>
    </div>

    <div class="row" style="margin-top:10px;">
      <div>
        <label>Status *</label>
        <select name="status" required>
          {status_options}
        </select>
      </div>
    </div>

    <div style="display:flex; gap:10px; margin-top: 12px; flex-wrap:wrap;">
      <button type="submit">Save</button>
      <a href="/admin/taxonomies"><button type="button" class="secondary">Back</button></a>
    </div>

    <div class="muted" style="margin-top:10px;">
      Updated: {updated_at}
    </div>
  </form>
</div>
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
    "POST_VIEW_BODY",
    "TINYMCE_HEAD",
]
