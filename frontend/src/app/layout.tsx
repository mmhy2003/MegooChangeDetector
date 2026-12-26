import type { Metadata, Viewport } from "next";
import { Schibsted_Grotesk } from "next/font/google";
import { ThemeProvider } from "next-themes";

import "./globals.css";

// Downloaded while building, and served by the app itself.
const schibsted = Schibsted_Grotesk({ variable: "--font-schibsted", subsets: ["latin", "latin-ext"] });

export const metadata: Metadata = {
  title: { default: "MegooChangeDetector", template: "%s · MegooChangeDetector" },
  description: "Watches web pages and tells you when something you care about changes.",
};

export const viewport: Viewport = {
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#F4F7F7" },
    { media: "(prefers-color-scheme: dark)", color: "#0C1C20" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The theme is put on <html> before React starts, so the server's version never matches.
    <html lang="en" className={`${schibsted.variable} antialiased`} suppressHydrationWarning>
      <body className="min-h-dvh">
        <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
