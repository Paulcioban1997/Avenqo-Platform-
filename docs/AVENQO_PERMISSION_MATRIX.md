# AVENQO permission matrix — Global Data and locale

| Action | Who | Gate |
|---|---|---|
| Read Global Data snapshot/export | Tenant user | `data:read` or `live:read`, active subscription |
| See CRM client/prospect/appointment markers | Tenant user | above + CRM module + `crm:clients:read` |
| Read legacy CRM company-site markers | Tenant user | CRM module + `crm:clients:read` |
| Super Admin Global Atlas | Platform operator | SaaS metadata only |
| Super Admin tenant Global Data | Denied | platform allowlist |
| Save own interface language | Authenticated user including platform operator | `/api/v1/locale-preferences` |
| Change company `preferred_language` | Existing company endpoint | unchanged; picker no longer writes it |

Transversal spaces Global / Live / Historical / Enterprise Intelligence are not registry modules and do not consume module quota. The previous Global Data marker API required CRM; that conflict is flagged and the new snapshot no longer requires CRM for the company site.
