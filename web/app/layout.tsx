import type { Metadata } from "next";
import { cookies } from "next/headers";
import "./globals.css";
import { TopNav } from "@/components/layout/TopNav";
import { SiteFooter } from "@/components/layout/SiteFooter";
import { ShortlistProvider } from "@/components/shortlist/ShortlistProvider";
import { LanguageProvider, LocalizedSkipLink } from "@/components/i18n";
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

export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const savedLanguage = (await cookies()).get("thaiball-language")?.value;
  const initialLanguage = savedLanguage === "en" ? "en" : "th";

  return (
    <html lang={initialLanguage} className="dark">
      <body className="min-h-screen bg-[var(--background)] text-[var(--foreground)] antialiased">
        <LanguageProvider defaultLanguage={initialLanguage}>
          <LocalizedSkipLink />
          <ShortlistProvider>
            <div className="min-h-screen">
              <TopNav />
              <main id="main-content" tabIndex={-1}>
                {children}
              </main>
              <SiteFooter />
            </div>
          </ShortlistProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}
