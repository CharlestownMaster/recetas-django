## 2. Frontend Django + CLI — `ProyectoRecetasDjango/README.md`

```markdown
# Recetario Familiar (Django Client)

Frontend web en **Django** desacoplado de `RecetasAPI`, con estética editorial **Christmas / Gingerbread** (`#e7cfa9`, `#b62b2b`, `#234d3b`, `#d4a24c`) centralizada en `styles.css`, consumo de JWT en sesión y script CLI de importación.

## Integración con RecetasAPI

- El cliente `RecetasAPI` guarda el header `Authorization: Bearer <token>` en `self.session.headers` al instanciarse con `access_token`.
- El helper `_get_api_or_login(request)` lee el token desde `request.session` (clave `SESSION_TOKEN_KEY`) y redirige al login si falta.
- **No fijar `Content-Type: application/json` en `self.session.headers`** si se reutiliza la sesión para `import_recipes_from_excel`, ya que `multipart/form-data` necesita su propio `boundary`.
- Ante `401` / `APIAuthError`, se limpia la sesión y se solicita reautenticación.