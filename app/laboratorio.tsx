"use client";

import { useState } from "react";
import VistaValidacion from "./multifuente";
import { VistaVersiones, VistaFuentes } from "./historial";
import InformeFuentes from "./informe-fuentes";
import VistaAspirantes from "./aspirantes";

/* Pestaña Laboratorio: cómo se valida el modelo, su historial de versiones
   y todas las fuentes evaluadas. Antes eran tres pestañas separadas. */

type Sub = "validacion" | "aspirantes" | "versiones" | "fuentes";

export default function VistaLaboratorio() {
  const [sub, setSub] = useState<Sub>("validacion");
  const opciones: [Sub, string][] = [
    ["validacion", "Validación y registro"],
    ["aspirantes", "Aspirantes y alarmas"],
    ["versiones", "Versiones del modelo"],
    ["fuentes", "Fuentes y repositorios"],
  ];
  return (
    <>
      <div className="filtros" style={{ marginBottom: 20 }}>
        {opciones.map(([id, et]) => (
          <button key={id} className={`filtro ${sub === id ? "filtro--activo" : ""}`}
                  onClick={() => setSub(id)}>{et}</button>
        ))}
      </div>
      {sub === "validacion" && <VistaValidacion />}
      {sub === "aspirantes" && <VistaAspirantes />}
      {sub === "versiones" && <VistaVersiones />}
      {sub === "fuentes" && <><InformeFuentes /><div style={{ height: 20 }} /><VistaFuentes /></>}
    </>
  );
}
