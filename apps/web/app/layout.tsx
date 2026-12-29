import type { Metadata } from "next";
import { Instrument_Serif } from "next/font/google";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";
const instrument = Instrument_Serif({ subsets: ["latin"], weight: "400", variable: "--font-instrument" });
export const metadata: Metadata = { title: "NyaySahayak 2.0", description: "AI-powered litigation intelligence for the Indian legal ecosystem." };
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en" className={`${instrument.variable} ${GeistSans.variable} ${GeistMono.variable}`}><body><a href="#main" className="sr-only focus:not-sr-only">Skip to content</a><div id="main">{children}</div></body></html>;
}
