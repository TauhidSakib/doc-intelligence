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
          <main id="main">{process.env.NEXT_PUBLIC_DEMO === "1" && <div className="demo-banner" role="note">
            <strong>Read-only demo.</strong> These are the real results for the 8 sample documents, saved from the full pipeline running locally (OCR, local LLM extraction, validation). Uploading, editing and reprocessing need the full stack: <a href="https://github.com/TauhidSakib/doc-intelligence#quick-start" target="_blank" rel="noopener noreferrer">run it with Docker</a>.
          </div>}{children}<p className="credit-sm">Built by Tauhidur Rahman Sakib · <a href="https://agentsplayground.me" target="_blank" rel="noopener noreferrer">portfolio</a><span className="trust"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/></svg>Security-hardened, tested against hostile files and injection. Your documents stay on your own server.</span></p></main>
        </div>
      </body>
    </html>
  );
}
