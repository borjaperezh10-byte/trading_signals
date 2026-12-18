import { NextResponse } from "next/server";

/* Copia de seguridad semanal de Mi cartera (la llama Vercel Cron, ver vercel.json).
   Lee cartera/borja.json y la guarda tal cual en cartera/respaldos/AAAA-MM-DD.json,
   en el mismo almacén Blob privado. Solo copia: nunca cambia la cartera.
   Si existe CRON_SECRET, Vercel envía "Authorization: Bearer <CRON_SECRET>" y se exige. */

export const dynamic = "force-dynamic";

const RUTA = "cartera/borja.json";
type Acceso = "private" | "public";

export async function GET(req: Request) {
  const secreto = process.env.CRON_SECRET;
  if (secreto && req.headers.get("authorization") !== `Bearer ${secreto}`) {
    return NextResponse.json({ ok: false, error: "no_autorizado" }, { status: 401 });
  }
  if (!(process.env.BLOB_READ_WRITE_TOKEN || process.env.BLOB_STORE_ID)) {
    return NextResponse.json({ ok: false, error: "sin_nube" }, { status: 501 });
  }
  const { get, put } = await import("@vercel/blob");
  for (const access of ["private", "public"] as Acceso[]) {
    try {
      const r = await get(RUTA, { access, useCache: false });
      if (!r || r.statusCode !== 200 || !r.stream) continue;
      const texto = await new Response(r.stream).text();
      JSON.parse(texto); // solo copiamos si es JSON válido
      const destino = `cartera/respaldos/${new Date().toISOString().slice(0, 10)}.json`;
      await put(destino, texto, {
        access, addRandomSuffix: false, allowOverwrite: true,
        contentType: "application/json",
      });
      return NextResponse.json({ ok: true, destino, bytes: texto.length },
        { headers: { "Cache-Control": "no-store" } });
    } catch { /* probamos el otro tipo de acceso */ }
  }
  return NextResponse.json({ ok: false, error: "sin_cartera" }, { status: 404 });
}
