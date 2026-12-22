// Same-origin proxy to the Python backend.
//
// The browser only ever talks to this Next.js server: the session cookie is first-party
// and the backend is not exposed to the internet. BACKEND_URL is read at run time, so
// one image works locally, in Docker Compose and in Azure Container Apps.
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const BACKEND = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");
const FORWARD_REQUEST = ["cookie", "content-type", "accept", "user-agent"];
const DROP_RESPONSE = ["content-encoding", "content-length", "transfer-encoding", "connection", "set-cookie"];

async function proxy(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const url = `${BACKEND}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARD_REQUEST) {
    const value = req.headers.get(name);
    if (value) headers.set(name, value);
  }
  const forwarded = req.headers.get("x-forwarded-for");
  if (forwarded) headers.set("x-forwarded-for", forwarded);

  const init: RequestInit & { duplex?: "half" } = { method: req.method, headers, redirect: "manual" };
  if (req.method !== "GET" && req.method !== "HEAD") {
    init.body = req.body; // streamed, so large uploads are not buffered here
    init.duplex = "half";
  }

  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    return Response.json({ detail: "The server is not reachable. Try again in a moment." }, { status: 502 });
  }

  const out = new Headers();
  res.headers.forEach((value, name) => {
    if (!DROP_RESPONSE.includes(name.toLowerCase())) out.append(name, value);
  });
  for (const cookie of res.headers.getSetCookie()) out.append("set-cookie", cookie);
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as DELETE, proxy as GET, proxy as PATCH, proxy as POST, proxy as PUT };
