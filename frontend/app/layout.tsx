import type { Metadata } from "next";
import "./globals.css";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { LanguageProvider } from "@/contexts/LanguageProvider";

export const metadata: Metadata = {
  title: "AI Intelligence · 全球 AI 情报平台",
  description:
    "帮助开发者每天 5 分钟了解全球 AI 与软件工程最新动态。筛选、聚合、理解、分析真正有价值的信息。",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-surface antialiased">
        <LanguageProvider>
          <Header />
          <main className="mx-auto max-w-content px-4">{children}</main>
          <Footer />
        </LanguageProvider>
      </body>
    </html>
  );
}
