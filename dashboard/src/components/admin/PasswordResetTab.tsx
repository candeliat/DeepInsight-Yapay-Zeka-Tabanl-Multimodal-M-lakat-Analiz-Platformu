"use client";

import React, { useState } from "react";
import { Check, Copy, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { adminService } from "@/services/adminService";

/** Sıfırlama e-postası ulaşmayan kullanıcıya elden iletilecek tek kullanımlık bağlantı. */
export function PasswordResetTab() {
  const [email, setEmail] = useState("");
  const [result, setResult] = useState<{ email: string; link: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setResult(null);
    setCopied(false);
    try {
      const { link } = await adminService.passwordResetLink(email.trim());
      setResult({ email: email.trim(), link });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bağlantı üretilemedi.");
    } finally {
      setLoading(false);
    }
  };

  const copy = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.link);
      setCopied(true);
    } catch {
      setError("Kopyalanamadı; bağlantıyı seçip elle kopyalayın.");
    }
  };

  return (
    <section className="bg-card border border-border rounded-3xl shadow-sm p-6 max-w-2xl" aria-label="Şifre sıfırlama bağlantısı">
      <h2 className="font-bold text-foreground text-sm">Şifre sıfırlama bağlantısı</h2>
      <p className="text-xs text-muted-foreground mt-0.5">
        Şifresini unutan kişi için bağlantı üretin ve kendisine iletin. E-posta gönderilmez; işlem denetim kaydına yazılır.
      </p>
      <form onSubmit={submit} className="mt-4 flex flex-col sm:flex-row sm:items-end gap-3">
        <div className="flex-1 space-y-2">
          <label htmlFor="reset-email" className="text-sm font-semibold text-foreground">Kullanıcının e-postası</label>
          <Input id="reset-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="off" />
        </div>
        <Button type="submit" disabled={loading}>
          {loading && <Loader2 className="w-4 h-4 animate-spin" />} Bağlantı üret
        </Button>
      </form>
      {error && <p role="alert" className="mt-4 text-sm text-destructive">{error}</p>}
      {result && (
        <div role="status" className="mt-4 space-y-3">
          <p className="text-sm text-foreground"><span className="font-semibold">{result.email}</span> için bağlantı hazır:</p>
          <div className="flex gap-2">
            <Input readOnly aria-label="Sıfırlama bağlantısı" value={result.link} onFocus={(e) => e.target.select()} />
            <Button type="button" variant="outline" onClick={copy}>
              {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />} {copied ? "Kopyalandı" : "Kopyala"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Bağlantı bir kez kullanılabilir ve kısa süre sonra geçersiz olur. Eline geçen herkes şifreyi değiştirebilir:
            isteğin gerçekten hesap sahibinden geldiğinden emin olun ve yalnızca ona gönderin.
          </p>
        </div>
      )}
    </section>
  );
}
