# AVENQO workforce intelligence

## Current model

- Invitations use `COMPANY_RESPONSIBILITIES` and store a French or English job title.
- Permission presets match those stored titles (`grants_for_responsibility`).
- Hierarchy remains role-based (`admin`, `manager`, `analyst`, `user`, `viewer`). There is no reports-to table in this SHA.
- Employee interface language is stored per user in `users.ui_preferences.locale`.

## Not claimed

A full org chart, adaptive UI by occupation beyond existing permission grants, and 44-language occupation titles are not implemented. Other locales display the English occupation title.
