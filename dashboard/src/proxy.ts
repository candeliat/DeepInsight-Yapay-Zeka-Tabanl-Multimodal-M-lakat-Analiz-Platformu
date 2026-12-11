import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

const isDev = process.env.NODE_ENV !== 'production';
const apiOrigin = new URL(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').origin;

/**
 * Sayfaya dışarıdan betik sızsa bile çalışmasın ve veri başka bir adrese gönderilemesin:
 * yalnızca kendi dosyalarımız ve o yanıta özel nonce taşıyan satır içi betikler çalışır.
 */
function contentSecurityPolicy(nonce: string) {
  return [
    "default-src 'self'",
    // Geliştirme sunucusu (React Refresh) eval ve websocket kullanır.
    `script-src 'self' 'nonce-${nonce}'${isDev ? " 'unsafe-eval'" : ''}`,
    "style-src 'self' 'unsafe-inline'",
    // Geri bildirim ekran görüntüleri Supabase'in imzalı adreslerinden gelir.
    "img-src 'self' data: blob: https://*.supabase.co",
    "font-src 'self' data:",
    "media-src 'self' blob:",
    `connect-src 'self' ${apiOrigin}${isDev ? ' ws:' : ''}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join('; ');
}

export function proxy(request: NextRequest) {
  const csp = contentSecurityPolicy(btoa(crypto.randomUUID()));
  // Çatı, nonce'u istek başlığındaki politikadan okuyup kendi satır içi betiklerine ekler.
  const headers = new Headers(request.headers);
  headers.set('content-security-policy', csp);

  const response = route(request, headers);
  response.headers.set('Content-Security-Policy', csp);
  response.headers.set('X-Frame-Options', 'DENY');
  response.headers.set('X-Content-Type-Options', 'nosniff');
  response.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin');
  response.headers.set('Permissions-Policy', 'camera=(self), microphone=(self), geolocation=(), payment=(), usb=()');
  if (!isDev) response.headers.set('Strict-Transport-Security', 'max-age=31536000');
  return response;
}

function route(request: NextRequest, headers: Headers) {
  const next = () => NextResponse.next({ request: { headers } });
  const token = request.cookies.get('token')?.value;
  const { pathname } = request.nextUrl;

  // Paths that are considered public auth pages
  const isAuthPage = pathname.startsWith('/login') || pathname.startsWith('/register');
  
  // Public paths or Static assets that shouldn't be blocked
  const isPublicAsset = pathname.startsWith('/_next') || pathname.startsWith('/favicon.ico') || pathname.startsWith('/api');

  // Oturum olsa da olmasa da açılabilen sayfalar: aydınlatma metni ve şifre sıfırlama
  // (sıfırlama bağlantısı e-postadan açılır; kullanıcı başka bir oturumdayken de çalışmalı).
  const isOpenPage = ['/gizlilik', '/forgot-password', '/reset-password'].some((p) => pathname.startsWith(p));

  if (isPublicAsset || isOpenPage) {
    return next();
  }

  // If no token exists, the user is unauthenticated
  if (!token) {
    // If they try to access protected paths (like /dashboard), redirect to /login
    if (!isAuthPage && pathname !== '/') {
      return NextResponse.redirect(new URL('/login', request.url));
    }
    // Let them stay on public/auth pages
    return next();
  }

  // If token exists (authenticated), prevent access to login/register
  if (isAuthPage) {
    return NextResponse.redirect(new URL('/dashboard', request.url));
  }

  // Root mapping
  if (pathname === '/') {
    return NextResponse.redirect(new URL('/dashboard', request.url));
  }

  return next();
}

// Ensure the proxy only runs for paths underneath
export const config = {
  matcher: [
    /*
     * Match all request paths except for the ones starting with:
     * - api (API routes)
     * - _next/static (static files)
     * - _next/image (image optimization files)
     * - favicon.ico, sitemap.xml, robots.txt (metadata files)
     */
    '/((?!api|_next/static|_next/image|favicon.ico|sitemap.xml|robots.txt).*)',
  ],
};
