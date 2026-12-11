import type { Metadata } from "next";
import { Fraunces, Manrope } from "next/font/google";
import { connection } from "next/server";
import "./globals.css";

// İki sesli tipografi sistemi: Fraunces, YZ mülakatçının "konuştuğu" anlarda
// (sorular, karşılama/empty-state metinleri) sıcak bir insan tonu taşır;
// Manrope arayüz kromunda (butonlar, skorlar, nav) net ve ölçülü kalır.
const fraunces = Fraunces({
  variable: "--font-fraunces",
  subsets: ["latin"],
  style: ["normal", "italic"],
  axes: ["opsz", "SOFT", "WONK"],
});

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "DeepInsight Dashboard",
  description: "AI Destekli Mülakat Simülasyonu",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // Sayfalar önceden üretilmez: her yanıtın betikleri kendi nonce'unu taşımalı (bkz. proxy.ts).
  await connection();
  return (
    <html lang="tr" suppressHydrationWarning>
      <body
        suppressHydrationWarning
        className={`${fraunces.variable} ${manrope.variable} antialiased bg-background text-foreground`}
      >
        {children}
      </body>
    </html>
  );
}
