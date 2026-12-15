import * as lib from "@/lib/price";

export async function GET() {
  return Response.json({ total: lib.total(1) });
}
