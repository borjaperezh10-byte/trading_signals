"use client";

import { Termino as T } from "./glosario";
import { useEffect, useState } from "react";
import datos from "../public/data/results.json";
import { retornoMultifuente, RadarPolymarket } from "./multifuente";
import VistaCalendario from "./calendario";
import VistaCartera from "./cartera";
import VistaHoy from "./hoy";
import VistaRanking from "./ranking";
import VistaLaboratorio from "./laboratorio";
import BannerSalud from "./salud";
import poly from "../public/data/polymarket.json";
import {
  IconoInicio, IconoCartera, IconoSenales, IconoCalendario, IconoHistorial,
} from "./iconos";
import type { Resultados } from "../lib/tipos";

const r = datos as unknown as Resultados;

/* ------------------------------------------------------------------ */
/*  Utilidades de formato                                              */
/* ------------------------------------------------------------------ */

const eur = (n: number) =>
  n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const signo = (n: number) => (n >= 0 ? "+" : "");
const clase = (n: number) => (n >= 0 ? "positivo" : "negativo");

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

/* ------------------------------------------------------------------ */
/*  Menú lateral                                                       */
/*                                                                      */
/*  Añadir una estrategia nueva el día de mañana = añadir una entrada  */
/*  aquí (id, etiqueta, icono y retorno para el badge) y una rama en   */
/*  el bloque de contenido. Nada más cambia.                           */
/* ------------------------------------------------------------------ */

type VistaId = "hoy" | "ranking" | "cartera" | "calendario" | "laboratorio";

const hayPolymarket = ((poly as unknown as { hoy?: unknown[] }).hoy ?? []).length > 0;

function Pagina() {
  const [vista, setVista] = useState<VistaId>("hoy");
  const bolsaAbierta = useBolsaAbierta();
  const { regimen } = r;
  const retMF = retornoMultifuente();

  const items: { id: VistaId; etiqueta: string; icono: JSX.Element; retorno?: number }[] = [
    { id: "hoy", etiqueta: "Hoy", icono: <IconoInicio />, retorno: retMF },
    { id: "ranking", etiqueta: "Ranking S&P 500", icono: <IconoSenales /> },
    { id: "cartera", etiqueta: "Mi cartera", icono: <IconoCartera /> },
    { id: "calendario", etiqueta: "Calendario y macro", icono: <IconoCalendario /> },
    { id: "laboratorio", etiqueta: "Laboratorio", icono: <IconoHistorial /> },
  ];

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
          <strong><T id="cartera_fantasma">Cartera fantasma</T></strong>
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
                <T id={regimen.alcista ? "alcista" : "bajista"}>{regimen.alcista ? "Mercado alcista" : "Mercado bajista"}</T> · <T id="spy">SPY</T>{" "}
                <span className={clase(regimen.distancia_pct)}>{Math.abs(regimen.distancia_pct).toLocaleString("es-ES")}%</span>
                {" "}{regimen.distancia_pct >= 0 ? "por encima" : "por debajo"} de su <T id="media200">media de 200 sesiones</T>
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

          <BannerSalud />

        {/* ---------- Contenido ---------- */}
        <div className="contenido">

          {vista === "hoy" && <VistaHoy regimen={regimen} onIr={(v) => setVista(v as VistaId)} />}
          {vista === "ranking" && <VistaRanking />}
          {vista === "cartera" && <VistaCartera />}
          {vista === "calendario" && (
            <>
              <VistaCalendario />
              {hayPolymarket ? <RadarPolymarket /> : (
                <section className="seccion">
                  <span className="caja-titulo">Radar Polymarket</span>
                  <p className="nota" style={{ marginTop: 8 }}>
                    Aquí aparecerán las probabilidades de los mercados de predicción sobre la Fed,
                    tipos, aranceles o recesión, y sus saltos diarios, tras la próxima ejecución.
                  </p>
                </section>
              )}
            </>
          )}
          {vista === "laboratorio" && <VistaLaboratorio />}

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
