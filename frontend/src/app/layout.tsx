import type { Metadata } from "next";
import Providers from "./providers";
import Shell from "@/components/Shell";

export const metadata: Metadata = {
  title: "AegisOps AI",
  description: "Autonomous enterprise IT and software operations",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
