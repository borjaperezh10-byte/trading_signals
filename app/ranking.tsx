"use client";

import { Termino as T } from "./glosario";
import { useMemo, useState } from "react";
import {
  datosMF as mf, rankingCompleto, filasCompletas, DetalleSenal, Activo, sector, cls,
  type Fila,
} from "./senales";
import { IconoBuscar } from "./iconos";

/* Pestaña Ranking: todos los valores del S&P 500 ordenados por la nota del
   modelo, con las 4 notas activas y la zona en la que cae cada uno. */

type Zona = "compra" | "retencion" | "fuera";
const ACTIVAS: [string, string][] = [
  ["tendencia", "Tend."], ["calidad", "Cal."], ["resultados", "Result."], ["valoracion", "Valor."],
];
const num2 = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function VistaRanking() {
  const filas = useMemo(() => filasCompletas(), []);
  const n = rankingCompleto.filas?.length ? rankingCompleto.n_cartera : (mf.config?.n ?? 10);
  const ret = rankingCompleto.filas?.length ? rankingCompleto.retener : (mf.config?.retener ?? 2);
  const limiteRet = n * ret;
  const zona = (p: number): Zona => (p <= n ? "compra" : p <= limiteRet ? "retencion" : "fuera");

  const [filtro, setFiltro] = useState<"todas" | Zona | "cartera">("todas");
  const [texto, setTexto] = useState("");
  const [mostrar, setMostrar] = useState(50);
  const [elegida, setElegida] = useState<string | null>(filas[0]?.ticker ?? null);

  const visibles = useMemo(() => {
    const q = texto.trim().toLowerCase();
    return filas.filter((x) => {
      const z = zona(x.puesto ?? 999);
      if (filtro === "cartera" && !x.en_cartera) return false;
      if (filtro !== "todas" && filtro !== "cartera" && z !== filtro) return false;
      return !q || x.ticker.toLowerCase().includes(q) || sector(x.sector).toLowerCase().includes(q)
        || (x.sector ?? "").toLowerCase().includes(q);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filas, filtro, texto]);

  const cuenta = (z: Zona) => filas.filter((x) => zona(x.puesto ?? 999) === z).length;
  const botones: [typeof filtro, string][] = [
    ["todas", `Todas (${filas.length})`],
    ["compra", `Compra 1-${n} (${cuenta("compra")})`],
    ["retencion", `Retención ${n + 1}-${limiteRet} (${cuenta("retencion")})`],
    ["fuera", `Venta >${limiteRet} (${cuenta("fuera")})`],
    ["cartera", `En cartera (${filas.filter((x) => x.en_cartera).length})`],
  ];

  const PastillaZona = ({ x }: { x: Fila }) => {
    const z = zona(x.puesto ?? 999);
    if (z === "compra") return <T id="zona_compra"><span className="pastilla pastilla--verde">Compra</span></T>;
    if (z === "retencion") return <T id="zona_retencion"><span className="pastilla pastilla--azul">Retención</span></T>;
    return x.en_cartera
      ? <T id="zona_venta"><span className="pastilla pastilla--rojo">Vender</span></T>
      : <T id="zona_venta"><span className="pastilla pastilla--gris">Fuera</span></T>;
  };

  return (
    <>
      {!rankingCompleto.filas?.length && (
        <div className="aviso" style={{ marginBottom: 20 }}>
          <strong>De momento solo los 30 primeros.</strong> El ranking completo de todo el
          S&amp;P 500 aparecerá aquí tras la próxima ejecución diaria del modelo.
        </div>
      )}
      <div className="tablero" style={{ marginTop: 0 }}>
        <section className="seccion">
          <div className="caja-cabecera">
            <span className="caja-titulo">Ranking <T id="sp500">S&amp;P 500</T></span>
            <label className="buscador">
              <IconoBuscar />
              <input value={texto} onChange={(e) => { setTexto(e.target.value); setMostrar(50); }}
                     placeholder="Buscar acción o sector…" aria-label="Buscar acción o sector" />
            </label>
          </div>
          <p className="nota" style={{ marginBottom: 12 }}>
            Cada mes el modelo compra los {n} primeros y conserva los que ya tiene mientras sigan entre
            los {limiteRet} primeros. Si un valor de la cartera cae por debajo del puesto {limiteRet}, se vende.
          </p>
          <div className="filtros" style={{ marginBottom: 14 }}>
            {botones.map(([id, et]) => (
              <button key={id} className={`filtro ${filtro === id ? "filtro--activo" : ""}`}
                      onClick={() => { setFiltro(id); setMostrar(50); }}>{et}</button>
            ))}
          </div>

          <div className="desplazable">
            <table className="tabla">
              <thead>
                <tr>
                  <th><T id="puesto">#</T></th><th>Acción</th><th>Zona</th><th><T id="nota">Nota</T></th>
                  {ACTIVAS.map(([k, et]) => <th key={k}><T id={k}>{et}</T></th>)}
                  <th>Cartera</th>
                </tr>
              </thead>
              <tbody>
                {visibles.slice(0, mostrar).map((x) => (
                  <tr key={x.ticker} className={`fila-senal ${elegida === x.ticker ? "fila-senal--activa" : ""}`}
                      onClick={() => setElegida(x.ticker)}>
                    <td style={{ color: "var(--apagado)" }}>{x.puesto}</td>
                    <td><Activo ticker={x.ticker} sub={sector(x.sector)} /></td>
                    <td><PastillaZona x={x} /></td>
                    <td style={{ fontWeight: 600 }}>{num2(x.nota)}</td>
                    {ACTIVAS.map(([k]) => {
                      const v = x.fuentes?.[k];
                      return <td key={k} className={v == null ? "nota" : cls(v)}>{v == null ? "—" : num2(v)}</td>;
                    })}
                    <td>{x.en_cartera ? <span className="pastilla pastilla--verde">Sí</span> : <span className="nota">—</span>}</td>
                  </tr>
                ))}
                {visibles.length === 0 && (
                  <tr><td colSpan={9} className="nota">Ningún valor coincide con el filtro.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {visibles.length > mostrar && (
            <button className="ver-mas" onClick={() => setMostrar(mostrar + 100)}>
              Ver más ({visibles.length - mostrar} restantes)
            </button>
          )}
          <p className="nota" style={{ marginTop: 12 }}>Pulsa una fila para ver el desglose.</p>
        </section>

        <div className="columna-detalle">
          <DetalleSenal x={filas.find((x) => x.ticker === elegida)} />
        </div>
      </div>
    </>
  );
}
