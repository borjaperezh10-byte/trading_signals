"""Envía una pregunta a la API de Gemini y guarda la respuesta. Nunca imprime la clave."""
import json, os, sys, urllib.request, urllib.error

clave = os.environ.get("GEMINI_API_KEY", "").strip()
if not clave:
    sys.exit("Falta GEMINI_API_KEY")
base = "https://generativelanguage.googleapis.com/v1beta"
cab = {"x-goog-api-key": clave, "Content-Type": "application/json"}

def pedir(url, datos=None):
    req = urllib.request.Request(url, data=json.dumps(datos).encode() if datos else None, headers=cab)
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)

# 1) La clave funciona: listar modelos
try:
    modelos = pedir(f"{base}/models?pageSize=200")["models"]
except urllib.error.HTTPError as e:
    sys.exit(f"Clave rechazada: HTTP {e.code} {e.read()[:300]!r}")
nombres = [m["name"] for m in modelos if "generateContent" in m.get("supportedGenerationMethods", [])]
print("Clave OK. Modelos con generateContent:", len(nombres))
preferidos = [n for n in nombres if "pro" in n and "preview" not in n and "tts" not in n and "image" not in n]
preferidos += [n for n in nombres if "pro" in n and "tts" not in n and "image" not in n]
preferidos += [n for n in nombres if "flash" in n]
orden = sorted(set(preferidos), key=lambda n: (preferidos.index(n)))
print("Candidatos:", orden[:8])

pregunta = open(sys.argv[1], encoding="utf-8").read()
salida = sys.argv[2]
ultimo = None
for modelo in orden[:6]:
    try:
        r = pedir(f"{base}/{modelo}:generateContent", {"contents": [{"role": "user", "parts": [{"text": pregunta}]}]})
        texto = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
        open(salida, "w", encoding="utf-8").write(f"<!-- modelo: {modelo} -->\n\n{texto}\n")
        print("Respuesta de", modelo, "guardada:", len(texto), "caracteres")
        break
    except Exception as e:
        ultimo = e
        print("Fallo con", modelo, type(e).__name__, getattr(e, "code", ""))
else:
    sys.exit(f"Ningún modelo respondió: {ultimo}")
