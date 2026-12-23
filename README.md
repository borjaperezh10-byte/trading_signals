# NexTrade — señales de trading (S&P 500 + Nasdaq 100)

Sistema de trading swing con señales diarias, cartera fantasma y métricas de backtest.

## Cómo funciona

```
GitHub Actions          →   public/data/*.json   →   Vercel
(calcula, 10 min/día)       (resultados)             (muestra la web)
```

GitHub ejecuta el motor en Python cada día a las 22:30 CET, tras el cierre americano.
Guarda los resultados en el repositorio. Vercel detecta el cambio y actualiza la web sola.

No hay servidores que mantener ni bases de datos que configurar. Todo gratuito.

---

## Puesta en marcha

### 1. Subir a GitHub

Crea un repositorio nuevo en github.com y sube esta carpeta.
Puede ser público o privado; con privado, comprueba que tienes minutos de Actions disponibles.

### 2. Dar permiso de escritura a Actions

En el repositorio: **Settings → Actions → General → Workflow permissions**
→ marca **Read and write permissions** → Save.

Sin este paso el motor calcula pero no puede publicar los resultados.

### 3. Lanzar el primer cálculo

Pestaña **Actions** → *Señales diarias* → **Run workflow**.

Tarda entre 8 y 15 minutos: descarga unos 520 valores con 11 años de histórico
y simula la estrategia completa. A partir de aquí se ejecuta solo cada día laborable.

### 4. Publicar en Vercel

En vercel.com → **Add New → Project** → importa el repositorio.
Next.js se detecta automáticamente, no hay que configurar nada. Deploy.

Cada vez que el motor publique resultados nuevos, Vercel redesplegará la web.

---

## Qué verás

**Órdenes para mañana** — lo que hay que ejecutar en la apertura siguiente:
ticker, número de acciones, precio de referencia, stop y riesgo en euros.

**Cartera fantasma** — dinero ficticio operando con precios reales. Es el termómetro:
si aquí no funciona en 3-6 meses, no funcionará con dinero de verdad.

**Salud del sistema** — resultado del backtest histórico. Los dos números que importan
son el factor de beneficio (mínimo 1,3) y la caída máxima (máximo 20%).

---

## Ajustar la estrategia

Todos los parámetros están en `engine/backtest_v1.py`, en el diccionario `CONFIG`
al principio del archivo, comentados uno por uno. Cambia un valor, haz commit,
y lanza el workflow a mano para ver el efecto.

Un consejo: cambia **un solo parámetro cada vez**. Si tocas cinco y el resultado mejora,
no sabrás cuál fue y probablemente sea casualidad.

---

## Aviso

Herramienta de uso personal. No es asesoramiento financiero.
Los resultados históricos no anticipan los futuros y operar en bolsa
puede acarrear la pérdida del capital invertido.

## Auditoría de la v4.3: matriz Go / No-Go (fijada el 9-dic-2026)

Protocolo: fases en orden (1 datos, 2 azar y DSR, 3 PEAD ciego, 4 fiscal). En 2023-2026 solo se destapa la variante ganadora en 2016-2022; las descartadas no se miran nunca en validación. Si solo se sanean datos, la versión se registra como v4.3.1 con la comparativa antes y después. Pesos y reglas congelados hasta el 7-jun-2027 (`CONGELADA_HASTA` en `engine/senales_multifuente.py`). Copias de partida en `audit_snapshots/`.

| Fase / métrica | GO | ALERTA | NO-GO | Acción si NO-GO |
|---|---|---|---|---|
| 1A. Deslistadas (−35 % + SIVB/FRC) | Caída 23-26 ≤ 15 % y CAGR > SPY | Caída 15,1-18,5 % | Caída > 18,8 % | Incluir CSV con las quiebras reales; el modelo no cumple su criterio de riesgo |
| 1B. Sin recomendaciones de Yahoo | Pierde < 1 pt CAGR y < 1,5 pt de caída | Cobertura 2016-19 < 40 % frente a > 80 % hoy | El alfa 23-26 desaparece sin Yahoo o con 1 día de retraso | Quitar recomendaciones de Yahoo |
| 2A. 300 carteras al azar | Percentil Calmar y Sharpe ≥ 90 (23-26) y ≥ 80 (16-26) | 75-89 | < 75 | Solo paper, ni un euro real |
| 2B. Deflated Sharpe | ≥ 90 % | 70-89 % | < 65 % | Congelar I+D sobre 2023-26; solo decide el forward test |
| 3. PEAD + RVOL (8-K) | Mejora Calmar 16-22 y ≥ 98 % del Calmar en 23-26 | Empate ±2 % | Gana 16-22 y pierde > 1,5 pt de CAGR o caída en 23-26 | Empate: adoptar PEAD. Si empeora: rechazar |
| 4. Neto de IRPF frente a indexado UCITS | Ventaja ≥ +1,5 %/año (o igual con 5 pt menos de caída) | 0 a +1,4 %/año | Pierde tras IRPF sin bajar la caída ≥ 5 pt | No operar acciones sueltas en cuenta tributable; seguir en paper o subir retención |
| 5. Dinero real (5.000 € en IBKR) | Fases 1-4 + 6 rebalanceos en vivo con top 10 > 10 peores y 0 fallos graves | 3-5 meses en vivo positivos | < 6 meses en vivo o diferencia fantasma/Alpaca > 0,5 % | Nada de dinero real antes del rebalanceo de junio de 2027 |

## Modelos aspirantes y búsqueda de fuentes (fijado el 10-dic-2026)

Para no esperar a junio de 2027 de brazos cruzados, sin tocar la v4.3:

- **Aspirantes en vivo** (`engine/aspirantes.py`, paso del workflow diario
  multifuente, datos en `public/data/aspirantes.json`): *v4.3 sin Calidad*
  (3 fuentes al 33 %) y *v4.2* (mismo ranking, reparto a partes iguales).
  Cartera ficticia de 5.000 € cada uno, mismos costes y reglas que la v4.3.
  Configuración congelada hasta el 7-jun-2027 con huella SHA-256 (si cambia,
  el script se para). Cuentan como ensayos: 363 → 365.
- **Regla de junio** (fijada antes de ver datos): sigue la v4.3 salvo que un
  aspirante, desde el mismo día, gane ≥3 puntos más, no tenga más caída
  máxima y tenga mejor IC medio en vivo. Seis meses dan poca potencia
  estadística (error del IC medio ≈ ±0,035), así que los aspirantes siguen
  corriendo para una comparación con más datos hacia diciembre de 2027.
- **IC en vivo del ranking completo** (~500 valores, 20 sesiones) a partir de
  las fotos mensuales selladas. **Alarma** si queda por debajo de −0,05 tres
  meses seguidos (por azar, con un modelo sin valor, ~2 % de probabilidad).
- **Búsqueda semanal de fuentes**: solo anomalías publicadas con evidencia
  después de su publicación y datos gratuitos; máximo 2 fuentes nuevas al
  mes, siempre en sombra; cada una cuenta como ensayo y el paso a activa
  exige corrección por comparaciones múltiples (FDR) entre todas las fuentes
  en sombra.

## Funcionamiento automático (revisado el 23-dic-2026)

- El cron de GitHub llega con 3-7 horas de retraso. Por eso *Señales
  multifuente* tiene seis intentos y además se comprueba al terminar *Zumitow*
  y *Emisión neta*. Solo procesa si la bolsa está cerrada, la sesión lleva al
  menos 8 h cerrada (antes Yahoo no tiene el cierre definitivo) y no está hecha.
- Los datos de resultados y analistas (Yahoo) y las cuentas (SEC) se renuevan
  cada 7 días. Del 9 al 22-dic-2026 los de Yahoo no se renovaron por un fallo
  de la caché; no hubo ningún rebalanceo en ese periodo. Pesos y reglas de la
  v4.3 no han cambiado.
- El cortafuegos bloquea también si una fuente activa cubre menos del 60 % de
  los valores.
- Yahoo puede tardar más de 16 horas en dar el cierre (23-dic-2026). La última
  sesión se completa con el cierre oficial de Alpaca (`cierres_respaldo.py`), y
  el cortafuegos bloquea si falta el de SPY, la cartera, un candidato o más del
  5 % de los valores. *Kronos* no usa Alpaca: recupera después esas sesiones.
- *Versiones* se ejecuta además lunes y jueves para que GitHub no borre las
  cachés, y no publica si faltan las empresas que dejaron de cotizar.
