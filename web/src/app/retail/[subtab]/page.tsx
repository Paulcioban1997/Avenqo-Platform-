import { redirect } from "next/navigation";

const SUBTAB_TO_EI_TAB: Record<string, string> = {
  overview: "overview",
  sales: "sales",
  products: "products",
  customers: "customers",
  inventory: "inventory",
  forecasts: "forecasts",
  anomalies: "anomalies",
  recommendations: "recommendations",
};

interface RetailSubTabPageProps {
  params: Promise<{ subtab: string }> | { subtab: string };
}

export default async function RetailSubTabPage({ params }: RetailSubTabPageProps) {
  const resolved = await params;
  const target = SUBTAB_TO_EI_TAB[resolved.subtab] ?? "overview";
  redirect(`/enterprise-intelligence?tab=${encodeURIComponent(target)}`);
}
