import type { Metadata } from "next";
import "./globals.css";
import { TopNav } from "@/components/layout/TopNav";
import { ShortlistProvider } from "@/components/shortlist/ShortlistProvider";
import { BRAND_DESCRIPTION, BRAND_NAME } from "@/lib/brand";

export const metadata: Metadata = {
  title: {
    default: `${BRAND_NAME} — Thai League Scouting`,
    template: `%s | ${BRAND_NAME}`,
  },
  applicationName: BRAND_NAME,
  description: BRAND_DESCRIPTION,
  icons: {
    icon: [{ url: "/icon.png?v=3", type: "image/png" }],
    shortcut: ["/icon.png?v=3"],
    apple: [{ url: "/icon.png?v=3", type: "image/png" }],
  },
  openGraph: {
    type: "website",
    siteName: BRAND_NAME,
    title: `${BRAND_NAME} — Thai League Scouting`,
    description: BRAND_DESCRIPTION,
  },
  twitter: {
    card: "summary",
    title: `${BRAND_NAME} — Thai League Scouting`,
    description: BRAND_DESCRIPTION,
  },
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="th" className="dark">
      <body className="min-h-screen bg-[var(--background)] text-[var(--foreground)] antialiased">
        <a className="skip-link" href="#main-content">
          Skip to content
        </a>
        <ShortlistProvider>
          <div className="min-h-screen">
            <TopNav />
            <main id="main-content" tabIndex={-1}>
              {children}
            </main>
          </div>
        </ShortlistProvider>
      </body>
    </html>
  );
}
