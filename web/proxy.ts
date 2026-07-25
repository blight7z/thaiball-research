import { NextRequest, NextResponse } from "next/server";

function challenge(): NextResponse {
  return new NextResponse("Authentication required", {
    status: 401,
    headers: {
      "WWW-Authenticate": 'Basic realm="ThaiBall Research Demo", charset="UTF-8"',
      "Cache-Control": "no-store",
    },
  });
}

export function proxy(request: NextRequest): NextResponse {
  const requireDemoAuth =
    process.env.REQUIRE_DEMO_AUTH?.trim().toLowerCase() === "true";
  const hostname = request.nextUrl.hostname.toLowerCase();
  const isLocalhost =
    hostname === "localhost"
    || hostname === "127.0.0.1"
    || hostname === "::1";

  if (
    process.env.NODE_ENV !== "production"
    || isLocalhost
    || !requireDemoAuth
  ) {
    return NextResponse.next();
  }

  const username = process.env.DEMO_USERNAME?.trim();
  const password = process.env.DEMO_PASSWORD;
  if (!username || !password) {
    return new NextResponse("Demo access is not configured", {
      status: 503,
      headers: { "Cache-Control": "no-store" },
    });
  }

  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Basic ")) {
    return challenge();
  }

  try {
    const credentials = atob(authorization.slice(6));
    const separator = credentials.indexOf(":");
    const suppliedUsername = credentials.slice(0, separator);
    const suppliedPassword = credentials.slice(separator + 1);
    if (
      separator < 0
      || suppliedUsername !== username
      || suppliedPassword !== password
    ) {
      return challenge();
    }
  } catch {
    return challenge();
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/((?!health|_next/static|_next/image|favicon.ico|robots.txt).*)",
  ],
};
