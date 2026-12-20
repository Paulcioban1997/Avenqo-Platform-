# AVENQO international occupations

Catalog: `shared/occupations/international_occupations.json`  
Display catalog: `shared/occupations/occupation_display.json`  
Web copy: `web/src/lib/workspace/occupation-display.generated.json`  
UI source: `web/src/lib/workspace/company-responsibilities.ts`

Stored invitation titles remain FR or EN so existing permission matching continues to work. Display titles follow the employee interface language across the 44 canonical locales.

Evidence: `cd web && npx vitest run tests/occupation-display.test.ts`
