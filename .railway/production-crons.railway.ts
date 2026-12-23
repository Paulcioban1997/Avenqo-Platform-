// Infrastructure as Code for the two Railway PRODUCTION cron services only.
//
// Mirror of `.railway/sandbox-crons.railway.ts` scoped strictly to the Production
// environment (`b9b03d41-2a67-4aab-a6f6-32939d8b81e0`) and branch `main`.
//
// Scope guards:
// - named partial: omitting the API, databases or any other resource never deletes them;
// - variables are unmanaged: secrets and URLs stay in Railway, nothing is read or written;
// - throws outside the Production project/environment to prevent cross-environment drift.
// - PLATFORM_RECONCILIATION_ENABLED remains strictly FALSE in Production.
import { defineRailway, github, project, service } from "railway/iac";

export const partial = "avenqo-production-crons";

const PRODUCTION_PROJECT_ID = "062bbe91-68e7-4e79-8de7-cffeb8a5f5cd";
const PRODUCTION_ENVIRONMENT_ID = "b9b03d41-2a67-4aab-a6f6-32939d8b81e0";
const REPOSITORY = "Paulcioban1997/Avenqo-Platform-";
const BRANCH = "main";

export default defineRailway((ctx) => {
  if (ctx.projectId !== PRODUCTION_PROJECT_ID || ctx.environmentId !== PRODUCTION_ENVIRONMENT_ID) {
    throw new Error(
      "This configuration manages the AVENQO Production crons only. Link the Production environment (railway link) and retry.",
    );
  }

  const connectorAiCron = service("avenqo-connector-ai-cron-prod", {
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

  const commerceReconciliationCron = service("avenqo-commerce-reconciliation-cron-prod", {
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

  return project("avenqo-production", {
    variables: { managed: false },
    resources: [connectorAiCron, commerceReconciliationCron],
  });
});
