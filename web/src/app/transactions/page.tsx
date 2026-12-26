import { redirect } from "next/navigation";

export default function TransactionsPage() {
  redirect("/accounting?tab=sales");
}
