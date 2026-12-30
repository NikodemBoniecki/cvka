import { NextResponse, type NextRequest } from 'next/server';

const BACKEND_ORIGIN = (process.env.BACKEND_ORIGIN || 'http://127.0.0.1:8000').replace(/\/+$/, '');

function redirectToLogin(request: NextRequest, authCheckFailed = false): NextResponse {
  const loginUrl = new URL('/', request.url);
  if (authCheckFailed) loginUrl.searchParams.set('auth_error', 'check_failed');
  return NextResponse.redirect(loginUrl);
}

export async function proxy(request: NextRequest): Promise<NextResponse> {
  const isHome = request.nextUrl.pathname === '/';
  const session = request.cookies.get('cvka_session')?.value;
  const headers = session ? { cookie: `cvka_session=${session}` } : undefined;
  const fetchOptions: RequestInit = { cache: 'no-store', headers };

  try {
    const providersResponse = await fetch(`${BACKEND_ORIGIN}/api/v1/auth/providers`, fetchOptions);
    if (!providersResponse.ok) {
      return isHome ? NextResponse.next() : redirectToLogin(request, true);
    }

    const providers = (await providersResponse.json()) as { auth_required?: boolean };
    if (!providers.auth_required) return NextResponse.next();

    const sessionResponse = await fetch(`${BACKEND_ORIGIN}/api/v1/auth/me`, fetchOptions);
    if (sessionResponse.ok) {
      return isHome
        ? NextResponse.redirect(new URL('/dashboard', request.url))
        : NextResponse.next();
    }
    return isHome ? NextResponse.next() : redirectToLogin(request);
  } catch {
    // Fail closed when the auth service cannot be reached; never render a private route.
    return isHome ? NextResponse.next() : redirectToLogin(request, true);
  }
}

export const config = {
  matcher: [
    '/',
    '/builder/:path*',
    '/dashboard/:path*',
    '/queue/:path*',
    '/resume-wizard/:path*',
    '/resumes/:path*',
    '/settings/:path*',
    '/tailor/:path*',
    '/tracker/:path*',
  ],
};
