import { connection } from "next/server";

export async function GET() {
  await connection(); // evaluate per request, never prerender
  return Response.json({ status: "ok" });
}
