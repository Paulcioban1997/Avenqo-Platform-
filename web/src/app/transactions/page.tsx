import { Suspense } from "react";
import { AppShell } from "@/components/shell/app-shell";
import { TransactionsReceiptsWorkspace } from "@/components/transactions/transactions-receipts-workspace";

export default function TransactionsPage() {
  return (
    <AppShell>
      <Suspense fallback={null}>
        <TransactionsReceiptsWorkspace />
      </Suspense>
    </AppShell>
  );
}
