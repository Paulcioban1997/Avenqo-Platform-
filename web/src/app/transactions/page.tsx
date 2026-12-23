import { AppShell } from "@/components/shell/app-shell";
import { TransactionsReceiptsWorkspace } from "@/components/transactions/transactions-receipts-workspace";

export default function TransactionsPage() {
  return (
    <AppShell>
      <TransactionsReceiptsWorkspace />
    </AppShell>
  );
}
