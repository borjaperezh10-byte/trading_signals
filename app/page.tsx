"use client";

import { useEffect, useState } from "react";
import datos from "../public/data/results.json";
import mfDatos from "../public/data/multifuente.json";
import VistaMultifuente, { retornoMultifuente } from "./multifuente";
import { VistaVersiones, VistaFuentes } from "./historial";
import VistaCalendario from "./calendario";
import VistaCartera from "./cartera";
import { datosMF, TablaSenales, DetalleSenal, MiniCalendario } from "./senales";
import {
  IconoInicio, IconoCartera, IconoSenales, IconoTendencia, IconoCalendario,
  IconoHistorial, IconoFuentes, IconoInfo, IconoRayo,
} from "./iconos";
import type { Resultados, Cartera } from "../lib/tipos";

const r = datos as unknown as Resultados;

/* ------------------------------------------------------------------ */
/*  Utilidades de formato                                              */
/* ------------------------------------------------------------------ */

const eur = (n: number) =>
  n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const acc = (n: number) =>
  n.toLocaleString("es-ES", { maximumFractionDigits: 2 });

const signo = (n: number) => (n >= 0 ? "+" : "");
const clase = (n: number) => (n >= 0 ? "positivo" : "negativo");
const p2 = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const fecha = (s: string) =>
  new Date(s).toLocaleDateString("es-ES", { day: "2-digit", month: "short" });

const fechaLarga = (s: string) =>
  new Date(s).toLocaleDateString("es-ES", {
    day: "2-digit", month: "short", year: "2-digit" });

const diasDesde = (s: string) =>
  Math.max(0, Math.round((Date.now() - new Date(s).getTime()) / 86400000));

/* ------------------------------------------------------------------ */
/*  Curva de equity dibujada como SVG, sin librerías                   */
/* ------------------------------------------------------------------ */

function Curva({ puntos, color }: { puntos: { d: string; v: number }[]; color: string }) {
  if (puntos.length < 2) {
    return <p className="nota">Se dibujará cuando haya al menos dos días de historial.</p>;
  }
  const W = 800, H = 200, P = 8;
  const vals = puntos.map((p) => p.v);
  const min = Math.min(...vals), max = Math.max(...vals);
  const rango = max - min || 1;
  const x = (i: number) => (i / (puntos.length - 1)) * (W - P * 2) + P;
  const y = (v: number) => H - P - ((v - min) / rango) * (H - P * 2);
  const linea = puntos.map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
  const area = `${linea} L${x(puntos.length - 1).toFixed(1)},${H} L${x(0).toFixed(1)},${H} Z`;

  return (
    <div className="grafico">
      <svg viewBox={`0 0 ${W} ${H}`} role="img"
           aria-label={`Evolución del capital de ${eur(min)} a ${eur(max)}`}>
        <defs>
          <linearGradient id="relleno" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.18" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={area} fill="url(#relleno)" />
        <path d={linea} fill="none" stroke={color} strokeWidth="1.75"
              strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      <div className="orden-fila" style={{ marginTop: 10 }}>
        <span className="dato nota">{fecha(puntos[0].d)} · {eur(puntos[0].v)}</span>
        <span className="dato nota">{fecha(puntos[puntos.length - 1].d)} · {eur(puntos[puntos.length - 1].v)}</span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */

function BloqueCartera({ c, nota }: { c: Cartera; nota: string }) {
  return (
    <div className="panel panel--activo">
      <div className={`panel-cifra ${clase(c.retorno_pct)}`}>
        {signo(c.retorno_pct)}{c.retorno_pct}%
      </div>
      <p className="nota">
        {eur(c.equity)} · liquidez {eur(c.cash)} · {c.posiciones.length} abiertas
      </p>
      <p className="nota" style={{ marginTop: 6 }}>{nota}</p>

      {c.posiciones.length > 0 && (
        <div className="desplazable" style={{ marginTop: 20 }}>
          <table className="tabla">
            <thead>
              <tr>
                <th>Valor</th><th>Entrada</th><th>Acc.</th>
                <th>Compra</th><th>Actual</th><th>Total</th>
                <th>Stop</th><th>Result.</th>
              </tr>
            </thead>
            <tbody>
              {c.posiciones.map((p) => {
                const total = p.precio_actual * p.acciones;
                const invertido = p.precio * p.acciones;
                return (
                  <tr key={p.ticker}>
                    <td style={{ fontWeight: 600 }}>{p.ticker}</td>
                    <td className="fecha-entrada">
                      {fechaLarga(p.fecha)}
                      <span style={{ opacity: 0.6 }}> · {diasDesde(p.fecha)}d</span>
                    </td>
                    <td>{acc(p.acciones)}</td>
                    <td>{eur(p.precio)}</td>
                    <td>{eur(p.precio_actual)}</td>
                    <td style={{ fontWeight: 600 }}>{eur(total)}</td>
                    <td className={p.stop > 0 ? "negativo" : ""}>
                      {p.stop > 0 ? eur(p.stop) : "—"}
                    </td>
                    <td className={clase(p.pnl_pct)}>
                      {signo(p.pnl_pct)}{p.pnl_pct}%
                      <span style={{ opacity: 0.65, fontSize: "0.85em" }}>
                        {" "}({signo(total - invertido)}{eur(total - invertido)})
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="fila-total">
                <td colSpan={5}>Invertido</td>
                <td style={{ fontWeight: 600 }}>
                  {eur(c.posiciones.reduce((a, p) => a + p.precio_actual * p.acciones, 0))}
                </td>
                <td colSpan={2} style={{ color: "var(--apagado)" }}>
                  + {eur(c.cash)} en liquidez
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      {c.curva.length >= 2 && (
        <div style={{ marginTop: 20 }}>
          <Curva puntos={c.curva} color={c.retorno_pct >= 0 ? "#22c55e" : "#f05252"} />
        </div>
      )}

      {c.cerradas.length > 0 && (
        <div style={{ marginTop: 24 }}>
          <span className="epigrafe">Cerradas recientemente</span>
          <div className="desplazable" style={{ marginTop: 10 }}>
            <table className="tabla">
              <thead>
                <tr>
                  <th>Valor</th><th>Entrada</th><th>Salida</th><th>Acc.</th>
                  <th>Compra</th><th>Venta</th><th>Result.</th>
                  <th>Días</th><th>Motivo</th>
                </tr>
              </thead>
              <tbody>
                {c.cerradas.slice(0, 10).map((x, i) => (
                  <tr key={`${x.ticker}-${i}`}>
                    <td style={{ fontWeight: 600 }}>{x.ticker}</td>
                    <td className="fecha-entrada">{fechaLarga(x.entrada_fecha)}</td>
                    <td className="fecha-entrada">{fechaLarga(x.salida_fecha)}</td>
                    <td>{acc(x.acciones ?? 0)}</td>
                    <td>{eur(x.entrada)}</td>
                    <td>{eur(x.salida)}</td>
                    <td className={clase(x.pnl_pct)}>
                      {signo(x.pnl_pct)}{x.pnl_pct}%
                      <span style={{ opacity: 0.65, fontSize: "0.85em" }}>
                        {" "}({signo(x.pnl)}{eur(x.pnl)})
                      </span>
                    </td>
                    <td>{x.dias}</td>
                    <td style={{ color: "var(--apagado)" }}>{x.motivo}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Estado de la bolsa de Nueva York (abierta / cerrada), según la     */
/*  hora de Nueva York. No tiene en cuenta festivos.                   */
/* ------------------------------------------------------------------ */

function useBolsaAbierta(): boolean | null {
  const [abierta, setAbierta] = useState<boolean | null>(null);
  useEffect(() => {
    const calcular = () => {
      const ny = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" }));
      const dia = ny.getDay();
      const min = ny.getHours() * 60 + ny.getMinutes();
      setAbierta(dia >= 1 && dia <= 5 && min >= 570 && min < 960);
    };
    calcular();
    const t = setInterval(calcular, 60000);
    return () => clearInterval(t);
  }, []);
  return abierta;
}

/* Mini gráfico de línea para las tarjetas KPI */
function Chispa({ valores, color }: { valores: number[]; color: string }) {
  if (valores.length < 2) return null;
  const W = 110, H = 44, P = 3;
  const min = Math.min(...valores), max = Math.max(...valores), rango = max - min || 1;
  const x = (i: number) => P + (i / (valores.length - 1)) * (W - 2 * P);
  const y = (v: number) => H - P - ((v - min) / rango) * (H - 2 * P);
  const d = valores.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg className="kpi-chispa" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      <path d={d} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={x(valores.length - 1)} cy={y(valores[valores.length - 1])} r="3" fill={color} />
    </svg>
  );
}

/* ------------------------------------------------------------------ */
/*  Menú lateral                                                       */
/*                                                                      */
/*  Añadir una estrategia nueva el día de mañana = añadir una entrada  */
/*  aquí (id, etiqueta, icono y retorno para el badge) y una rama en   */
/*  el bloque de contenido. Nada más cambia.                           */
/* ------------------------------------------------------------------ */

type VistaId = "resumen" | "cartera" | "momentum" | "multifuente" | "calendario" | "versiones" | "fuentes";

function Pagina() {
  const [vista, setVista] = useState<VistaId>("resumen");
  const [elegida, setElegida] = useState<string | null>(datosMF.ranking[0]?.ticker ?? null);
  const bolsaAbierta = useBolsaAbierta();
  const { regimen } = r;
  const momentum = r.cartera_momentum;
  const mf = datosMF;
  const retMF = retornoMultifuente();

  const items: { id: VistaId; etiqueta: string; icono: JSX.Element; retorno?: number }[] = [
    { id: "resumen", etiqueta: "Panel principal", icono: <IconoInicio /> },
    { id: "multifuente", etiqueta: "Multifuente", icono: <IconoSenales />, retorno: retMF },
    { id: "cartera", etiqueta: "Mi cartera", icono: <IconoCartera /> },
    ...(momentum ? [{ id: "momentum" as VistaId, etiqueta: "Momentum", icono: <IconoTendencia />, retorno: momentum.retorno_pct }] : []),
    { id: "calendario", etiqueta: "Calendario", icono: <IconoCalendario /> },
    { id: "versiones", etiqueta: "Versiones", icono: <IconoHistorial /> },
    { id: "fuentes", etiqueta: "Fuentes", icono: <IconoFuentes /> },
  ];

  /* Posición del SPY respecto a su media de 200 sesiones, de −10% a +10%,
     convertida a la escala 0-100 del medidor */
  const marcaMedidor = Math.max(2, Math.min(98, 50 + regimen.distancia_pct * 5));
  const diferenciaSpy = mf.rentabilidad - mf.rentabilidad_spy;
  const curvaMF = mf.historico.map((h) => h.equity);
  const favorables = mf.ranking.filter((x) => x.en_cartera && x.nota > 0).length;
  const nPos = Object.keys(mf.posiciones).length;

  return (
    <div className="app">
      {/* ---------- Barra lateral ---------- */}
      <aside className="lateral">
        <div className="lateral-marca">
          <img src="/marca/nextrade-simbolo.png" alt="" width={40} height={40} />
          <div>
            <div className="lateral-nombre">Nex<span className="titulo-acento">Trade</span></div>
            <div className="lateral-lema">Señales de inversión</div>
          </div>
        </div>
        <nav className="nav" aria-label="Secciones">
          {items.map((it) => (
            <button key={it.id}
                    className={`nav-item ${vista === it.id ? "nav-item--activo" : ""}`}
                    aria-current={vista === it.id ? "page" : undefined}
                    onClick={() => setVista(it.id)}>
              {it.icono}
              <span className="nav-texto">{it.etiqueta}</span>
              {it.retorno !== undefined && (
                <span className={`nav-badge ${clase(it.retorno)}`}>
                  {signo(it.retorno)}{it.retorno.toLocaleString("es-ES", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%
                </span>
              )}
            </button>
          ))}
        </nav>
        <div className="lateral-pie">
          <strong>Cartera fantasma</strong>
          Dinero ficticio, precios reales. {r.universo} valores del S&amp;P 500 y Nasdaq 100.
        </div>
      </aside>

      <div className="principal">
        {/* ---------- Cabecera con estado del mercado ---------- */}
        <header className="barra">
          <div className="barra-grupo">
            <span className={`estado ${regimen.alcista ? "estado--verde" : "estado--rojo"}`}
                  title={`SPY ${eur(regimen.spy)} · media de 200 sesiones ${eur(regimen.sma200)}`}>
              <span className={`punto ${regimen.alcista ? "punto--activo" : "punto--parado"}`} />
              <span>
                {regimen.alcista ? "Mercado alcista" : "Mercado bajista"} · SPY{" "}
                <span className={clase(regimen.distancia_pct)}>{Math.abs(regimen.distancia_pct).toLocaleString("es-ES")}%</span>
                {" "}{regimen.distancia_pct >= 0 ? "por encima" : "por debajo"} de su media de 200 sesiones
              </span>
            </span>
            {bolsaAbierta !== null && (
              <span className="estado">
                <span className={`punto ${bolsaAbierta ? "punto--activo" : "punto--parado"}`} />
                Bolsa de Nueva York {bolsaAbierta ? "abierta" : "cerrada"}
              </span>
            )}
          </div>
          <div className="barra-meta">
            Datos del <b>{r.fecha_datos}</b><br />
            Actualizado {new Date(r.generado).toLocaleString("es-ES", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}
          </div>
        </header>

        <main className="cuerpo">
          {r.es_demo && (
            <div className="aviso">
              <strong>Datos de ejemplo.</strong> Lanza el flujo <em>Señales diarias</em> desde
              la pestaña Actions de GitHub para sustituirlos por datos reales de mercado.
            </div>
          )}

        {/* ---------- Contenido ---------- */}
        <div className="contenido">

          {vista === "resumen" && (
            <>
              <div className="kpis">
                <button className="kpi" onClick={() => setVista("multifuente")}>
                  <span className="kpi-titulo">Cartera fantasma del modelo <IconoInfo /></span>
                  {mf.es_demo ? (
                    <span className="kpi-sub" style={{ marginTop: 10 }}>Empieza con la primera ejecución.</span>
                  ) : (
                    <div className="kpi-fila">
                      <div>
                        <div className={`kpi-cifra ${clase(mf.rentabilidad)}`}>{signo(mf.rentabilidad)}{p2(mf.rentabilidad)}%</div>
                        <div className="kpi-sub">{eur(mf.equity)} € de {eur(mf.capital_inicial)} €</div>
                      </div>
                      <Chispa valores={curvaMF} color={mf.rentabilidad >= 0 ? "#22c55e" : "#f05252"} />
                    </div>
                  )}
                </button>

                <div className="kpi">
                  <span className="kpi-titulo">Frente al SPY <IconoTendencia /></span>
                  <div className={`kpi-cifra ${clase(diferenciaSpy)}`}>
                    {signo(diferenciaSpy)}{p2(diferenciaSpy)} puntos
                  </div>
                  <div className="kpi-sub">
                    SPY en el mismo periodo: {signo(mf.rentabilidad_spy)}{p2(mf.rentabilidad_spy)}%
                  </div>
                </div>

                <div className="kpi">
                  <span className="kpi-titulo">Posiciones abiertas <IconoRayo /></span>
                  <div className="kpi-cifra">{nPos}</div>
                  <span className="kpi-chip">{favorables} con nota favorable · rebalanceo mensual</span>
                </div>

                <div className="kpi">
                  <span className="kpi-titulo">Tendencia del mercado <IconoInfo /></span>
                  <div className={`kpi-cifra ${regimen.alcista ? "positivo" : "negativo"}`}>
                    {regimen.alcista ? "Alcista" : "Bajista"}
                  </div>
                  <div className="medidor" aria-hidden="true">
                    <span className="medidor-marca" style={{ left: `${marcaMedidor}%` }} />
                  </div>
                  <div className="kpi-sub" style={{ marginTop: 8 }}>
                    SPY {eur(regimen.spy)} · media 200 sesiones {eur(regimen.sma200)}
                  </div>
                </div>

                {momentum && (
                  <button className="kpi" onClick={() => setVista("momentum")}>
                    <span className="kpi-titulo">Momentum <IconoTendencia /></span>
                    <div className={`kpi-cifra ${clase(momentum.retorno_pct)}`}>
                      {signo(momentum.retorno_pct)}{p2(momentum.retorno_pct)}%
                    </div>
                    <div className="kpi-sub">{eur(momentum.equity)} € · {momentum.posiciones.length} abiertas</div>
                  </button>
                )}
              </div>

              {mf.ranking.length > 0 ? (
                <div className="tablero">
                  <TablaSenales filas={mf.ranking} elegida={elegida} onElegir={setElegida} />
                  <div className="columna-detalle">
                    <DetalleSenal x={mf.ranking.find((x) => x.ticker === elegida)} />
                    <MiniCalendario onVerTodo={() => setVista("calendario")} />
                  </div>
                </div>
              ) : (
                <div className="tablero">
                  <section className="seccion">
                    <div className="vacio"><p>Las señales aparecerán tras la primera ejecución del modelo.</p></div>
                  </section>
                  <div className="columna-detalle">
                    <MiniCalendario onVerTodo={() => setVista("calendario")} />
                  </div>
                </div>
              )}

              <p className="nota" style={{ marginTop: 16 }}>
                {(mfDatos as unknown as { config?: { supera_criterio?: boolean } }).config?.supera_criterio
                  ? "El modelo supera su criterio en el backtest (batir al SPY con menos caída), pero aún debe confirmarlo en la cartera fantasma durante unos meses: sus señales son para observar y practicar, todavía no para dinero real."
                  : "El modelo aún no ha superado su criterio (batir al SPY con menos caída): sus señales son para observar, no para operar."}
              </p>
            </>
          )}

          {vista === "momentum" && momentum && (
            <section className="seccion" style={{ marginTop: 0 }}>
              <div className="seccion-cabecera">
                <span className="epigrafe">Estrategia mensual</span>
                <h2 className="seccion-titulo">Momentum</h2>
                <p className="nota">
                  Mantiene los 10 valores más fuertes por rentabilidad a 12 meses
                  (ignorando el último mes). Rebalanceo cada ~30 días.
                  {momentum.ultimo_rebalanceo && (
                    <> Último rebalanceo: {fechaLarga(momentum.ultimo_rebalanceo)}.</>
                  )}
                </p>
              </div>

              {r.top_momentum && r.top_momentum.length > 0 && (
                <div style={{ marginBottom: 28 }}>
                  <span className="epigrafe">Ranking de fuerza actual</span>
                  <p className="nota" style={{ marginTop: 8 }}>
                    Se aplicará en el próximo rebalanceo, no de inmediato.
                  </p>
                  <p className="dato" style={{ marginTop: 10, lineHeight: 2 }}>
                    {r.top_momentum.map((t, i) => (
                      <span key={t}>
                        <span style={{ color: "var(--apagado)" }}>{i + 1}.</span> {t}
                        {i < r.top_momentum!.length - 1 ? "   " : ""}
                      </span>
                    ))}
                  </p>
                </div>
              )}

              <span className="epigrafe">Cartera fantasma</span>
              <div style={{ marginTop: 14 }}>
                <BloqueCartera c={momentum} nota="Se ajusta solo en cada rebalanceo mensual." />
              </div>
            </section>
          )}

          {vista === "cartera" && <VistaCartera />}
          {vista === "multifuente" && <VistaMultifuente />}
          {vista === "calendario" && <VistaCalendario />}
          {vista === "versiones" && <VistaVersiones />}
          {vista === "fuentes" && <VistaFuentes />}

        </div>

      <footer className="pie">
        <p>
          Actualizado el {new Date(r.generado).toLocaleString("es-ES")}. El motor se ejecuta
          de lunes a viernes a las 22:30, tras el cierre del mercado americano.
        </p>
        <p style={{ marginTop: 10 }}>
          Herramienta de uso personal. No es asesoramiento financiero. Los resultados históricos
          no anticipan los futuros y operar en bolsa puede acarrear la pérdida del capital.
        </p>
      </footer>
        </main>
      </div>
    </div>
  );
}

export default Pagina;
