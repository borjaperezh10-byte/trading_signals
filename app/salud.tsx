"use client";

import { useEffect, useState } from "react";

/* Aviso de salud del sistema. Lee public/data/salud_pipeline.json, que el
   motor escribe cada noche. Se pide en el navegador (y no al compilar) para
   que la web funcione aunque el archivo aún no exista. */

type Salud = {
  actualizado?: string; datos_hasta?: string; ok?: boolean;
  criticos?: string[]; avisos?: string[];
};

/* Horas hábiles transcurridas: no cuenta sábados ni domingos */
function horasHabilesDesde(iso: string) {
  const ini = new Date(iso.length <= 10 ? iso + "T22:00:00Z" : iso);
  const fin = new Date();
  let h = 0;
  for (let t = ini.getTime(); t < fin.getTime(); t += 3600000) {
    const d = new Date(t).getUTCDay();
    if (d !== 0 && d !== 6) h++;
  }
  return h;
}

export default function BannerSalud() {
  const [s, setS] = useState<Salud | null>(null);
  useEffect(() => {
    fetch("/data/salud_pipeline.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then(setS)
      .catch(() => setS(null));
  }, []);
  if (!s) return null;

  if (s.ok === false) {
    return (
      <div className="aviso aviso--rojo">
        <strong>Hay un problema con los datos de hoy.</strong> No te fíes de las señales hasta que
        se resuelva:
        <ul style={{ margin: "6px 0 0 18px" }}>
          {(s.criticos ?? []).map((c) => <li key={c}>{c}</li>)}
        </ul>
      </div>
    );
  }
  if (s.datos_hasta && horasHabilesDesde(s.datos_hasta) > 48) {
    return (
      <div className="aviso">
        <strong>Datos atrasados.</strong> Los últimos precios son del {s.datos_hasta} y llevan más
        de dos días hábiles sin actualizarse. Puede que el motor nocturno haya fallado.
      </div>
    );
  }
  return null;
}
