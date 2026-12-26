import "./globals.css";
import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Nav from "@/components/Nav";

const sans = Geist({ subsets: ["latin"], variable: "--font-geist", display: "swap" });
const mono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono", display: "swap" });

export const metadata: Metadata = { title: "DocIntel", description: "Invoice and document processing with validation and review" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <div className="app">
          <Nav />
          <main id="main">{children}<p className="credit-sm">Built by Tauhidur Rahman Sakib · <a href="https://agentsplayground.me" target="_blank" rel="noopener noreferrer">portfolio</a></p></main>
        </div>
      </body>
    </html>
  );
}
