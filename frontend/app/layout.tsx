import type { ReactNode } from "react";
import { Baloo_2, Mukta } from "next/font/google";
import "./globals.css";

// Both faces are drawn for Indian scripts and Latin together, and have the rupee sign.
const display = Baloo_2({ subsets: ["latin", "latin-ext"], variable: "--display" });
const body = Mukta({ weight: ["400", "600"], subsets: ["latin", "latin-ext"], variable: "--body" });

export const metadata = {
  title: "Twiggy Genie",
  description: "Order food in plain words. Nothing is ordered until you say yes.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>{children}</body>
    </html>
  );
}
