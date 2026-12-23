# AVENQO workforce intelligence

## Current model

- Invitations use `COMPANY_RESPONSIBILITIES` and store a French or English job title.
- Permission presets match those stored titles (`grants_for_responsibility`).
- Hierarchy stores `company_memberships.reports_to_user_id`. Assignment is tenant-scoped and rejects cycles.
- Employee center `/employees` shows the reports-to name or “Non assigné”.
- Employee interface language is stored per user in `users.ui_preferences.locale`.
- Display titles use `shared/occupations/occupation_display.json` for the 44 canonical locales.

## Evidence

- `pytest tests/backend/test_workforce_reports_to.py`
- Local `/employees` for V3 Local Co shows `Relève de: Non assigné` for the owner.
- Spanish `/employees?lang=es` shows `Equipo y responsabilidades` and `Ninguna fuente activa`. Screenshot: `/opt/cursor/artifacts/avenqo-v3-ui/17-employees-es.png`.

## Not claimed

A full org-chart canvas is not a separate product surface. Adaptive UI still follows existing permission grants derived from stored FR/EN titles.
