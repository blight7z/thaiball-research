import type { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ProxyContext = { params: Promise<{ path: string[] }> };

const HOP_BY_HOP_HEADERS = new Set([
  "connection",
  "content-length",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);

function backendOrigin(): string {
  const explicit = process.env.BACKEND_INTERNAL_URL?.trim();
  if (explicit) return explicit.replace(/\/$/, "");

  const hostPort = process.env.BACKEND_HOSTPORT?.trim();
  if (hostPort) {
    return /^https?:\/\//i.test(hostPort) ? hostPort : `http://${hostPort}`;
  }
  return "http://127.0.0.1:3001";
}

async function proxy(request: NextRequest, context: ProxyContext): Promise<Response> {
  const { path } = await context.params;
  const incomingUrl = new URL(request.url);
  const safePath = path.map((segment) => encodeURIComponent(segment)).join("/");
  const targetUrl = new URL(`${backendOrigin()}/${safePath}`);
  targetUrl.search = incomingUrl.search;

  const requestHeaders = new Headers(request.headers);
  for (const header of HOP_BY_HOP_HEADERS) requestHeaders.delete(header);
  requestHeaders.delete("host");
  requestHeaders.delete("authorization");
  requestHeaders.delete("x-deployment-token");
  requestHeaders.set("x-forwarded-host", incomingUrl.host);
  requestHeaders.set("x-forwarded-proto", incomingUrl.protocol.replace(":", ""));
  const deploymentToken = process.env.DEPLOYMENT_API_TOKEN?.trim();
  if (deploymentToken) {
    requestHeaders.set("x-deployment-token", deploymentToken);
  }

  const hasBody = !["GET", "HEAD"].includes(request.method);
  try {
    const upstream = await fetch(targetUrl, {
      method: request.method,
      headers: requestHeaders,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = new Headers(upstream.headers);
    for (const header of HOP_BY_HOP_HEADERS) responseHeaders.delete(header);
    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Backend service is temporarily unavailable" },
      { status: 502 },
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
export const OPTIONS = proxy;
