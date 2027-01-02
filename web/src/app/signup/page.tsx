import type { Metadata } from "next";
import { CosmicSignupWizard } from "@/components/onboarding/cosmic-signup-wizard";
import { SignupRegionGate } from "@/components/onboarding/signup-region-gate";

export const metadata: Metadata = {
  title: "Inscription",
  description: "Créez votre compte entreprise sur la plateforme Avenqo.",
  robots: {
    index: false,
    follow: true,
  },
  alternates: {
    canonical: "/signup",
  },
};

export default function SignupPage() {
  return <SignupRegionGate><CosmicSignupWizard /></SignupRegionGate>;
}
