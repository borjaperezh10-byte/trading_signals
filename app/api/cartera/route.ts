import { NextResponse } from "next/server";

/* Guarda la cartera ficticia de Borja en Vercel Blob (gratis) para que sea
   la misma en el móvil y en el ordenador.
   - Sin almacén Blob conectado al proyecto (no existe BLOB_STORE_ID ni BLOB_READ_WRITE_TOKEN),
     responde { nube: false } y la web guarda solo en el navegador.
   - Si existe CARTERA_PIN, para guardar hay que enviar ese PIN. */

export const dynamic = "force-dynamic";

const RUTA = "cartera/borja.json";

type Acceso = "private" | "public";

async function blob() {
  return await import("@vercel/blob");
}

async function leer(): Promise<unknown | null> {
  const { get } = await blob();
  for (const access of ["private", "public"] as Acceso[]) {
    try {
      const r = await get(RUTA, { access, useCache: false });
      if (!r || r.statusCode !== 200 || !r.stream) continue;
      const texto = await new Response(r.stream).text();
      return JSON.parse(texto);
    } catch { /* probamos el otro tipo de acceso */ }
  }
  return null;
}

async function escribir(datos: unknown) {
  const { put } = await blob();
  let ultimoError: unknown;
  for (const access of ["private", "public"] as Acceso[]) {
    try {
      await put(RUTA, JSON.stringify(datos), {
        access, addRandomSuffix: false, allowOverwrite: true,
        contentType: "application/json", cacheControlMaxAge: 60,
      });
      return;
    } catch (e) { ultimoError = e; }
  }
  throw ultimoError;
}

// Vercel conecta Blob con OIDC (BLOB_STORE_ID) o con token fijo (BLOB_READ_WRITE_TOKEN)
const hayNube = () => !!(process.env.BLOB_READ_WRITE_TOKEN || process.env.BLOB_STORE_ID);
const pideClave = () => !!process.env.CARTERA_PIN;

export async function GET() {
  if (!hayNube()) return NextResponse.json({ nube: false, pin: false, datos: null });
  try {
    return NextResponse.json({ nube: true, pin: pideClave(), datos: await leer() },
      { headers: { "Cache-Control": "no-store" } });
  } catch (e) {
    return NextResponse.json({ nube: true, pin: pideClave(), datos: null, error: String(e) });
  }
}

export async function PUT(req: Request) {
  if (!hayNube()) return NextResponse.json({ ok: false, error: "sin_nube" }, { status: 501 });
  const cuerpo = await req.json().catch(() => null) as { datos?: { operaciones?: unknown[] }; pin?: string } | null;
  if (!cuerpo?.datos || !Array.isArray(cuerpo.datos.operaciones)) {
    return NextResponse.json({ ok: false, error: "formato" }, { status: 400 });
  }
  if (pideClave() && cuerpo.pin !== process.env.CARTERA_PIN) {
    return NextResponse.json({ ok: false, error: "pin" }, { status: 403 });
  }
  if (JSON.stringify(cuerpo.datos).length > 500_000) {
    return NextResponse.json({ ok: false, error: "demasiado_grande" }, { status: 413 });
  }
  try {
    await escribir(cuerpo.datos);
    return NextResponse.json({ ok: true });
  } catch (e) {
    return NextResponse.json({ ok: false, error: String(e) }, { status: 500 });
  }
}
