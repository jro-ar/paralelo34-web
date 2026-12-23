#!/usr/bin/env python3
"""Paralelo 34 - redacción de notas propias con IA (mismo sistema que Datapolítica y Actualidad).

Dos veces por día (9 y 18 hs de Argentina) elige el tema más cubierto de cada sección,
lee la nota original completa (y una segunda fuente si la hay), la reescribe con IA
(título, bajada y texto distintos, mínimo 300 palabras), verifica los datos contra el
original, corrige ortografía y la guarda en la carpeta notas/.
Tiene un tope de gasto diario. Si algo no se puede asegurar, la nota NO se publica.
"""
import json, os, re, sys, time, unicodedata, glob, hashlib
from datetime import datetime, timezone, timedelta

import generar as G

AR = G.AR
AHORA = datetime.now(timezone.utc)
HOY_AR = AHORA.astimezone(AR)
CARPETA = os.path.join(G.BASE, "notas")
ESTADO = os.path.join(CARPETA, "_estado.json")
MODELO = "claude-haiku-4-5"
PRECIO_ENTRADA = 1.0 / 1e6   # USD por token (Haiku 4.5)
PRECIO_SALIDA = 5.0 / 1e6
TOPE_DIARIO = float(os.environ.get("TOPE_DIARIO_USD", "0.45"))
TURNOS = (9, 18)               # horas de Argentina en que se redacta
POR_SECCION = 1                # notas por sección en cada turno
ARRANQUE = 2                   # notas por sección la primera vez (para llenar el sitio)
MAX_TITULO, MAX_BAJADA = 63, 170
MIN_PALABRAS = 300

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MEDIOS = ["Infobae", "Clarín", "Clarin", "Perfil", "Ámbito", "Ambito", "Ámbito Financiero", "TN", "Todo Noticias",
          "La Nación", "La Nacion", "Página/12", "Pagina 12", "Olé", "Noticias Argentinas", "NA", "Télam", "Telam"]

PALABRAS_MALAS = set("""de del la el los las un una unos unas y o a en que con por para ante bajo cabe hacia hasta
sobre tras al ni su sus mi mis tu tus nuestro nuestra nuestros nuestras este esta estos estas ese esa esos esas aquel
aquella se no si propio propia propios propias mismo misma mismos mismas nuevo nueva nuevos nuevas gran grande grandes
primer primera primeros primeras último última últimos últimas mayor menor peor mejor otro otra otros otras cada todo
toda todos todas cierto cierta ciertos ciertas algún alguna algunos algunas ningún ninguna entre sin desde contra
según durante mediante como cuando donde muy más menos""".split())

# ---------------------------------------------------------------- estado y gasto
def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto

def guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)

ESTADO_D = leer_json(ESTADO, {})
DIA = HOY_AR.strftime("%Y-%m-%d")
if ESTADO_D.get("dia") != DIA:
    ESTADO_D["dia"], ESTADO_D["gasto"], ESTADO_D["primicias"] = DIA, 0.0, 0

class TopeAlcanzado(Exception):
    pass

CLIENTE = None

def ia(prompt, max_tokens):
    """Llama a la IA y suma el gasto. Corta si se llega al tope diario."""
    if ESTADO_D["gasto"] >= TOPE_DIARIO:
        raise TopeAlcanzado()
    ult = None
    for intento in range(3):
        try:
            r = CLIENTE.messages.create(model=MODELO, max_tokens=max_tokens,
                                        messages=[{"role": "user", "content": prompt}])
            ESTADO_D["gasto"] = round(ESTADO_D["gasto"] + r.usage.input_tokens * PRECIO_ENTRADA
                                      + r.usage.output_tokens * PRECIO_SALIDA, 5)
            return r.content[0].text
        except Exception as e:
            ult = e
            print(f"   IA: error (intento {intento + 1}): {e}")
            time.sleep(4)
    raise Exception(f"la IA no respondió: {ult}")

def etiqueta(nombre, crudo):
    m = re.search(rf"<{nombre}>(.*?)</{nombre}>", crudo or "", re.S)
    return m.group(1).strip() if m else ""

# ---------------------------------------------------------------- texto
def sin_tildes(t):
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()

def hoy_texto():
    return f"{DIAS[HOY_AR.weekday()]} {HOY_AR.day} de {MESES[HOY_AR.month - 1]} de {HOY_AR.year}"

def limpiar_fuente(t):
    for m in sorted(MEDIOS, key=len, reverse=True):
        q = re.escape(m)
        t = re.sub(rf"\b[Cc]omo (contó|dijo|informó|publicó|señaló|reveló) {q}\b[,.]?\s*", "", t)
        t = re.sub(rf"\b[Ss]egún (pudo saber |informó )?{q}\b[,.]?\s*", "", t)
        t = re.sub(rf"\b(en diálogo|en declaraciones|en una entrevista) con {q}\b", r"\1", t)
    return t

def cortar_texto(t, n):
    if len(t) <= n:
        return t
    c = t[:n].rsplit(" ", 1)[0]
    for sep in (". ", "; ", ", ", ": "):
        p = c.rfind(sep)
        if p >= len(c) * 0.5:
            c = c[:p]
            break
    for _ in range(20):
        partes = c.rsplit(" ", 1)
        if len(partes) > 1 and partes[-1].lower().rstrip(".,;:") in PALABRAS_MALAS:
            c = partes[0]
        else:
            break
    return c

def titulo_completo(t):
    return bool(t) and t.rsplit(" ", 1)[-1].lower().rstrip(".,;:") not in PALABRAS_MALAS

def conjunciones(t):
    t = re.sub(r"\bo\b(?=\s+h?[oO])", "u", t)
    t = re.sub(r"\bO\b(?=\s+h?[oO])", "U", t)
    t = re.sub(r"\by\b(?=\s+h?[iI](?![aeouáéóú]))", "e", t)
    t = re.sub(r"\bY\b(?=\s+h?[iI](?![aeouáéóú]))", "E", t)
    return t

def marcas_ia(t):
    t = re.sub(r"\s*—\s*", ", ", t or "")
    t = re.sub(r"(?m)^[ \t]*(?:Por qué importa|Contexto|En resumen|En síntesis|Conclusión)[ \t]*:[ \t]*(\w)",
               lambda m: m.group(1).upper(), t)
    t = re.sub(r"(^|[.!?]\s+|\n)(?:En (?:ese|este) sentido|En ese marco|En este marco|Cabe destacar que|Cabe señalar que|"
               r"Es importante (?:destacar|señalar|mencionar) que|Vale la pena (?:destacar|mencionar) que|Sin duda|En definitiva),?\s+(\w)",
               lambda m: m.group(1) + m.group(2).upper(), t)
    t = re.sub(r",\s*([.,;:])", r"\1", t)
    t = re.sub(r"\*\*|^#+\s*", "", t, flags=re.M)
    t = re.sub(r"\bLibertad Avanzada\b", "Libertad Avanza", t)
    return t.strip()

def nombra_medio(t):
    for m in ["Infobae", "Clarín", "Perfil", "Ámbito", "Todo Noticias", "La Nación", "Página/12"]:
        if re.search(rf"\b{re.escape(m)}\b", t or ""):
            return m
    return None

def datos_inventados(original, nueva):
    """Control final sin IA: meses y años que aparecen en la nota nueva y no en el original."""
    o, r = sin_tildes(original), sin_tildes(nueva)
    vecinos = {MESES[(HOY_AR.month - 1 + k) % 12] for k in (-1, 0, 1)}
    prob = []
    for mes in MESES:
        var = [mes] + (["setiembre"] if mes == "septiembre" else [])
        if any(re.search(rf"\b{v}\b", r) for v in var) and not any(re.search(rf"\b{v}\b", o) for v in var) and mes not in vecinos:
            prob.append(f"mes {mes}")
    for anio in sorted(set(re.findall(r"\b(?:19|20)\d\d\b", r))):
        if anio not in o and int(anio) not in (HOY_AR.year, HOY_AR.year + 1):
            prob.append(f"año {anio}")
    return prob

# ---------------------------------------------------------------- lectura de la nota original
def _textos_ld(obj, out):
    if isinstance(obj, dict):
        if isinstance(obj.get("articleBody"), str):
            out.append(obj["articleBody"])
        for v in obj.values():
            _textos_ld(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _textos_ld(v, out)

BASURA = re.compile(r"suscrib|newsletter|seguinos|seguí a|whatsapp|canal de|cookies|todos los derechos|"
                    r"descarg(á|a) la app|lee también|leé también|mirá también|te puede interesar|publicidad", re.I)

def leer_original(url):
    """Devuelve (texto, foto) de la nota original. Texto vacío si no se pudo leer bien."""
    from bs4 import BeautifulSoup
    crudo = G.bajar(url)
    s = crudo.decode("utf-8", "ignore")
    sopa = BeautifulSoup(s, "html.parser")
    foto = ""
    for prop in ("og:image", "twitter:image"):
        m = sopa.find("meta", property=prop) or sopa.find("meta", attrs={"name": prop})
        if m and m.get("content", "").startswith("http") and not re.search(r"logo|placeholder|default", m["content"], re.I):
            foto = m["content"].replace("http://", "https://", 1)
            break
    candidatos = []
    ld = []
    for sc in sopa.find_all("script", type=re.compile("ld\\+json", re.I)):
        try:
            _textos_ld(json.loads(sc.string or sc.get_text() or "{}"), ld)
        except Exception:
            pass
    for t in ld:
        t = G.limpiar(t)
        if len(t.split()) > 80:
            candidatos.append(t)
    for sel in ("article", "[itemprop=articleBody]", ".article-body", ".body-article", ".StoryTextContainer",
                ".news-body", ".nota-body", ".content-body", "main", "body"):
        cont = sopa.select_one(sel)
        if not cont:
            continue
        ps = []
        for p in cont.find_all("p"):
            t = G.limpiar(p.get_text(" "))
            if len(t) > 50 and not BASURA.search(t) and t not in ps:
                ps.append(t)
        if len(" ".join(ps).split()) > 80:
            candidatos.append("\n".join(ps))
            break
    texto = max(candidatos, key=lambda x: len(x.split()), default="")
    return texto, foto

# ---------------------------------------------------------------- redacción
def reescribir(fuentes):
    """fuentes: lista de dicts con titulo, bajada, texto. Devuelve (titulo, bajada, texto) o lanza excepción."""
    lim_t, lim_b = MAX_TITULO - 8, MAX_BAJADA - 20
    originales = "\n\n".join(
        f"ORIGINAL {i + 1}:\nTitulo: {f['titulo']}\nBajada: {f['bajada']}\nTexto: {limpiar_fuente(f['texto'])[:4500]}"
        for i, f in enumerate(fuentes))
    combinada = ""
    if len(fuentes) > 1:
        combinada = """- DOS FUENTES: abajo hay DOS notas de distintos medios sobre el MISMO hecho. Escribí UNA sola nota más completa
  que integre los datos de las dos. Si las fuentes se contradicen en un dato, no lo incluyas.
"""
    prompt = f"""Sos un periodista argentino. Reescribí esta noticia con tus propias palabras para el diario Paralelo 34.

REGLAS ESTRICTAS:
- TITULO: MÁXIMO {lim_t} caracteres. Frase periodística corta y COMPLETA, distinta a la del original.
  OBLIGATORIO: debe terminar en un SUSTANTIVO o VERBO. PROHIBIDO terminar con artículos, preposiciones,
  posesivos o adjetivos sueltos (propio, mismo, nuevo, gran).
  PARA GOOGLE: poné nombre y apellido del protagonista (o el nombre completo del club, organismo o lugar)
  y qué pasó, con palabras simples. Usá solo nombres que estén en el original. Sin intriga ni exageración.
- BAJADA: MÁXIMO {lim_b} caracteres. Frase completa, distinta a la del original. Suma el dato más importante
  que no está en el título (una cifra, quién, dónde o desde cuándo).
- TEXTO: mínimo {MIN_PALABRAS} palabras, varios párrafos separados por una línea en blanco, conserva todos los datos.
- LUGAR Y MONEDA: si el hecho ocurre fuera de Argentina, el título o la bajada tienen que decir el país.
  Si un monto no está en pesos argentinos, aclarar la moneda (dólares, euros, etc.).
- No copies frases textuales del original. No menciones medios de comunicación ni periodistas del medio.
- ESTILO (la nota NO puede parecer escrita por una IA; tiene que sonar a un redactor de diario argentino):
  * Primer párrafo: el hecho concreto (quién, qué, cuándo, dónde) en una o dos oraciones, sin introducciones.
  * Oraciones directas y de largo variado; muchas cortas. Un dato por oración.
  * Atribuí con verbos simples: dijo, afirmó, explicó, sostuvo. Si en el original hay una frase textual de un
    protagonista, usala entre comillas (eso no es copiar).
  * PROHIBIDO usar: "cabe destacar", "cabe señalar", "es importante", "vale la pena", "en este sentido", "en ese sentido",
    "en ese marco", "en un contexto de", "no solo... sino también", "un antes y un después", "hito", "crucial",
    "clave" como adjetivo, "significativo", "panorama", "sin duda", "en definitiva", "en resumen", ni la raya (—).
  * Nada de adjetivos grandilocuentes, preguntas retóricas ni frases de cierre con moraleja o especulación.
  * No pongas títulos, subtítulos, etiquetas, viñetas ni negritas dentro del texto.
- DATOS: usá SOLO datos que estén en el original. NO inventes ni completes fechas, días, meses, años, horarios,
  cifras, nombres, cargos ni lugares. Si el original dice "el lunes", escribí eso mismo. Hoy es {hoy_texto()}.
{combinada}
Respondé EXACTAMENTE con este formato, sin nada antes ni después:
<titulo>título</titulo>
<bajada>bajada</bajada>
<texto>texto de la nota</texto>

{originales}"""
    d = None
    for _ in range(2):
        crudo = ia(prompt, 3000)
        d = {k: etiqueta(k, crudo) for k in ("titulo", "bajada", "texto")}
        if all(d.values()) and len(d["texto"].split()) >= MIN_PALABRAS * 0.85:
            break
        d = None
    if not d:
        raise Exception("la IA no devolvió una nota completa")
    titulo, bajada, texto = d["titulo"], d["bajada"], d["texto"]

    # Verificación de datos + ortografía (una sola revisión, como editor de cierre)
    original_todo = "\n\n".join(f"{f['titulo']}\n{f['bajada']}\n{limpiar_fuente(f['texto'])[:4500]}" for f in fuentes)
    prompt2 = f"""Sos el editor de cierre de un diario argentino. Revisá la NOTA NUEVA contra el ORIGINAL.

1) DATOS: fechas, días, meses, años, horarios, cifras, montos, porcentajes, resultados, nombres y apellidos, cargos,
   partidos, instituciones, lugares y quién dijo o hizo cada cosa. Si un dato es distinto al del original, reemplazalo
   por el del original. Si un dato no figura en el original (inventado o deducido), sacalo. Hoy es {hoy_texto()}.
2) ORTOGRAFÍA (normas RAE): tildes (incluidas las diacríticas y los interrogativos indirectos), mayúsculas, puntuación,
   concordancia y palabras mal escritas.
No cambies nada más: ni estilo, ni orden, ni palabras que estén bien. El título debe tener como máximo {MAX_TITULO}
caracteres y la bajada como máximo {MAX_BAJADA}. Mantené los párrafos separados por una línea en blanco.
Si la nota tiene tantos errores que no se puede arreglar, poné IMPOSIBLE en el veredicto.

Respondé EXACTAMENTE con este formato, sin nada antes ni después:
<veredicto>OK, CORREGIDO o IMPOSIBLE</veredicto>
<titulo>título</titulo>
<bajada>bajada</bajada>
<texto>texto</texto>

ORIGINAL:
{original_todo}

NOTA NUEVA:
TÍTULO: {titulo}
BAJADA: {bajada}
TEXTO:
{texto}"""
    crudo = ""
    for _ in range(2):
        crudo = ia(prompt2, 4000)
        if etiqueta("veredicto", crudo) and etiqueta("titulo", crudo) and etiqueta("texto", crudo):
            break
        crudo = ""
    if not crudo:
        raise Exception("no se pudo verificar la nota")
    if "IMPOSIBLE" in sin_tildes(etiqueta("veredicto", crudo)).upper():
        raise Exception("la verificación encontró demasiados datos erróneos")
    n_t, n_b, n_x = etiqueta("titulo", crudo), etiqueta("bajada", crudo) or bajada, etiqueta("texto", crudo)
    if len(n_x.split()) < 0.8 * len(texto.split()):
        raise Exception("la verificación devolvió un texto incompleto")
    titulo, bajada, texto = n_t, n_b, n_x

    # Largo del título y la bajada (frase completa siempre)
    if len(titulo) > MAX_TITULO or not titulo_completo(titulo):
        corto = ia(f"""Reescribí este título con MÁXIMO {MAX_TITULO - 5} caracteres. Oración completa que termine en
sustantivo o verbo. Conservá nombre y apellido si los tiene. No agregues datos. Respondé SOLO con el título.

TÍTULO: {titulo}""", 120).strip().strip('"“”«»')
        titulo = cortar_texto(corto, MAX_TITULO)
    if len(bajada) > MAX_BAJADA:
        bajada = ia(f"""Reescribí esta bajada con MÁXIMO {MAX_BAJADA - 15} caracteres. Una o dos oraciones completas,
terminadas en punto. Conservá los datos más importantes. No agregues datos. Respondé SOLO con la bajada.

BAJADA: {bajada}""", 200).strip().strip('"“”«»')
    titulo = conjunciones(marcas_ia(titulo)).rstrip(".")
    bajada = conjunciones(marcas_ia(bajada))
    texto = conjunciones(marcas_ia(texto))

    # Controles finales sin IA: si algo falla, la nota no se publica
    if not titulo_completo(titulo) or len(titulo) > MAX_TITULO or len(titulo) < 20:
        raise Exception(f"título inválido: {titulo!r}")
    ult = bajada.rstrip(".").rsplit(" ", 1)[-1].lower()
    if len(bajada) > MAX_BAJADA or len(bajada) < 40 or not bajada.endswith(".") or ult in PALABRAS_MALAS:
        raise Exception(f"bajada inválida: {bajada!r}")
    if len(texto.split()) < MIN_PALABRAS * 0.85:
        raise Exception(f"texto corto ({len(texto.split())} palabras)")
    m = nombra_medio(f"{titulo}\n{bajada}\n{texto}")
    if m:
        raise Exception(f"menciona al medio {m}")
    for f in fuentes:
        if sin_tildes(titulo) == sin_tildes(f["titulo"]):
            raise Exception("título igual al original")
    prob = datos_inventados(original_todo, f"{titulo}\n{bajada}\n{texto}")
    if prob:
        raise Exception("datos que no están en el original: " + ", ".join(prob))
    return titulo, bajada, texto

# ---------------------------------------------------------------- revisión final antes de publicar
def revision_editor(titulo, bajada, texto, sec):
    """Último control, como el editor de un diario: que el título se entienda solo, que diga dónde pasó
    si es afuera, que la bajada esté completa y que la sección sea la correcta. Devuelve (titulo, bajada, sec)."""
    secciones = ", ".join(s for s, _ in G.SECCIONES)
    crudo = ia(f"""Sos el editor jefe de un diario argentino. Antes de publicar, revisá el TÍTULO, la BAJADA y la SECCIÓN
de esta nota. Corregí solo si hace falta:
- El título se tiene que entender solo, a la primera lectura, por un lector argentino: quién y qué pasó.
  Nada ambiguo, nada a medias, nada que pueda confundirse con otro lugar o persona.
- El título tiene que estar bien escrito, en castellano natural, como lo diría un periodista en voz alta.
  Nada de construcciones raras que mezclan verbos y sustantivos (MAL: "Matan a golpes y atropello a un hombre";
  BIEN: "Lo golpearon y lo atropellaron: murió un hombre en El Bolsón"). Leelo en voz alta: si suena raro, reescribilo.
- Si el hecho ocurre fuera de Argentina, el título o la bajada tienen que decir el país.
- Título de MÁXIMO {MAX_TITULO} caracteres, terminado en sustantivo o verbo. Bajada de MÁXIMO {MAX_BAJADA} caracteres,
  oraciones completas terminadas en punto.
- Usá SOLO datos que estén en el texto. No agregues nada.
- Sección correcta, una de estas: {secciones}.

Respondé EXACTAMENTE con este formato:
<veredicto>OK o CORREGIDO</veredicto>
<titulo>título</titulo>
<bajada>bajada</bajada>
<seccion>sección</seccion>

SECCIÓN ACTUAL: {sec}
TÍTULO: {titulo}
BAJADA: {bajada}
TEXTO:
{texto[:3500]}""", 600)
    t, b, sc = etiqueta("titulo", crudo), etiqueta("bajada", crudo), etiqueta("seccion", crudo).strip().lower()
    sc = sin_tildes(sc)
    if not t or not b:
        raise Exception("la revisión final no respondió bien")
    if sc not in G.NOMBRE:
        sc = sec
    return conjunciones(marcas_ia(t)).rstrip("."), conjunciones(marcas_ia(b)), sc

def foto_sirve(url, titulo):
    """Descarta fotos con logo o marca de agua de un medio, o que no tienen que ver con la nota (como Datapolítica)."""
    if not url:
        return False
    try:
        crudo = ia_imagen(url, f"""Mirá esta foto, que va a ilustrar una nota titulada: "{titulo}".
Respondé con UNA sola palabra:
- MARCA si tiene logo, marca de agua o texto de un medio de comunicación (por ejemplo Infobae, Clarín, TN, Perfil) encima,
  o si es una placa con mucho texto, un gráfico o una captura de pantalla.
- NO si no tiene nada que ver con el tema de la nota.
- OK en cualquier otro caso.""")
        return "MARCA" not in crudo.upper() and not crudo.strip().upper().startswith("NO")
    except TopeAlcanzado:
        raise
    except Exception as e:
        print(f"   foto: no se pudo revisar ({e}); se deja")
        return True

def foto_se_baja(url):
    """La foto se puede bajar y es una imagen de verdad (no un ícono ni un error)."""
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            tipo = r.headers.get("Content-Type", "")
            datos = r.read(400_000)
        return tipo.startswith("image/") and len(datos) > 8_000
    except Exception:
        return False


def ia_imagen(url, pregunta):
    if ESTADO_D["gasto"] >= TOPE_DIARIO:
        raise TopeAlcanzado()
    r = CLIENTE.messages.create(model=MODELO, max_tokens=5, messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "url", "url": url}}, {"type": "text", "text": pregunta}]}])
    ESTADO_D["gasto"] = round(ESTADO_D["gasto"] + r.usage.input_tokens * PRECIO_ENTRADA + r.usage.output_tokens * PRECIO_SALIDA, 5)
    return r.content[0].text

def controles(titulo, bajada, texto, fuentes_todo, titulos_fuente):
    """Controles sin IA. Si algo falla, la nota no se publica."""
    if not titulo_completo(titulo) or len(titulo) > MAX_TITULO or len(titulo) < 20:
        raise Exception(f"título inválido: {titulo!r}")
    ult = bajada.rstrip(".").rsplit(" ", 1)[-1].lower()
    if len(bajada) > MAX_BAJADA or len(bajada) < 40 or not bajada.endswith(".") or ult in PALABRAS_MALAS:
        raise Exception(f"bajada inválida: {bajada!r}")
    if len(texto.split()) < MIN_PALABRAS * 0.85:
        raise Exception(f"texto corto ({len(texto.split())} palabras)")
    m = nombra_medio(f"{titulo}\n{bajada}\n{texto}")
    if m:
        raise Exception(f"menciona al medio {m}")
    for tf in titulos_fuente:
        if sin_tildes(titulo) == sin_tildes(tf):
            raise Exception("título igual al original")
    prob = datos_inventados(fuentes_todo, f"{titulo}\n{bajada}\n{texto}")
    if prob:
        raise Exception("datos que no están en el original: " + ", ".join(prob))

# ---------------------------------------------------------------- elección de temas
def slug(t):
    t = sin_tildes(t)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:70].rsplit("-", 1)[0] if len(t) > 70 else t

def notas_hechas():
    hechas = []
    for r in glob.glob(os.path.join(CARPETA, "*.json")):
        if os.path.basename(r).startswith("_"):
            continue
        n = leer_json(r, None)
        if n:
            hechas.append(n)
    return hechas

def ya_cubierto(g, hechas, recientes_pal):
    links = {g["link"]} | set(g.get("links", []))
    for n in hechas:
        if links & set(n.get("fuentes", [])):
            return True
    p = g["pal"]
    for q in recientes_pal:
        if p and q and len(p & q) / min(len(p), len(q)) >= 0.5:
            return True
    return False

def elegir(grupos, hechas, por_seccion):
    limite = AHORA - timedelta(days=3)
    recientes_pal = []
    for n in hechas:
        try:
            if datetime.fromisoformat(n["fecha"]) > limite:
                for t in [n["titulo"]] + n.get("titulos_fuente", []):
                    recientes_pal.append(G.palabras(t))
        except Exception:
            pass
    reciente = AHORA - timedelta(hours=14)
    elegidos = {}
    orden = sorted(grupos, key=lambda g: (g["fecha"] > reciente, len(g["medios"]), g["fecha"]), reverse=True)
    for s, _ in G.SECCIONES:
        cand = [g for g in orden if g["sec"] == s and not ya_cubierto(g, hechas, recientes_pal)]
        elegidos[s] = cand[:por_seccion + 3]  # algunos de reserva por si uno no se puede leer
    return elegidos

def agrupar_con_links(notas):
    """Igual que generar.agrupar, pero guarda todas las notas de cada tema (para leer dos fuentes)."""
    grupos = []
    for n in sorted(notas, key=lambda x: x["fecha"], reverse=True):
        p = G.palabras(n["titulo"])
        for g in grupos:
            q = g["pal"]
            if p and q and len(p & q) / min(len(p), len(q)) >= 0.6:
                g["medios"].add(n["medio"])
                if n["medio"] not in {x["medio"] for x in g["todas"]}:
                    g["todas"].append(n)
                g["links"].append(n["link"])
                if not g.get("img") and n.get("img"):
                    g["img"] = n["img"]
                break
        else:
            grupos.append(dict(n, medios={n["medio"]}, pal=p, todas=[n], links=[n["link"]]))
    return grupos

def redactar_tema(g):
    fuentes = []
    candidatas = [g.get("img")] + [n.get("img") for n in g["todas"]]
    for n in g["todas"][:3]:
        try:
            texto, f = leer_original(n["link"])
        except Exception as e:
            print(f"   no se pudo leer {n['medio']}: {e}")
            continue
        candidatas.append(f)
        if len(texto.split()) < 120:
            print(f"   {n['medio']}: texto muy corto ({len(texto.split())} palabras), se descarta")
            continue
        fuentes.append({"titulo": n["titulo"], "bajada": n["resumen"], "texto": texto, "link": n["link"]})
        if len(fuentes) == 2:
            break
    if not fuentes:
        raise Exception("no se pudo leer ninguna nota original completa")
    # REGLA: ninguna nota sale sin foto. Primero se buscan fotos que se puedan bajar (sin gastar IA).
    vistas, fotos = set(), []
    for u in candidatas:
        if u and u not in vistas:
            vistas.add(u)
            if foto_se_baja(u):
                fotos.append(u)
    if not fotos:
        raise Exception("no hay ninguna foto que funcione: la nota no se publica")
    titulo, bajada, texto = reescribir(fuentes)
    sec = g["sec"]
    t2, b2, sec = revision_editor(titulo, bajada, texto, sec)
    original_todo = "\n\n".join(f"{f['titulo']}\n{f['bajada']}\n{f['texto']}" for f in fuentes)
    try:
        controles(t2, b2, texto, original_todo, [n["titulo"] for n in g["todas"]])
        if (t2, b2) != (titulo, bajada):
            print(f"   editor: {titulo!r} -> {t2!r}")
        titulo, bajada = t2, b2
    except Exception as e:
        print(f"   editor: la corrección no pasó los controles ({e}); queda la versión verificada")
    foto = next((u for u in fotos[:4] if foto_sirve(u, titulo)), "")
    if not foto:
        raise Exception("ninguna foto sirve (marca de un medio o no corresponde): la nota no se publica")
    ident = AHORA.astimezone(AR).strftime("%Y%m%d%H%M") + "-" + hashlib.md5(g["link"].encode()).hexdigest()[:4]
    return {
        "id": ident, "slug": f"{slug(titulo)}-{ident[-4:]}", "sec": sec,
        "titulo": titulo, "bajada": bajada,
        "parrafos": [p.strip() for p in re.split(r"\n\s*\n|\n", texto) if p.strip()],
        "img": foto, "pos": "", "fecha": AHORA.isoformat(),
        "cobertura": len(g["medios"]),
        "fuentes": sorted(set(g["links"])), "titulos_fuente": [n["titulo"] for n in g["todas"]],
    }

# ---------------------------------------------------------------- principal
def turno_actual():
    h = HOY_AR.hour
    t = [x for x in TURNOS if h >= x]
    return f"{DIA}-{t[-1]:02d}" if t else None

MAX_PRIMICIAS = 3          # notas extra por día, solo para temas grandes
COBERTURA_PRIMICIA = 3
HORAS_PRIMICIA = 3


def redactar_primicia(grupos, hechas):
    """Tema grande del momento (4 o más medios en las últimas horas) que todavía no tiene nota: se escribe ya."""
    limite = AHORA - timedelta(hours=HORAS_PRIMICIA)
    elegidos = elegir([g for g in grupos if len(g["medios"]) >= COBERTURA_PRIMICIA and g["fecha"] >= limite], hechas, 1)
    cands = sorted([g for lista in elegidos.values() for g in lista], key=lambda g: (len(g["medios"]), g["fecha"]), reverse=True)
    if not cands:
        print("Redacción: sin temas grandes nuevos. Nada que hacer.")
        guardar_json(ESTADO, ESTADO_D)
        return
    for g in cands[:2]:
        print(f"PRIMICIA [{g['sec']}] {g['titulo'][:90]}  ({len(g['medios'])} medios)")
        try:
            n = redactar_tema(g)
        except TopeAlcanzado:
            print("Tope de gasto diario alcanzado.")
            break
        except Exception as e:
            print(f"   descartada: {e}")
            continue
        try:
            G.encuadrar([n])
        except Exception:
            pass
        guardar_json(os.path.join(CARPETA, n["id"] + ".json"), n)
        ESTADO_D["primicias"] = ESTADO_D.get("primicias", 0) + 1
        print(f"   OK: {n['titulo']}")
        break
    guardar_json(ESTADO, ESTADO_D)


def main():
    global CLIENTE
    forzar = os.environ.get("FORZAR", "").lower() in ("1", "si", "sí", "true", "yes")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Redacción: falta la clave ANTHROPIC_API_KEY en GitHub. No se redacta nada.")
        return
    hechas = notas_hechas()
    primera = len(hechas) < 8
    turno = turno_actual()
    solo_primicia = False
    if not forzar and not primera:
        if not turno or ESTADO_D.get("turno") == turno:
            # Fuera de turno: solo los temas grandes (4 o más medios a la vez), entre las 7 y las 23
            if not (7 <= HOY_AR.hour < 23) or ESTADO_D.get("primicias", 0) >= MAX_PRIMICIAS:
                print(f"Redacción: no es horario o ya se hizo este turno ({ESTADO_D.get('turno')}). Nada que hacer.")
                return
            solo_primicia = True
    import anthropic
    CLIENTE = anthropic.Anthropic()
    todas = []
    for medio, sec, url in G.FUENTES:
        try:
            todas += G.leer_fuente(medio, sec, url)
        except Exception as e:
            print(f"FALLA {medio} {sec}: {e}")
    grupos = agrupar_con_links(todas)
    print(f"Redacción: {len(grupos)} temas disponibles, {len(hechas)} notas propias guardadas, gasto de hoy USD {ESTADO_D['gasto']:.3f}")
    if solo_primicia:
        redactar_primicia(grupos, hechas)
        return
    cuantas = ARRANQUE if primera else POR_SECCION
    elegidos = elegir(grupos, hechas, cuantas)
    nuevas = []
    try:
        for ronda in range(cuantas):
            for s, _ in G.SECCIONES:
                hechas_sec = sum(1 for n in nuevas if n["sec"] == s)
                if hechas_sec > ronda:
                    continue
                while elegidos[s]:
                    g = elegidos[s].pop(0)
                    ya = [G.palabras(t) for n in nuevas for t in [n["titulo"]] + n["titulos_fuente"]]
                    if ya_cubierto(g, nuevas, ya):
                        continue
                    print(f"[{s}] {g['titulo'][:90]}  ({len(g['medios'])} medios)")
                    try:
                        n = redactar_tema(g)
                    except TopeAlcanzado:
                        raise
                    except Exception as e:
                        print(f"   descartada: {e}")
                        continue
                    nuevas.append(n)
                    guardar_json(os.path.join(CARPETA, n["id"] + ".json"), n)
                    print(f"   OK: {n['titulo']}  ({len(' '.join(n['parrafos']).split())} palabras)")
                    break
    except TopeAlcanzado:
        print(f"Tope de gasto diario alcanzado (USD {TOPE_DIARIO}). Se sigue en el próximo turno.")
    if nuevas:
        try:
            G.encuadrar(nuevas)
            for n in nuevas:
                guardar_json(os.path.join(CARPETA, n["id"] + ".json"), {k: v for k, v in n.items() if k not in ("fecha_dt",)})
        except Exception as e:
            print("Encuadre de fotos: falla", e)
    if turno:
        ESTADO_D["turno"] = turno
    guardar_json(ESTADO, ESTADO_D)
    print(f"Redacción terminada: {len(nuevas)} notas nuevas. Gasto de hoy: USD {ESTADO_D['gasto']:.3f}")

if __name__ == "__main__":
    main()
