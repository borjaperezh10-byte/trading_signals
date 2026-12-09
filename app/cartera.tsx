"use client";

import { Termino as T } from "./glosario";
import { useCallback, useEffect, useMemo, useState } from "react";
import mf from "../public/data/multifuente.json";

/* Cartera ficticia de Borja: él decide qué comprar y qué quitar.
   Va aparte de la cartera del modelo (Multifuente / Alpaca paper) para no
   contaminar la medición del modelo. Dinero ficticio, precios reales
   (Yahoo, vía /api/precios) y costes de Interactive Brokers.
   Se guarda en Vercel Blob si está conectado (/api/cartera) y siempre
   también en el navegador (localStorage). */

type Op = {
  id: string; fecha: string; ticker: string; accion: "compra" | "venta";
  acciones: number; precio: number; importe: number; coste: number;
};
type Datos = { version: 1; capital_inicial: number; operaciones: Op[]; actualizado: string };
type Serie = { ultimo: number; fecha: string; serie: [string, number][] };
type Precios = Record<string, Serie | null>;

const modelo = mf as unknown as {
  es_demo?: boolean; equity: number; posiciones: Record<string, number>;
  historico: { fecha: string; equity: number; spy: number }[];
  ranking: { ticker: string; nota: number; en_cartera: boolean; sector: string }[];
};

const CAPITAL = 5000;
const CLAVE_LOCAL = "cartera_borja_v1";
const CLAVE_PIN = "cartera_borja_pin";
// Interactive Brokers (misma referencia que el resto de la web): 0,35 por orden + 0,05 % por lado
const costeIBKR = (importe: number) => +(0.35 + 0.0005 * importe).toFixed(2);

const eur = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (n: number) => `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
const cls = (n: number) => (n >= 0 ? "positivo" : "negativo");
const hoy = () => new Date().toISOString().slice(0, 10);
const limpiar = (t: string) => t.trim().toUpperCase().replace(/\./g, "-");
const vacia = (): Datos => ({ version: 1, capital_inicial: CAPITAL, operaciones: [], actualizado: new Date().toISOString() });

function estado(ops: Op[], capital: number) {
  let cash = capital;
  const pos: Record<string, { acciones: number; invertido: number }> = {};
  for (const o of ops) {
    const p = (pos[o.ticker] ??= { acciones: 0, invertido: 0 });
    if (o.accion === "compra") {
      cash -= o.importe + o.coste;
      p.acciones += o.acciones; p.invertido += o.importe + o.coste;
    } else {
      cash += o.importe - o.coste;
      const fr = p.acciones > 0 ? Math.min(1, o.acciones / p.acciones) : 1;
      p.invertido *= 1 - fr; p.acciones -= o.acciones;
      if (p.acciones < 1e-6) delete pos[o.ticker];
    }
  }
  return { cash, pos };
}

/* Precio de cierre de un valor en una fecha (el último disponible hasta ese día) */
function cierre(s: Serie | null | undefined, fecha: string): number | null {
  if (!s) return null;
  let v: number | null = null;
  for (const [d, c] of s.serie) { if (d <= fecha) v = c; else break; }
  return v;
}

/* Curva diaria de la cartera y de un "espejo" que mete y saca el mismo dinero en el SPY */
function curvas(datos: Datos, precios: Precios) {
  const ops = datos.operaciones;
  const spy = precios.SPY;
  if (!ops.length || !spy) return [];
  const inicio = ops[0].fecha;
  const fechas = Array.from(new Set([...spy.serie.map(([d]) => d).filter((d) => d >= inicio), hoy()])).sort();
  let i = 0, cashM = datos.capital_inicial, spyAcc = 0;
  const vivos: Op[] = [];
  const puntos: { d: string; v: number; spy: number }[] = [];
  for (const d of fechas) {
    while (i < ops.length && ops[i].fecha <= d) {
      const o = ops[i++]; vivos.push(o);
      const ps = cierre(spy, o.fecha) ?? spy.ultimo;
      if (o.accion === "compra") { cashM -= o.importe + o.coste; spyAcc += o.importe / ps; }
      else { const v = Math.min(o.importe, spyAcc * ps); spyAcc -= v / ps; cashM += v - o.coste; }
    }
    const { cash, pos } = estado(vivos, datos.capital_inicial);
    const esHoy = d === hoy();
    let v = cash;
    for (const [t, p] of Object.entries(pos)) {
      const ult = vivos.filter((o) => o.ticker === t).slice(-1)[0];
      const c = esHoy ? precios[t]?.ultimo ?? cierre(precios[t], d) : cierre(precios[t], d);
      v += p.acciones * (c ?? ult.precio);
    }
    const ps = esHoy ? spy.ultimo : cierre(spy, d) ?? spy.ultimo;
    puntos.push({ d, v, spy: cashM + spyAcc * ps });
  }
  return puntos;
}

function Grafico({ puntos }: { puntos: { d: string; v: number; spy: number }[] }) {
  if (puntos.length < 2) return <p className="nota">El gráfico aparecerá cuando la cartera tenga al menos dos días.</p>;
  const W = 800, H = 200, P = 8;
  const todos = puntos.flatMap((p) => [p.v, p.spy]);
  const min = Math.min(...todos), max = Math.max(...todos), rango = max - min || 1;
  const x = (i: number) => P + (i / (puntos.length - 1)) * (W - 2 * P);
  const y = (n: number) => H - P - ((n - min) / rango) * (H - 2 * P);
  const linea = (k: "v" | "spy") => puntos.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join(" ");
  return (
    <div className="grafico">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Evolución de tu cartera frente al SPY">
        <path d={linea("spy")} fill="none" stroke="#7f8a99" strokeWidth="1.25" strokeDasharray="4 4" />
        <path d={linea("v")} fill="none" stroke="#5fd3a6" strokeWidth="1.75" />
      </svg>
      <p className="nota">Verde: tu cartera. Gris discontinuo: el mismo dinero, en las mismas fechas, metido en el SPY.
        {" "}{puntos[0].d} → {puntos[puntos.length - 1].d}</p>
    </div>
  );
}

export default function VistaCartera() {
  const [datos, setDatos] = useState<Datos>(vacia);
  const [cargado, setCargado] = useState(false);
  const [nube, setNube] = useState<{ activa: boolean; pin: boolean }>({ activa: false, pin: false });
  const [pin, setPin] = useState("");
  const [precios, setPrecios] = useState<Precios>({});
  const [ticker, setTicker] = useState("");
  const [importe, setImporte] = useState("500");
  const [mensaje, setMensaje] = useState<{ ok: boolean; txt: string } | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const { cash, pos } = useMemo(() => estado(datos.operaciones, datos.capital_inicial), [datos]);
  const notaModelo = useMemo(() => Object.fromEntries(modelo.ranking.map((r) => [r.ticker, r])), []);

  /* ---- Carga inicial: nube si existe, si no el navegador ---- */
  useEffect(() => {
    let local: Datos | null = null;
    try { const t = localStorage.getItem(CLAVE_LOCAL); if (t) local = JSON.parse(t); } catch { /* nada */ }
    try { setPin(localStorage.getItem(CLAVE_PIN) ?? ""); } catch { /* nada */ }
    fetch("/api/cartera", { cache: "no-store" }).then((r) => r.json()).then((j) => {
      setNube({ activa: !!j.nube, pin: !!j.pin });
      const remota: Datos | null = j.nube && j.datos?.operaciones ? j.datos : null;
      if (remota && (remota.operaciones.length > 0 || !local?.operaciones.length)) setDatos(remota);
      else if (local) {
        setDatos(local);
        // La nube está vacía y este navegador tiene operaciones: las subimos
        if (j.nube && local.operaciones.length) {
          fetch("/api/cartera", { method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ datos: local, pin: localStorage.getItem(CLAVE_PIN) ?? "" }) }).catch(() => { /* nada */ });
        }
      }
    }).catch(() => { if (local) setDatos(local); }).finally(() => setCargado(true));
  }, []);

  /* ---- Precios: lo que tienes, lo del modelo y el SPY ---- */
  const tickersPrecio = useMemo(() => Array.from(new Set([
    ...datos.operaciones.map((o) => o.ticker), ...Object.keys(modelo.posiciones), "SPY",
  ])).sort().join(","), [datos.operaciones]);
  const desde = datos.operaciones[0]?.fecha ?? hoy();
  useEffect(() => {
    if (!cargado) return;
    fetch(`/api/precios?tickers=${tickersPrecio}&desde=${desde}`).then((r) => r.json())
      .then((j: Precios) => setPrecios((p) => ({ ...p, ...j }))).catch(() => { /* sin precios */ });
  }, [tickersPrecio, desde, cargado]);

  const guardar = useCallback(async (nuevos: Datos) => {
    const d = { ...nuevos, actualizado: new Date().toISOString() };
    setDatos(d);
    try { localStorage.setItem(CLAVE_LOCAL, JSON.stringify(d)); } catch { /* nada */ }
    if (!nube.activa) return true;
    const r = await fetch("/api/cartera", { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ datos: d, pin }) }).then((x) => x.json()).catch(() => ({ ok: false }));
    if (!r.ok) setMensaje({ ok: false, txt: r.error === "pin" ? "PIN incorrecto: el cambio solo se ha guardado en este navegador."
      : "No se pudo guardar en la nube; el cambio está solo en este navegador." });
    return r.ok;
  }, [nube.activa, pin]);

  async function precioAhora(t: string): Promise<number | null> {
    const j: Precios = await fetch(`/api/precios?tickers=${t}`, { cache: "no-store" }).then((r) => r.json()).catch(() => ({}));
    if (j[t]) setPrecios((p) => ({ ...p, [t]: { ...j[t]!, serie: p[t]?.serie ?? j[t]!.serie } }));
    return j[t]?.ultimo ?? null;
  }

  function nuevaOp(t: string, accion: "compra" | "venta", acciones: number, precio: number): Op {
    const imp = +(acciones * precio).toFixed(2);
    return { id: `${Date.now()}-${t}`, fecha: hoy(), ticker: t, accion, acciones: +acciones.toFixed(6),
      precio, importe: imp, coste: costeIBKR(imp) };
  }

  async function operar(accion: "compra" | "venta") {
    const t = limpiar(ticker);
    const imp = parseFloat(importe.replace(",", "."));
    setMensaje(null);
    if (!/^[A-Z][A-Z0-9-]{0,9}$/.test(t)) return setMensaje({ ok: false, txt: "Escribe el símbolo de la acción, por ejemplo AAPL o MSFT." });
    if (!(imp > 0)) return setMensaje({ ok: false, txt: "Escribe un importe mayor que 0." });
    setOcupado(true);
    try {
      const precio = await precioAhora(t);
      if (!precio) return setMensaje({ ok: false, txt: `No encuentro precio para ${t}. ¿Está bien escrito? Solo acciones de EE. UU.` });
      if (accion === "compra") {
        if (imp + costeIBKR(imp) > cash + 0.01) return setMensaje({ ok: false, txt: `No llega la liquidez: te quedan ${eur(cash)} €.` });
        await guardar({ ...datos, operaciones: [...datos.operaciones, nuevaOp(t, "compra", imp / precio, precio)] });
        setMensaje({ ok: true, txt: `Comprado ${eur(imp)} € de ${t} a ${eur(precio)}.` });
      } else {
        const p = pos[t];
        if (!p) return setMensaje({ ok: false, txt: `No tienes ${t} en la cartera.` });
        const acc = Math.min(p.acciones, imp / precio);
        await guardar({ ...datos, operaciones: [...datos.operaciones, nuevaOp(t, "venta", acc, precio)] });
        setMensaje({ ok: true, txt: `Vendido ${eur(acc * precio)} € de ${t} a ${eur(precio)}.` });
      }
      setTicker("");
    } finally { setOcupado(false); }
  }

  async function quitar(t: string) {
    setOcupado(true); setMensaje(null);
    try {
      const precio = await precioAhora(t) ?? precios[t]?.ultimo;
      if (!precio) return setMensaje({ ok: false, txt: `No hay precio de ${t} ahora mismo; prueba en un rato.` });
      await guardar({ ...datos, operaciones: [...datos.operaciones, nuevaOp(t, "venta", pos[t].acciones, precio)] });
      setMensaje({ ok: true, txt: `Quitada ${t}: vendida entera a ${eur(precio)}.` });
    } finally { setOcupado(false); }
  }

  async function deshacer() {
    const ult = datos.operaciones[datos.operaciones.length - 1];
    if (!ult) return;
    await guardar({ ...datos, operaciones: datos.operaciones.slice(0, -1) });
    setMensaje({ ok: true, txt: `Deshecha la última operación (${ult.accion} de ${ult.ticker}).` });
  }

  async function copiarModelo() {
    setMensaje(null);
    const vals = Object.entries(modelo.posiciones).map(([t, a]) => [t, a * (precios[t]?.ultimo ?? 0)] as const);
    if (vals.some(([, v]) => !v)) return setMensaje({ ok: false, txt: "Faltan precios de alguna acción del modelo; espera unos segundos y vuelve a probar." });
    const total = vals.reduce((s, [, v]) => s + v, 0);
    let disponible = cash;
    const ops: Op[] = [];
    for (const [t, v] of vals) {
      const imp = Math.floor((v / total) * cash * 0.99);
      if (imp < 20 || imp + costeIBKR(imp) > disponible) continue;
      disponible -= imp + costeIBKR(imp);
      ops.push(nuevaOp(t, "compra", imp / precios[t]!.ultimo, precios[t]!.ultimo));
    }
    await guardar({ ...datos, operaciones: [...datos.operaciones, ...ops] });
    setMensaje({ ok: true, txt: `Copiadas ${ops.length} posiciones del modelo con sus mismos pesos. A partir de aquí, cámbialas como quieras.` });
  }

  async function reiniciar() {
    if (!window.confirm("¿Borrar todas las operaciones y volver a empezar con 5.000 €?")) return;
    await guardar(vacia());
    setMensaje({ ok: true, txt: "Cartera reiniciada." });
  }

  /* ---- Cifras ---- */
  const filas = Object.entries(pos).map(([t, p]) => {
    const precio = precios[t]?.ultimo ?? null;
    const valor = precio != null ? p.acciones * precio : null;
    return { t, ...p, precio, valor, res: valor != null ? valor - p.invertido : null };
  }).sort((a, b) => (b.valor ?? 0) - (a.valor ?? 0));
  const faltanPrecios = filas.some((f) => f.valor == null);
  const equity = cash + filas.reduce((s, f) => s + (f.valor ?? f.invertido), 0);
  const rent = (equity / datos.capital_inicial - 1) * 100;
  const puntos = useMemo(() => curvas(datos, precios), [datos, precios]);
  const spyFinal = puntos.length ? puntos[puntos.length - 1].spy : null;
  const rentSpy = spyFinal != null ? (spyFinal / datos.capital_inicial - 1) * 100 : null;

  const inicio = datos.operaciones[0]?.fecha;
  const hist = modelo.historico ?? [];
  const base = inicio ? ([...hist].reverse().find((h) => h.fecha <= inicio) ?? hist[0]) : undefined;
  const rentModelo = base && hist.length && !modelo.es_demo ? (hist[hist.length - 1].equity / base.equity - 1) * 100 : null;

  const totalModelo = Object.entries(modelo.posiciones).reduce((s, [t, a]) => s + a * (precios[t]?.ultimo ?? 0), 0);

  return (
    <>
      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="seccion-cabecera">
          <span className="epigrafe">Tu cartera ficticia</span>
          <h2 className="seccion-titulo">Cartera</h2>
          <p className="nota">
            Aquí mandas tú: añade o quita acciones como quieras. Empieza con {eur(datos.capital_inicial)} € de
            dinero ficticio, usa precios reales del mercado y descuenta lo que cobraría Interactive Brokers
            (0,35 por orden + 0,05 %). Va aparte de la cartera del modelo, así tus cambios no estropean la
            medición del modelo y podemos ver quién lo hace mejor: tú, el modelo o el SPY.
          </p>
          <p className="nota" style={{ marginTop: 8 }}>
            {!cargado ? "Cargando…" : nube.activa
              ? "Guardada en la nube: verás la misma cartera en el móvil y en el ordenador."
              : "De momento se guarda solo en este navegador (en otro dispositivo verás otra cartera)."}
          </p>
        </div>

        <div className="duo">
          <div className="panel panel--activo">
            <span className="panel-titulo"><span>Tu cartera</span><span className="etiqueta">{datos.operaciones.length} operaciones</span></span>
            <div className={`panel-cifra ${cls(rent)}`}>{pct(rent)}</div>
            <p className="nota">{eur(equity)} € · liquidez {eur(cash)} € · {filas.length} acciones
              {faltanPrecios ? " · cargando precios…" : ""}</p>
          </div>
          <div className="panel">
            <span className="panel-titulo"><span>Comparación</span><span className="etiqueta">{inicio ? `desde ${inicio}` : "sin empezar"}</span></span>
            <p className="nota" style={{ marginTop: 12 }}>
              SPY con el mismo dinero: <span className={`dato ${rentSpy != null ? cls(rentSpy) : ""}`}>{rentSpy != null && inicio ? pct(rentSpy) : "—"}</span>
            </p>
            <p className="nota">
              Modelo multifuente: <span className={`dato ${rentModelo != null ? cls(rentModelo) : ""}`}>{rentModelo != null && inicio ? pct(rentModelo) : "—"}</span>
            </p>
            <p className="nota" style={{ marginTop: 6, fontSize: 12 }}>El del modelo se actualiza una vez al día, tras el cierre.</p>
          </div>
        </div>
      </section>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Operar</span>
          <h2 className="seccion-titulo">Añadir o quitar</h2>
          <p className="nota">Escribe el símbolo (AAPL, MSFT, NVDA…) y cuánto dinero. Se usa el último precio
            disponible: en horario de mercado (15:30–22:00 en España) el de ese momento, con unos minutos
            de retraso; fuera de horario, el del último cierre.</p>
        </div>
        <div className="panel">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="campo-etiqueta" style={{ display: "flex", flexDirection: "column", gap: 6 }}>Acción
              <input className="entrada" value={ticker} onChange={(e) => setTicker(e.target.value)}
                     placeholder="AAPL" autoCapitalize="characters" style={{ width: 120 }} />
            </label>
            <label className="campo-etiqueta" style={{ display: "flex", flexDirection: "column", gap: 6 }}>Importe (€)
              <input className="entrada" value={importe} onChange={(e) => setImporte(e.target.value)}
                     inputMode="decimal" style={{ width: 120 }} />
            </label>
            <button className="boton boton--primario" disabled={ocupado} onClick={() => operar("compra")}>Comprar</button>
            <button className="boton" disabled={ocupado} onClick={() => operar("venta")}>Vender</button>
          </div>
          {limpiar(ticker) && notaModelo[limpiar(ticker)] && (
            <p className="nota" style={{ marginTop: 10 }}>
              El modelo le da a {limpiar(ticker)} una nota de {notaModelo[limpiar(ticker)].nota.toFixed(2)}
              {notaModelo[limpiar(ticker)].en_cartera ? " y la tiene en su cartera." : " (está en su top 30, pero no la tiene)."}
            </p>
          )}
          {mensaje && <p className={`nota ${mensaje.ok ? "positivo" : "negativo"}`} style={{ marginTop: 10 }}>{mensaje.txt}</p>}
          {nube.activa && nube.pin && (
            <p className="nota" style={{ marginTop: 10 }}>PIN para guardar:{" "}
              <input className="entrada" type="password" value={pin} style={{ width: 100 }}
                     onChange={(e) => { setPin(e.target.value); try { localStorage.setItem(CLAVE_PIN, e.target.value); } catch { /* nada */ } }} />
            </p>
          )}
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 14 }}>
            {datos.operaciones.length === 0 && Object.keys(modelo.posiciones).length > 0 && (
              <button className="boton" disabled={ocupado || !totalModelo} onClick={copiarModelo}>
                Empezar copiando la cartera del modelo
              </button>
            )}
            {datos.operaciones.length > 0 && <button className="boton" disabled={ocupado} onClick={deshacer}>Deshacer última operación</button>}
            {datos.operaciones.length > 0 && <button className="boton" disabled={ocupado} onClick={reiniciar}>Empezar de cero</button>}
          </div>
        </div>
      </section>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Posiciones</span>
          <h2 className="seccion-titulo">Lo que tienes ahora</h2>
        </div>
        {filas.length === 0 ? (
          <div className="vacio"><p>Todavía no tienes acciones.</p>
            <p>Compra la primera arriba, o empieza copiando la cartera del modelo.</p></div>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Valor</th><th>Acc.</th><th>Precio</th><th>Total</th><th><T id="peso">Peso</T></th><th>Result.</th><th><T id="nota">Nota modelo</T></th><th></th></tr></thead>
              <tbody>
                {filas.map((f) => {
                  const m = notaModelo[f.t];
                  return (
                    <tr key={f.t}>
                      <td style={{ fontWeight: 600 }}>{f.t}</td>
                      <td>{f.acciones.toLocaleString("es-ES", { maximumFractionDigits: 3 })}</td>
                      <td>{f.precio != null ? eur(f.precio) : "…"}</td>
                      <td style={{ fontWeight: 600 }}>{f.valor != null ? eur(f.valor) : "…"}</td>
                      <td>{f.valor != null ? `${((100 * f.valor) / equity).toFixed(1)}%` : "…"}</td>
                      <td className={f.res != null ? cls(f.res) : ""}>
                        {f.res != null ? <>{pct((100 * f.res) / f.invertido)}<span style={{ opacity: 0.65, fontSize: "0.85em" }}> ({f.res >= 0 ? "+" : ""}{eur(f.res)})</span></> : "…"}
                      </td>
                      <td title={m ? (m.en_cartera ? "El modelo también la tiene" : "En el top 30 del modelo") : "Fuera del top 30 del modelo"}>
                        {m ? `${m.en_cartera ? "● " : ""}${m.nota.toFixed(2)}` : "—"}
                      </td>
                      <td><button className="boton boton--peque" disabled={ocupado} onClick={() => quitar(f.t)}>Quitar</button></td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr className="fila-total"><td colSpan={3}>Liquidez</td><td style={{ fontWeight: 600 }}>{eur(cash)}</td><td colSpan={4} /></tr>
              </tfoot>
            </table>
          </div>
        )}
        <p className="nota" style={{ marginTop: 8 }}>Resultado incluye comisiones de <T id="ibkr">Interactive Brokers</T>. ● = el modelo también la tiene; — = fuera de su top 30.</p>
        {datos.operaciones.length > 0 && <div style={{ marginTop: 20 }}><Grafico puntos={puntos} /></div>}
      </section>

      {Object.keys(modelo.posiciones).length > 0 && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Solo lectura</span>
            <h2 className="seccion-titulo">Cartera del modelo hoy</h2>
            <p className="nota">Para comparar. El modelo la gestiona solo (y la replica en <T id="alpaca">Alpaca paper</T>);
              desde aquí no se puede cambiar.</p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Valor</th><th>Sector</th><th><T id="peso">Peso</T></th><th><T id="nota">Nota</T></th><th>¿La tienes?</th></tr></thead>
              <tbody>
                {Object.entries(modelo.posiciones)
                  .map(([t, a]) => ({ t, v: a * (precios[t]?.ultimo ?? 0) }))
                  .sort((a, b) => b.v - a.v)
                  .map(({ t, v }) => (
                    <tr key={t}>
                      <td style={{ fontWeight: 600 }}>{t}</td>
                      <td>{notaModelo[t]?.sector ?? "—"}</td>
                      <td>{totalModelo ? `${((100 * v) / totalModelo).toFixed(1)}%` : "…"}</td>
                      <td>{notaModelo[t] ? notaModelo[t].nota.toFixed(2) : "—"}</td>
                      <td>{pos[t] ? "Sí" : "No"}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {datos.operaciones.length > 0 && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Historial</span>
            <h2 className="seccion-titulo">Tus operaciones</h2>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Fecha</th><th>Operación</th><th>Valor</th><th>Acc.</th><th>Precio</th><th>Importe</th><th>Comisión</th></tr></thead>
              <tbody>
                {[...datos.operaciones].reverse().slice(0, 50).map((o) => (
                  <tr key={o.id}>
                    <td className="fecha-entrada">{o.fecha}</td>
                    <td className={o.accion === "compra" ? "positivo" : "negativo"}>{o.accion}</td>
                    <td style={{ fontWeight: 600 }}>{o.ticker}</td>
                    <td>{o.acciones.toLocaleString("es-ES", { maximumFractionDigits: 3 })}</td>
                    <td>{eur(o.precio)}</td>
                    <td>{eur(o.importe)}</td>
                    <td>{eur(o.coste)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
