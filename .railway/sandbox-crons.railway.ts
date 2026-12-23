// Infrastructure as Code for the two Railway SANDBOX cron services only.
//
// Deliberately NOT named railway.ts: the CLI auto-discovers `.railway/railway.ts` (a whole-project
// file that declares no cron). This file is only used explicitly, after the cutover described in
// docs/railway-iac-migration-plan.md:
//
//   railway config plan  --file .railway/sandbox-crons.railway.ts
//   railway config apply --file .railway/sandbox-crons.railway.ts
//
// Railway never reads `.railway/` during a deploy, and `railway config plan` refuses a service
// whose "Railway Config File" path is still set. Until cutover, backend/railway.*.json stays
// authoritative: keep those JSON files until after cutover and one successful redeploy.
//
// Scope guards:
// - named partial: omitting the API, databases or any other resource never deletes them;
// - variables are unmanaged: secrets and URLs stay in Railway, nothing is read or written;
// - the program throws outside the Sandbox project/environment, so it cannot be planned or
//   applied against another environment by mistake.
import { defineRailway, github, project, service } from "railway/iac";

export const partial = "avenqo-sandbox-crons";

const SANDBOX_PROJECT_ID = "062bbe91-68e7-4e79-8de7-cffeb8a5f5cd";
const SANDBOX_ENVIRONMENT_ID = "e5adc24d-23b9-4275-84de-91a7801649b8";
const REPOSITORY = "Paulcioban1997/Avenqo-Platform-";
const BRANCH = "integration/avenqo-sandbox-latest-20261113";

export default defineRailway((ctx) => {
  if (ctx.projectId !== SANDBOX_PROJECT_ID || ctx.environmentId !== SANDBOX_ENVIRONMENT_ID) {
    throw new Error(
      "This configuration manages the AVENQO Sandbox crons only. Link the Sandbox environment (railway link) and retry.",
    );
  }

  const connectorAiCron = service("avenqo-connector-ai-cron", {
    source: github(REPOSITORY, { branch: BRANCH }),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "backend/Dockerfile.connector-ai-cron",
      watchPatterns: [
        "backend/Dockerfile.connector-ai-cron",
        "backend/railway.connector-ai-cron.json",
        "backend/app/services/connector_ai_cron_trigger.py",
        "backend/app/services/scheduler_http.py",
        "backend/app/services/**",
        "scripts/**",
      ],
    },
    deploy: {
      startCommand: "python -m backend.app.services.connector_ai_cron_trigger",
      cronSchedule: "*/5 * * * *",
      restartPolicyType: "NEVER",
    },
  });

  const commerceReconciliationCron = service("avenqo-commerce-reconciliation-cron", {
    source: github(REPOSITORY, { branch: BRANCH }),
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "backend/Dockerfile.commerce-cron",
      watchPatterns: [
        "backend/Dockerfile.commerce-cron",
        "backend/railway.commerce-cron.json",
        "backend/app/services/commerce_reconciliation_cron_trigger.py",
        "backend/app/services/scheduler_http.py",
        "backend/app/services/**",
        "scripts/**",
      ],
    },
    deploy: {
      startCommand: "python -m backend.app.services.commerce_reconciliation_cron_trigger",
      cronSchedule: "*/15 * * * *",
      restartPolicyType: "NEVER",
    },
  });

  return project("avenqo-sandbox", {
    variables: { managed: false },
    resources: [connectorAiCron, commerceReconciliationCron],
  });
});
