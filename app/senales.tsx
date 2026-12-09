"use client";

import { Termino as T } from "./glosario";
import { useMemo, useState } from "react";
import mf from "../public/data/multifuente.json";
import cal from "../public/data/calendario.json";
import rc from "../public/data/ranking_completo.json";
import { IconoBuscar } from "./iconos";

/* Piezas compartidas del nuevo estilo: tabla de señales del modelo
   multifuente, panel de detalle de una acción y mini calendario. */

export type Fila = {
  ticker: string; sector: string; nota: number; en_cartera: boolean;
  peso_objetivo: number; fuentes: Record<string, number | null>;
  a_favor?: string[]; en_contra?: string[]; proximos_resultados?: string | null;
  precios?: [string, number][]; puesto?: number;
};

export const datosMF = mf as unknown as {
  es_demo?: boolean; capital_inicial: number; equity: number; rentabilidad: number;
  rentabilidad_spy: number; posiciones: Record<string, number>; ranking: Fila[];
  pesos_fuentes: Record<string, number>; fecha_datos: string;
  historico: { fecha: string; equity: number; spy: number }[];
  operaciones: { fecha: string; ticker: string; accion: string; importe: number }[];
  config?: { n?: number; retener?: number; etiqueta?: string; supera_criterio?: boolean };
};
datosMF.ranking.forEach((x, i) => { if (x.puesto == null) x.puesto = i + 1; });

/* Ranking completo (~500 valores) que exporta el motor, si ya existe.
   Las 30 primeras filas de multifuente.json traen además precios y ficha. */
export const rankingCompleto = rc as unknown as {
  fecha_datos: string | null; n_cartera: number; retener: number; filas: Fila[];
};
export function filasCompletas(): Fila[] {
  const ficha = new Map(datosMF.ranking.map((x) => [x.ticker, x]));
  const base = rankingCompleto.filas?.length ? rankingCompleto.filas : datosMF.ranking;
  return base.map((x, i) => {
    const plano = x as unknown as Record<string, number | null>;
    const fuentes = x.fuentes ?? Object.fromEntries(
      ["tendencia", "calidad", "resultados", "valoracion"].map((k) => [k, plano[k] ?? null]));
    return { ...x, fuentes, ...(ficha.get(x.ticker) ?? {}), puesto: x.puesto ?? i + 1 };
  });
}

export const NOMBRES: Record<string, string> = {
  tendencia: "Tendencia", calidad: "Calidad", resultados: "Resultados y analistas",
  valoracion: "Valoración", directivos: "Directivos (sombra)",
  estabilidad: "Baja volatilidad (sombra)", sorpresa_sec: "Sorpresa BPA SEC (sombra)",
  reaccion_resultados: "Reacción a resultados (sombra)", maximo_52s: "Cerca del máximo anual (sombra)",
  precio_objetivo: "Precio objetivo analistas (sombra)",
  casas_buenas: "Casas de análisis con buen historial (sombra)",
  cortos: "Posiciones bajistas FINRA (sombra)",
  rentabilidad_bruta: "Rentabilidad bruta sola (sombra)",
  inversores_13f: "Grandes inversores value, 13F (sombra)",
  pead_volumen: "Tras resultados con volumen alto (sombra)",
};

const SECTORES: Record<string, string> = {
  "Energy": "Energía", "Financials": "Finanzas", "Financial Services": "Finanzas",
  "Information Technology": "Tecnología", "Technology": "Tecnología",
  "Health Care": "Salud", "Healthcare": "Salud", "Industrials": "Industria",
  "Consumer Discretionary": "Consumo discrecional", "Consumer Cyclical": "Consumo discrecional",
  "Consumer Staples": "Consumo básico", "Consumer Defensive": "Consumo básico",
  "Utilities": "Servicios públicos", "Real Estate": "Inmobiliario",
  "Materials": "Materiales", "Basic Materials": "Materiales",
  "Communication Services": "Comunicaciones",
};
export const sector = (s: string) => SECTORES[s] ?? s;

export const pct = (n: number, dec = 1) => `${n >= 0 ? "+" : ""}${n.toFixed(dec).replace(".", ",")}%`;
export const cls = (n: number) => (n >= 0 ? "positivo" : "negativo");
export const eur = (n: number) =>
  n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num2 = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const hoy = () => new Date().toISOString().slice(0, 10);
const diasHasta = (f: string) =>
  Math.round((new Date(f + "T12:00:00").getTime() - Date.now()) / 86400000);
const diaCorto = (f: string) =>
  new Date(f + "T12:00:00").toLocaleDateString("es-ES", { day: "2-digit", month: "short" });

/* Variación entre el último precio y el de hace n sesiones */
function variacion(p: [string, number][] | undefined, n: number): number | null {
  if (!p || p.length < 2) return null;
  const ult = p[p.length - 1][1];
  const ant = p[Math.max(0, p.length - 1 - n)][1];
  return ant ? ((ult - ant) / ant) * 100 : null;
}

function colorTicker(t: string) {
  let h = 0;
  for (const c of t) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h} 55% 42%)`;
}

export function Activo({ ticker, sub }: { ticker: string; sub?: string }) {
  return (
    <div className="activo">
      <span className="activo-logo" style={{ background: colorTicker(ticker) }}>{ticker.slice(0, 3)}</span>
      <div>
        <div className="activo-nombre">{ticker}</div>
        {sub && <div className="activo-sector">{sub}</div>}
      </div>
    </div>
  );
}

/* Señal = hacia dónde apunta la nota combinada de las fuentes */
export function PastillaSenal({ nota }: { nota: number }) {
  if (nota >= 0.5) return <span className="pastilla pastilla--verde">Muy favorable</span>;
  if (nota > 0) return <span className="pastilla pastilla--azul">Favorable</span>;
  return <span className="pastilla pastilla--rojo">Desfavorable</span>;
}

export function PastillaEstado({ x }: { x: Fila }) {
  const d = x.proximos_resultados ? diasHasta(x.proximos_resultados) : null;
  if (d !== null && d >= 0 && d <= 14)
    return <span className="pastilla pastilla--ambar">Resultados en {d} d</span>;
  if (x.en_cartera) return <span className="pastilla pastilla--verde">En cartera</span>;
  return <span className="pastilla pastilla--gris">Vigilando</span>;
}

function colorNota(n: number) {
  return n >= 0.5 ? "var(--menta)" : n > 0 ? "var(--azul)" : "var(--coral)";
}

/* ------------------------------------------------------------------ */
/*  Tabla de señales                                                   */
/* ------------------------------------------------------------------ */

type Filtro = "todas" | "cartera" | "vigilando";

export function TablaSenales({ filas, elegida, onElegir, titulo = "Señales del modelo", limite = 30 }: {
  filas: Fila[]; elegida: string | null; onElegir: (t: string) => void; titulo?: string; limite?: number;
}) {
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [texto, setTexto] = useState("");
  const enCartera = filas.filter((x) => x.en_cartera).length;

  const visibles = useMemo(() => {
    const q = texto.trim().toLowerCase();
    return filas
      .filter((x) => filtro === "todas" || (filtro === "cartera" ? x.en_cartera : !x.en_cartera))
      .filter((x) => !q || x.ticker.toLowerCase().includes(q) || sector(x.sector).toLowerCase().includes(q)
        || x.sector.toLowerCase().includes(q))
      .slice(0, limite);
  }, [filas, filtro, texto, limite]);

  const botones: [Filtro, string][] = [
    ["todas", `Todas (${filas.length})`],
    ["cartera", `En cartera (${enCartera})`],
    ["vigilando", `Vigilando (${filas.length - enCartera})`],
  ];

  return (
    <section className="seccion">
      <div className="caja-cabecera">
        <span className="caja-titulo">{titulo}</span>
        <label className="buscador">
          <IconoBuscar />
          <input value={texto} onChange={(e) => setTexto(e.target.value)}
                 placeholder="Buscar acción o sector…" aria-label="Buscar acción o sector" />
        </label>
      </div>
      <div className="filtros" style={{ marginBottom: 14 }}>
        {botones.map(([id, et]) => (
          <button key={id} className={`filtro ${filtro === id ? "filtro--activo" : ""}`}
                  onClick={() => setFiltro(id)}>{et}</button>
        ))}
      </div>

      <div className="desplazable">
        <table className="tabla">
          <thead>
            <tr>
              <th>Acción</th><th><T id="senal">Señal</T></th><th><T id="nota">Nota</T></th><th>Precio</th>
              <th>1 mes</th><th>1 año</th><th>Resultados</th><th>Estado</th>
            </tr>
          </thead>
          <tbody>
            {visibles.map((x) => {
              const ult = x.precios?.length ? x.precios[x.precios.length - 1][1] : null;
              const m1 = variacion(x.precios, 21);
              const a1 = variacion(x.precios, 400);
              return (
                <tr key={x.ticker}
                    className={`fila-senal ${elegida === x.ticker ? "fila-senal--activa" : ""}`}
                    onClick={() => onElegir(x.ticker)}>
                  <td><Activo ticker={x.ticker} sub={sector(x.sector)} /></td>
                  <td><PastillaSenal nota={x.nota} /></td>
                  <td>
                    <span style={{ fontWeight: 600 }}>{num2(x.nota)}</span>
                    <div className="barra-nota">
                      <span style={{ width: `${Math.min(100, Math.abs(x.nota) * 100)}%`, background: colorNota(x.nota) }} />
                    </div>
                  </td>
                  <td style={{ fontWeight: 600 }}>{ult != null ? `${num2(ult)} $` : "—"}</td>
                  <td>{m1 != null ? <span className={`variacion ${cls(m1)}`}>{pct(m1)}</span> : "—"}</td>
                  <td>{a1 != null ? <span className={`variacion ${cls(a1)}`}>{pct(a1)}</span> : "—"}</td>
                  <td className="fecha-entrada">{x.proximos_resultados ? diaCorto(x.proximos_resultados) : "—"}</td>
                  <td><PastillaEstado x={x} /></td>
                </tr>
              );
            })}
            {visibles.length === 0 && (
              <tr><td colSpan={8} className="nota">Ninguna acción coincide con el filtro.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="nota" style={{ marginTop: 12 }}>Pulsa una fila para ver su análisis.</p>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Panel de detalle                                                   */
/* ------------------------------------------------------------------ */

function GraficoPrecio({ precios }: { precios: [string, number][] }) {
  const W = 340, H = 150, P = 6;
  const v = precios.map((p) => p[1]);
  const min = Math.min(...v), max = Math.max(...v), rango = max - min || 1;
  const x = (i: number) => P + (i / (v.length - 1)) * (W - 2 * P);
  const y = (n: number) => H - P - ((n - min) / rango) * (H - 2 * P);
  const linea = v.map((n, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" ");
  const area = `${linea} L${x(v.length - 1).toFixed(1)},${H} L${x(0).toFixed(1)},${H} Z`;
  const sube = v[v.length - 1] >= v[0];
  const color = sube ? "#22c55e" : "#f05252";
  return (
    <div className="detalle-grafico">
      <svg viewBox={`0 0 ${W} ${H}`} role="img"
           aria-label={`Precio del último año, de ${min.toFixed(2)} a ${max.toFixed(2)}`}>
        <defs>
          <linearGradient id="relleno-detalle" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.28" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map((f) => (
          <line key={f} x1="0" x2={W} y1={H * f} y2={H * f} stroke="#22324d" strokeDasharray="3 4" strokeWidth="1" />
        ))}
        <path d={area} fill="url(#relleno-detalle)" />
        <path d={linea} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" />
        <circle cx={x(v.length - 1)} cy={y(v[v.length - 1])} r="3.5" fill={color} />
      </svg>
      <div className="orden-fila" style={{ marginTop: 6 }}>
        <span className="nota">mín. {num2(min)} $</span>
        <span className="nota">máx. {num2(max)} $</span>
      </div>
    </div>
  );
}

export function DetalleSenal({ x }: { x: Fila | undefined }) {
  if (!x) {
    return (
      <section className="seccion">
        <span className="caja-titulo">Análisis de la acción</span>
        <p className="nota" style={{ marginTop: 8 }}>Elige una acción de la tabla para ver su análisis.</p>
      </section>
    );
  }
  const ult = x.precios?.length ? x.precios[x.precios.length - 1][1] : null;
  const a1 = variacion(x.precios, 400);
  const fuentes = Object.entries(x.fuentes).filter(([, v]) => v != null) as [string, number][];
  const dRes = x.proximos_resultados ? diasHasta(x.proximos_resultados) : null;

  return (
    <section className="seccion">
      <div className="caja-cabecera" style={{ marginBottom: 12 }}>
        <span className="caja-titulo">Análisis de la acción</span>
      </div>
      <div className="detalle-cabecera">
        <Activo ticker={x.ticker} sub={sector(x.sector)} />
        <PastillaSenal nota={x.nota} />
      </div>
      {ult != null && (
        <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 10 }}>
          <span className="detalle-precio">{num2(ult)} $</span>
          {a1 != null && <span className={`variacion ${cls(a1)}`}>{pct(a1)} en un año</span>}
        </div>
      )}
      {x.precios && x.precios.length > 1 && <GraficoPrecio precios={x.precios} />}

      <div className="datos-par">
        <div><span className="campo-etiqueta"><T id="nota">Nota del modelo</T></span>
          <span className="campo-valor" style={{ color: colorNota(x.nota) }}>{num2(x.nota)}</span></div>
        <div><span className="campo-etiqueta"><T id="peso">Peso en la cartera fantasma</T></span>
          <span className="campo-valor">{x.peso_objetivo ? `${(100 * x.peso_objetivo).toFixed(1).replace(".", ",")}%` : "No está"}</span></div>
        <div><span className="campo-etiqueta">Próximos resultados</span>
          <span className="campo-valor">{x.proximos_resultados ? diaCorto(x.proximos_resultados) : "Sin fecha"}</span></div>
        <div><span className="campo-etiqueta">Horizonte</span>
          <span className="campo-valor">Semanas a meses</span></div>
      </div>

      <div className="detalle-bloque">
        <div className="detalle-bloque-titulo">Por qué esta nota</div>
        <p className="nota">Lo que dicen las fuentes a favor y en contra.</p>
        <div className="chips">
          {(x.a_favor ?? []).map((t) => <span key={t} className="chip chip--verde">+ {t}</span>)}
          {(x.en_contra ?? []).map((t) => <span key={t} className="chip chip--rojo">− {t}</span>)}
          {!(x.a_favor ?? []).length && !(x.en_contra ?? []).length &&
            <span className="nota">Ninguna fuente destaca.</span>}
        </div>
      </div>

      <div className="detalle-bloque">
        <div className="detalle-bloque-titulo"><T id="fuente">Puntuación de cada fuente</T></div>
        <p className="nota">De −1 (en contra) a +1 (a favor). Las marcadas «sombra» aún no cuentan en la nota.</p>
        <div style={{ marginTop: 8 }}>
          {fuentes.map(([f, v]) => (
            <div className="fuente-fila" key={f}>
              <span>{["tendencia", "calidad", "resultados", "valoracion"].includes(f) ? <T id={f}>{NOMBRES[f]}</T> : f in NOMBRES ? <T id="sombra">{NOMBRES[f]}</T> : f}</span>
              <span className="fuente-barra">
                <span style={{
                  left: v >= 0 ? "50%" : `${50 + v * 50}%`, width: `${Math.abs(v) * 50}%`,
                  background: v >= 0 ? "var(--menta)" : "var(--coral)",
                }} />
              </span>
              <span className={`fuente-valor ${cls(v)}`}>{num2(v)}</span>
            </div>
          ))}
        </div>
      </div>

      {dRes !== null && dRes >= 0 && dRes <= 21 && (
        <div className="aviso" style={{ marginTop: 16 }}>
          <strong>Resultados en {dRes} días.</strong> Publicar resultados suele mover mucho
          el precio: evita abrir una posición nueva en los días previos.
        </div>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Mini calendario                                                    */
/* ------------------------------------------------------------------ */

type ResCal = { ticker: string; nombre: string | null; fecha: string; hora: string | null;
  en_cartera: boolean; en_ranking: boolean };
const C = cal as unknown as { actualizado: string | null;
  resultados: ResCal[]; macro: { fecha: string; evento: string; hora: string }[] };

export function MiniCalendario({ onVerTodo, max = 5 }: { onVerTodo?: () => void; max?: number }) {
  const h = hoy();
  const eventos = [
    ...C.macro.filter((m) => m.fecha >= h).map((m) => ({ fecha: m.fecha, texto: m.evento, sub: m.hora, tipo: "macro" })),
    ...C.resultados.filter((r) => r.fecha >= h && (r.en_cartera || r.en_ranking)).map((r) => ({
      fecha: r.fecha, texto: `Resultados de ${r.ticker}`,
      sub: `${r.en_cartera ? "En cartera" : "En el ranking"}${r.hora ? ` · ${r.hora}` : ""}`, tipo: "res",
    })),
  ].sort((a, b) => a.fecha.localeCompare(b.fecha)).slice(0, max);

  return (
    <section className="seccion">
      <div className="caja-cabecera">
        <span className="caja-titulo">Próximos eventos</span>
        {onVerTodo && <button className="enlace-boton" onClick={onVerTodo}>Ver calendario →</button>}
      </div>
      {eventos.length === 0 ? (
        <p className="nota">No hay citas próximas para tus valores.</p>
      ) : eventos.map((e, i) => {
        const dt = new Date(e.fecha + "T12:00:00");
        return (
          <div className="evento" key={i}>
            <div className="evento-fecha">
              <div className="evento-dia">{dt.getDate()}</div>
              <div className="evento-mes">{dt.toLocaleDateString("es-ES", { month: "short" }).replace(".", "")}</div>
            </div>
            <div>
              <div className="evento-texto">{e.texto}</div>
              <div className="evento-sub">
                {e.tipo === "macro" && <span className="pastilla pastilla--ambar pastilla--sin-punto" style={{ fontSize: 10.5, padding: "0 7px", marginRight: 6 }}>macro</span>}
                {e.sub}
              </div>
            </div>
          </div>
        );
      })}
    </section>
  );
}
