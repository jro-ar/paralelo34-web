#!/usr/bin/env python3
"""Paralelo 34 - generador del sitio.

Lee los canales RSS oficiales de medios argentinos, arma la portada y las
secciones con el diseño de Paralelo 34 y deja todo en la carpeta _site.
Modo principal: notas propias redactadas con IA (las escribe redactar.py en la
carpeta notas/), cada una con su pagina. Mientras no haya notas propias suficientes
usa el modo de respaldo: titulo + resumen + link a la fuente.
Si no consigue suficientes notas, termina con error y NO se reemplaza el sitio
que ya esta en linea.
"""
import glob, html, json, os, re, shutil, sys, time, unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "_site")
DOMINIO = os.environ.get("SITIO_URL", "https://paralelo34.com.ar").rstrip("/")
AR = timezone(timedelta(hours=-3))
AHORA = datetime.now(timezone.utc)
MAX_HORAS = 36          # notas mas viejas no se muestran
MIN_NOTAS = 25          # si hay menos, no se publica (se deja el sitio anterior)
RESUMEN = 190           # largo maximo del resumen, en caracteres

SECCIONES = [  # slug, nombre
    ("politica", "Política"), ("economia", "Economía"), ("sociedad", "Sociedad"),
    ("policiales", "Policiales"), ("deportes", "Deportes"), ("mundo", "Mundo"),
    ("espectaculos", "Espectáculos"), ("tecnologia", "Tecnología"),
]
NOMBRE = dict(SECCIONES)

FUENTES = [  # medio, seccion, url
    ("Clarín", "politica", "https://www.clarin.com/rss/politica/"),
    ("Clarín", "economia", "https://www.clarin.com/rss/economia/"),
    ("Clarín", "sociedad", "https://www.clarin.com/rss/sociedad/"),
    ("Clarín", "policiales", "https://www.clarin.com/rss/policiales/"),
    ("Clarín", "deportes", "https://www.clarin.com/rss/deportes/"),
    ("Clarín", "mundo", "https://www.clarin.com/rss/mundo/"),
    ("Clarín", "espectaculos", "https://www.clarin.com/rss/espectaculos/"),
    ("Clarín", "tecnologia", "https://www.clarin.com/rss/tecnologia/"),
    ("Infobae", "politica", "https://www.infobae.com/arc/outboundfeeds/rss/category/politica/"),
    ("Infobae", "economia", "https://www.infobae.com/arc/outboundfeeds/rss/category/economia/"),
    ("Infobae", "sociedad", "https://www.infobae.com/arc/outboundfeeds/rss/category/sociedad/"),
    ("Infobae", "deportes", "https://www.infobae.com/arc/outboundfeeds/rss/category/deportes/"),
    ("Infobae", "mundo", "https://www.infobae.com/arc/outboundfeeds/rss/category/america/"),
    ("Infobae", "espectaculos", "https://www.infobae.com/arc/outboundfeeds/rss/category/teleshow/"),
    ("Infobae", "tecnologia", "https://www.infobae.com/arc/outboundfeeds/rss/category/tecno/"),
    ("Perfil", "politica", "https://www.perfil.com/feed/politica"),
    ("Perfil", "economia", "https://www.perfil.com/feed/economia"),
    ("Perfil", "sociedad", "https://www.perfil.com/feed/sociedad"),
    ("Perfil", "deportes", "https://www.perfil.com/feed/deportes"),
    ("Perfil", "mundo", "https://www.perfil.com/feed/internacional"),
    ("Perfil", "tecnologia", "https://www.perfil.com/feed/tecnologia"),
    ("Ámbito", "economia", "https://www.ambito.com/rss/pages/economia.xml"),
    ("Ámbito", "politica", "https://www.ambito.com/rss/pages/politica.xml"),
]

# ---------------------------------------------------------------- lectura
def bajar(url, intentos=2):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Paralelo34; +https://paralelo34.com.ar)"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(2)
    raise err

def limpiar(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()

def cortar(t, n):
    if len(t) <= n:
        return t
    t = t[:n].rsplit(" ", 1)[0].rstrip(",;:-–— ")
    return t + "…"

def fecha(item):
    for tag in ("pubDate", "{http://purl.org/dc/elements/1.1/}date"):
        el = item.find(tag)
        if el is not None and el.text:
            try:
                d = parsedate_to_datetime(el.text.strip())
            except Exception:
                try:
                    d = datetime.fromisoformat(el.text.strip().replace("Z", "+00:00"))
                except Exception:
                    continue
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d
    return None

MRSS = "{http://search.yahoo.com/mrss/}"

def foto(it):
    """Foto principal de la nota, tal como la publica el medio en su canal (igual que en
    Datapolitica y Actualidad, que usan la imagen principal del articulo)."""
    cands = []
    for el in it.findall("enclosure"):
        if "image" in (el.get("type") or "") or re.search(r"\.(jpe?g|png|webp)", el.get("url") or "", re.I):
            cands.append(el.get("url"))
    for tag in ("content", "thumbnail"):
        for el in it.iter(MRSS + tag):
            if (el.get("medium") in (None, "image")) and "video" not in (el.get("type") or ""):
                cands.append(el.get("url"))
    for campo in ("description", "{http://purl.org/rss/1.0/modules/content/}encoded"):
        m = re.search(r'<img[^>]+src=["\']([^"\']+)', it.findtext(campo) or "")
        if m:
            cands.append(html.unescape(m.group(1)))
    for u in cands:
        if u and u.startswith("http") and not re.search(r"logo|icon|favicon|placeholder|pixel", u, re.I):
            return u.replace("http://", "https://", 1)
    return ""

def leer_fuente(medio, sec, url):
    raiz = ET.fromstring(bajar(url))
    notas = []
    for it in raiz.iter("item"):
        tit = limpiar(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        d = fecha(it)
        if not tit or not link.startswith("http") or d is None:
            continue
        if (AHORA - d).total_seconds() > MAX_HORAS * 3600 or d > AHORA + timedelta(hours=1):
            continue
        desc = limpiar(it.findtext("description"))
        if desc.lower().startswith(tit.lower()[:40]):
            desc = ""  # algunos medios repiten el titulo como descripcion
        notas.append({"titulo": tit, "link": link, "fecha": d, "medio": medio,
                      "sec": sec, "resumen": cortar(desc, RESUMEN), "img": foto(it)})
    return notas

# ---------------------------------------------------------------- ordenar
VACIAS = set("el la los las un una unos unas de del al a y o en por para con sin sobre que se su sus es lo como mas más tras ante entre hoy".split())

def palabras(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return {w for w in re.findall(r"[a-z0-9]+", t) if w not in VACIAS and len(w) > 2}

def agrupar(notas):
    """Une notas de distintos medios sobre el mismo hecho."""
    grupos = []
    for n in sorted(notas, key=lambda x: x["fecha"], reverse=True):
        p = palabras(n["titulo"])
        for g in grupos:
            q = g["pal"]
            if p and q and len(p & q) / min(len(p), len(q)) >= 0.6:
                g["medios"].add(n["medio"])
                if not g.get("img") and n.get("img"):
                    g["img"] = n["img"]
                break
        else:
            n = dict(n, medios={n["medio"]}, pal=p)
            grupos.append(n)
    return grupos

# ---------------------------------------------------------------- dolar
def dolar():
    try:
        datos = json.loads(bajar("https://dolarapi.com/v1/dolares"))
    except Exception as e:
        print("Dolar: sin datos", e)
        return None
    quiero = [("oficial", "Oficial"), ("blue", "Blue"), ("bolsa", "MEP"), ("tarjeta", "Tarjeta")]
    filas = []
    for casa, nom in quiero:
        d = next((x for x in datos if x.get("casa") == casa), None)
        if not d:
            continue
        f = lambda v: "—" if v in (None, 0) else "$" + f"{v:,.0f}".replace(",", ".")
        filas.append((nom, f(d.get("compra")), f(d.get("venta"))))
    return filas or None

# ---------------------------------------------------------------- encuadre de fotos
import threading
_HILO = threading.local()
_XML = "haarcascade_frontalface_default.xml"

def _ruta_cascada():
    """Archivo del detector de caras: el que trae OpenCV o, si falta, una copia bajada una vez."""
    import cv2
    ruta = os.path.join(getattr(getattr(cv2, "data", None), "haarcascades", "") or "", _XML)
    if os.path.exists(ruta):
        return ruta
    ruta = os.path.join("/tmp", _XML)
    if not os.path.exists(ruta):
        open(ruta, "wb").write(bajar("https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades/" + _XML))
    return ruta

def _cascada():
    import cv2
    if not hasattr(_HILO, "cas"):
        _HILO.cas = cv2.CascadeClassifier(RUTA_CASCADA)
    return _HILO.cas

RUTA_CASCADA = None

def _encuadre_una(url):
    """Devuelve 'x% y%' para centrar las caras de la foto en el recuadro (como Datapolitica:
    deteccion de caras de OpenCV, no reconoce a nadie). Si no hay caras o falla, None."""
    try:
        import cv2, numpy as np
        data = bajar(url, intentos=1)
        arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if arr is None:
            return None
        h, w = arr.shape
        esc = 640 / max(w, h)
        if esc < 1:
            arr = cv2.resize(arr, (int(w * esc), int(h * esc)))
            h, w = arr.shape
        cas = _cascada()
        if cas.empty():
            return None
        m = max(20, int(min(w, h) * 0.06))
        caras = cas.detectMultiScale(arr, scaleFactor=1.1, minNeighbors=6, minSize=(m, m))
        if len(caras) == 0:
            return None
        mayor = max(c[2] for c in caras)
        caras = [c for c in caras if c[2] >= mayor * 0.4]
        x0 = min(c[0] for c in caras); x1 = max(c[0] + c[2] for c in caras)
        y0 = min(c[1] for c in caras); y1 = max(c[1] + c[3] for c in caras)
        cx = (x0 + x1) / 2 / w * 100
        cy = (y0 + y1) / 2 / h * 100
        return f"{min(max(cx, 0), 100):.0f}% {min(max(cy, 0), 100):.0f}%"
    except Exception:
        return None

def encuadrar(grupos):
    global RUTA_CASCADA
    try:
        import cv2  # noqa
        RUTA_CASCADA = _ruta_cascada()
    except Exception as e:
        print("Encuadre: sin detector de caras, se usa el encuadre comun:", e)
        return
    from concurrent.futures import ThreadPoolExecutor
    urls = sorted({g["img"] for g in grupos if g.get("img")})
    t = time.time()
    with ThreadPoolExecutor(16) as ex:
        pos = dict(zip(urls, ex.map(_encuadre_una, urls)))
    for g in grupos:
        if g.get("img") and pos.get(g["img"]):
            g["pos"] = pos[g["img"]]
    print(f"Encuadre: {sum(1 for v in pos.values() if v)} de {len(urls)} fotos con caras centradas ({time.time()-t:.0f}s)")

# ---------------------------------------------------------------- banners
EXT_IMG = (".jpg", ".jpeg", ".png", ".gif", ".webp")

CARPETAS_BANNERS = [("", "todo"), ("portada", "portada"), ("secciones", "secciones")]

def leer_banners():
    """Banners segun la carpeta donde se suben:
       banners/            -> en todo el sitio
       banners/portada/    -> solo en la portada
       banners/secciones/  -> solo en las secciones
    banners.txt (opcional, en banners/) dice a donde lleva y hasta cuando:
       archivo.jpg | https://sitio.com | 31/01/2027
    Si una imagen no esta en banners.txt y su nombre parece un sitio (ej. edesur.com.ar.jpg),
    lleva a ese sitio. Se ordenan por nombre de archivo (1-..., 2-...)."""
    raiz = os.path.join(BASE, "banners")
    if not os.path.isdir(raiz):
        return []
    datos = {}
    txt = os.path.join(raiz, "banners.txt")
    if os.path.exists(txt):
        for linea in open(txt, encoding="utf-8", errors="ignore"):
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            partes = [x.strip() for x in linea.split("|")]
            datos[partes[0].lower()] = partes[1:]
    hoy = AHORA.astimezone(AR).date()
    lista = []
    for sub, donde in CARPETAS_BANNERS:
        carpeta = os.path.join(raiz, sub)
        if not os.path.isdir(carpeta):
            continue
        for f in os.listdir(carpeta):
            if not f.lower().endswith(EXT_IMG) or not os.path.isfile(os.path.join(carpeta, f)):
                continue
            extra = datos.get(f.lower(), [])
            # Lo simple: todo en el nombre de la imagen -> 1-edesur.com.ar_hasta_31-01-2027.jpg
            base_n = os.path.splitext(f)[0]
            m_h = re.search(r"[_ -]+hasta[_ -]+(\d{1,2})[-_.](\d{1,2})[-_.](\d{2,4})", base_n, re.I)
            if m_h and not any(re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", x) for x in extra):
                extra = extra + [f"{m_h.group(1)}/{m_h.group(2)}/{m_h.group(3)}"]
                base_n = base_n[:m_h.start()]
            link = next((x for x in extra if x.startswith("http") or re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/.*)?$", x.lower())), "")
            hasta = next((x for x in extra if re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", x)), "")
            if hasta:
                d, m, a = hasta.split("/")
                a = int(a) + (2000 if int(a) < 100 else 0)
                try:
                    if datetime(a, int(m), int(d)).date() < hoy:
                        print("Banner vencido, no se muestra:", f)
                        continue
                except ValueError:
                    print("Fecha mal escrita en banners.txt, se ignora:", hasta)
            if not link:
                nombre = re.sub(r"^\d+[-_ ]", "", base_n)  # sin el numero de orden
                if re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", nombre.lower()):
                    link = nombre.lower()
            if link and not link.startswith("http"):
                link = "https://" + link
            lista.append({"archivo": f, "ruta": (sub + "/" if sub else "") + f, "link": link, "donde": donde})
    lista.sort(key=lambda b: b["archivo"].lower())
    print("Banners:", ", ".join(f'{b["ruta"]} ({b["donde"]})' for b in lista) or "ninguno")
    return lista

# ---------------------------------------------------------------- banners desde Google Drive
# Los empleados cargan los banners en el Drive de paralelo34ar@gmail.com, en la carpeta "Banners Paralelo 34"
# (compartida como "cualquier persona con el enlace puede ver"), dentro de las carpetas Portada, Secciones
# o Todo el sitio. El nombre de cada imagen dice orden, sitio del anunciante y fecha de baja:
#   1-edesur.com.ar_hasta_31-01-2027
DRIVE_CARPETA = os.environ.get("DRIVE_BANNERS", "") or (open(os.path.join(BASE, "banners", "drive.txt")).read().strip()
                                                        if os.path.exists(os.path.join(BASE, "banners", "drive.txt")) else "")
NOTAS_DRIVE = (open(os.path.join(BASE, "banners", "notas_drive.txt")).read().strip()
               if os.path.exists(os.path.join(BASE, "banners", "notas_drive.txt")) else "")
from manuales import leer as leer_manuales
DONDE_DRIVE = {"portada": "portada", "secciones": "secciones", "todo el sitio": "todo", "todo": "todo"}

def _drive_listar(carpeta_id):
    """Archivos y carpetas de una carpeta pública de Drive: [(id, nombre, es_carpeta)]."""
    h = bajar(f"https://drive.google.com/embeddedfolderview?id={carpeta_id}").decode("utf-8", "ignore")
    out = []
    for m in re.finditer(r'<div class="flip-entry" id="entry-([\w-]+)".*?<div class="flip-entry-title">(.*?)</div>', h, re.S):
        bloque = m.group(0)
        out.append((m.group(1), html.unescape(m.group(2)).strip(), "/folders/" in bloque or "folder" in bloque.lower()))
    return out

def _datos_nombre(nombre):
    """Del nombre '1-edesur.com.ar_hasta_31-01-2027(.jpg)' saca (link, vencido)."""
    base_n = re.sub(r"\.(jpe?g|png|gif|webp)$", "", nombre.strip(), flags=re.I)
    vencido = False
    m_h = re.search(r"[_ -]+hasta[_ -]+(\d{1,2})[-_./](\d{1,2})[-_./](\d{2,4})", base_n, re.I)
    if m_h:
        d, m_, a = int(m_h.group(1)), int(m_h.group(2)), int(m_h.group(3))
        a += 2000 if a < 100 else 0
        try:
            vencido = datetime(a, m_, d).date() < AHORA.astimezone(AR).date()
        except ValueError:
            print("Fecha mal escrita en el nombre del banner, se ignora:", nombre)
        base_n = base_n[:m_h.start()]
    sitio = re.sub(r"^\d+\s*[-_ ]\s*", "", base_n).strip().lower()
    sitio = re.sub(r"^https?://", "", sitio).replace(" ", "")
    link = "https://" + sitio if re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/.*)?$", sitio) else ""
    return link, vencido

def leer_banners_drive():
    if not DRIVE_CARPETA:
        return []
    lista = []
    try:
        for cid, cnombre, es_carpeta in _drive_listar(DRIVE_CARPETA):
            donde = DONDE_DRIVE.get(cnombre.strip().lower())
            if not es_carpeta or not donde:
                continue
            for fid, nombre, sub in _drive_listar(cid):
                if sub:
                    continue
                link, vencido = _datos_nombre(nombre)
                if vencido:
                    print("Banner de Drive vencido, no se muestra:", nombre)
                    continue
                try:
                    datos = bajar(f"https://drive.google.com/uc?export=download&id={fid}")
                except Exception as e:
                    print("Banner de Drive que no se pudo bajar:", nombre, e)
                    continue
                ext = ".png" if datos[:4] == b"\x89PNG" else ".gif" if datos[:3] == b"GIF" else ".webp" if datos[8:12] == b"WEBP" else ".jpg" if datos[:2] == b"\xff\xd8" else ""
                if not ext or len(datos) > 3_000_000:
                    print("Archivo de Drive que no es una imagen válida, se ignora:", nombre)
                    continue
                lista.append({"archivo": nombre, "ruta": f"drive/{fid}{ext}", "link": link, "donde": donde, "contenido": datos})
    except Exception as e:
        print("No se pudo leer la carpeta de banners de Drive:", e)
        return []
    return lista

def banners_html(bs, pref, actual):
    bs = [b for b in bs if b["donde"] == "todo" or b["donde"] == ("secciones" if actual else "portada")]
    if not bs:
        return ""
    items = []
    for b in bs:
        img = f'<img src="{pref}banners/{E(b["ruta"])}" alt="Publicidad" loading="lazy" width="300">'
        items.append(f'<a href="{E(b["link"])}" target="_blank" rel="sponsored noopener">{img}</a>' if b["link"] else img)
    return '<div class="ads"><span class="adl">Publicidad</span>' + "".join(items) + "</div>"

# ---------------------------------------------------------------- html
E = html.escape
LOGO = open(os.path.join(BASE, "assets", "logo.svgfrag"), encoding="utf-8").read()
COLORES = [("#0E1B2C", "#FFB400"), ("#1D3A5F", "#FFFFFF"), ("#FFB400", "#0E1B2C"), ("#2B4A3F", "#FFB400"), ("#5B2333", "#FFFFFF")]
SEC_COLOR = {s: i % len(COLORES) for i, (s, _) in enumerate(SECCIONES)}

def ilustracion(n, i):
    b, f = COLORES[(SEC_COLOR.get(n["sec"], 0) + i) % len(COLORES)]
    img = ""
    if n.get("img"):
        carga = "eager" if i == 0 else "lazy"
        pos = f' style="object-position:{n["pos"]}"' if n.get("pos") else ""
        img = (f'<img src="{E(n["img"])}" alt="" loading="{carga}" decoding="async"{pos} '
               f'referrerpolicy="no-referrer" onerror="var a=this.closest(\'.grid a,.side a\');if(a)a.remove();else this.remove()">')
    y = 55 + (i * 7) % 25
    x = 30 + (i * 23) % 100
    return (f'<div class="ph" style="background:{b}"><svg viewBox="0 0 160 90" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
            f'<circle cx="{x}" cy="{y-8}" r="22" fill="{f}" opacity=".9"/><rect x="0" y="{y}" width="160" height="4" fill="{f}"/></svg>{img}</div>')

def hora(d):
    d = d.astimezone(AR)
    hoy = AHORA.astimezone(AR).date()
    return d.strftime("%H:%M") if d.date() == hoy else d.strftime("%d/%m %H:%M")

def fuente(n):
    if n.get("propia"):
        return f'<span class="src">Redacción Paralelo 34 · {hora(n["fecha"])}</span>'
    otros = len(n["medios"]) - 1
    extra = f" · también en {otros} medio{'s' if otros > 1 else ''} más" if otros > 0 else ""
    return f'<span class="src">{E(n["medio"])} · {hora(n["fecha"])}{extra}</span>'

def enlace(n, adentro, pref=""):
    if n.get("propia"):
        return f'<a href="{pref}nota/{E(n["slug"])}/">{adentro}</a>'
    return f'<a href="{E(n["link"])}" target="_blank" rel="noopener">{adentro}</a>'

ETIQUETA_GOOGLE = "G-QN2F5G26H7"   # Google Analytics (paralelo34ar@gmail.com)
BANNERS = []
CSS = open(os.path.join(BASE, "estilo.css"), encoding="utf-8").read()

def pagina(titulo, desc, ruta, actual, pref, lead, side, grid, rank, dol, tick):
    ads = banners_html(BANNERS, pref, actual)
    ads_movil = ads
    lead_html = enlace(lead, ilustracion(lead, 0) + f'<span class="tag">{NOMBRE[lead["sec"]]}</span><h1>{E(lead["titulo"])}</h1>'
                       + (f'<p>{E(lead["resumen"])}</p>' if lead["resumen"] else "") + fuente(lead), pref)
    side_html = "".join(enlace(n, ilustracion(n, i + 1) + f'<div><span class="tag">{NOMBRE[n["sec"]]}</span><h3>{E(n["titulo"])}</h3>{fuente(n)}</div>', pref)
                        for i, n in enumerate(side))
    grid_html = "".join(enlace(n, ilustracion(n, i + 4) + f'<span class="tag">{NOMBRE[n["sec"]]}</span><h3>{E(n["titulo"])}</h3>'
                               + (f'<p>{E(n["resumen"])}</p>' if n["resumen"] else "") + fuente(n), pref)
                        for i, n in enumerate(grid))
    rank_html = "".join("<li>" + enlace(n, "<h3>" + E(n["titulo"]) + "</h3>", pref) + "</li>" for n in rank)
    propias = lead.get("propia")
    dol_html = ""
    if dol:
        filas = "".join(f"<span>{a}</span><b>{b}</b><b>{c}</b>" for a, b, c in dol)
        dol_html = (f'<div class="box"><h2 class="sec">Dólar hoy</h2><div class="k"><span class="h"></span><span class="h">Compra</span>'
                    f'<span class="h">Venta</span>{filas}</div><p class="note" style="margin:12px 0 0">Actualizado {hora(AHORA)} · Fuente: DolarApi</p></div>')
    tick_html = "   ·   ".join(E(n["titulo"]) for n in tick)
    ld = {"@context": "https://schema.org", "@type": "WebSite" if not actual else "CollectionPage",
          "name": "Paralelo 34", "url": DOMINIO + ruta, "inLanguage": "es-AR"}
    cuerpo = f"""
 {"" if propias else '<p class="note">Resumen de lo que publican los medios argentinos. Cada nota abre en su fuente original.</p>'}
 <section class="hero">{lead_html}<div class="side">{side_html}</div></section>
 {ads_movil.replace('class="ads"', 'class="ads movil"', 1) if ads_movil else ""}
 <div class="cols">
  <section><h2 class="sec">{"Lo último" if not actual else NOMBRE[actual]}</h2><div class="grid">{grid_html}</div></section>
  <aside>
   {ads}
   <div class="box"><h2 class="sec">{"Destacadas" if propias else "Lo más cubierto"}</h2><ol class="rank">{rank_html}</ol>{"" if propias else '<p class="note" style="margin:10px 0 0">Los temas que más medios están publicando.</p>'}</div>
   {dol_html}
  </aside>
 </div>"""
    return documento(titulo, desc, ruta, actual, pref, tick_html, cuerpo, ld)

def documento(titulo, desc, ruta, actual, pref, tick_html, cuerpo, ld, og_img="", og_tipo="website"):
    nav = "".join(f'<a href="{pref}{s}{"/" if s else ""}"{' aria-current="page"' if s == actual else ""}>{n}</a>'
                  for s, n in [("", "Portada")] + SECCIONES).replace('href=""', 'href="./"')
    fnav = "".join(f'<a href="{pref}{s}{"/" if s else ""}">{n}</a>' for s, n in SECCIONES)
    canon = DOMINIO + ruta
    hoy = AHORA.astimezone(AR)
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    fecha_txt = f"{dias[hoy.weekday()]}, {hoy.day} de {meses[hoy.month-1]} de {hoy.year}"
    og_img = og_img or f"{DOMINIO}/assets/compartir.png"
    return f"""<!DOCTYPE html>
<html lang="es-AR">
<head>
<script async src="https://www.googletagmanager.com/gtag/js?id={ETIQUETA_GOOGLE}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{ETIQUETA_GOOGLE}');</script>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(titulo)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="{og_tipo}"><meta property="og:site_name" content="Paralelo 34">
<meta property="og:title" content="{E(titulo)}"><meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{canon}"><meta property="og:image" content="{E(og_img)}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:site" content="@Paralelo34AR">
<link rel="icon" type="image/png" sizes="32x32" href="{pref}assets/favicon-32.png">
<link rel="apple-touch-icon" href="{pref}assets/apple-touch-icon.png">
<meta name="theme-color" content="#0E1B2C">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap" rel="stylesheet">
<style>{CSS}</style>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
</head>
<body>
<header>
 <div class="w">
  <div class="top"><span>{fecha_txt}</span><span>Buenos Aires · 34° Sur</span></div>
  <div class="bar">
   <a href="{pref or './'}" aria-label="Paralelo 34, ir a la portada">{LOGO}</a>
   <a class="x" href="https://x.com/Paralelo34AR" target="_blank" rel="noopener"><svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M18.2 2h3.4l-7.4 8.5L23 22h-6.8l-5.3-7-6.1 7H1.4l7.9-9.1L1 2h7l4.8 6.4L18.2 2Zm-1.2 18h1.9L7.1 4H5.1L17 20Z"/></svg><span>Seguinos</span></a>
  </div>
 </div>
 <nav aria-label="Secciones"><div class="w">{nav}</div></nav>
 <div class="tick"><div class="w"><b>Último momento</b><span>{tick_html}</span></div></div>
</header>
<main class="w">{cuerpo}
</main>
<footer>
 <div class="w">
  <div>{LOGO}<p style="margin:0">Te contamos las noticias de punta a punta.<br><b style="color:#fff">Paralelo 34. Las noticias que cruzan el país.</b></p></div>
  <div><h4>Secciones</h4>{fnav}</div>
  <div><h4>Paralelo 34</h4><a href="https://x.com/Paralelo34AR" target="_blank" rel="noopener">X: @Paralelo34AR</a></div>
 </div>
 <div class="copy">© {hoy.year} Paralelo 34 · paralelo34.com.ar · Actualizado {hora(AHORA)}</div>
</footer>
</body>
</html>
"""

def fecha_larga(d):
    d = d.astimezone(AR)
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{d.day} de {meses[d.month-1]} de {d.year} · {d.strftime('%H:%M')}"

def pagina_nota(n, relacionadas, tick_html):
    """Pagina propia de cada nota redactada por Paralelo 34."""
    pref = "../../"
    ruta = f"/nota/{n['slug']}/"
    foto = ""
    if n.get("img"):
        pos = f' style="object-position:{n["pos"]}"' if n.get("pos") else ""
        foto = (f'<figure class="nf"><img src="{E(n["img"])}" alt="{E(n["titulo"])}" decoding="async"{pos} '
                f'referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></figure>')
    texto = "".join(f"<p>{E(p)}</p>" for p in n["parrafos"])
    ads = banners_html(BANNERS, pref, n["sec"])
    rel = "".join("<li>" + enlace(r, "<h3>" + E(r["titulo"]) + "</h3>", pref) + "</li>" for r in relacionadas)
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": n["titulo"], "description": n["resumen"],
          "datePublished": n["fecha"].isoformat(), "dateModified": n["fecha"].isoformat(), "inLanguage": "es-AR",
          "articleSection": NOMBRE[n["sec"]], "mainEntityOfPage": DOMINIO + ruta,
          "author": {"@type": "Organization", "name": "Redacción Paralelo 34", "url": DOMINIO},
          "publisher": {"@type": "Organization", "name": "Paralelo 34", "url": DOMINIO,
                        "logo": {"@type": "ImageObject", "url": f"{DOMINIO}/assets/icono-512.png"}}}
    if n.get("img"):
        ld["image"] = [n["img"]]
    cuerpo = f"""
 <div class="cols">
  <article class="nota">
   <a class="tag" href="{pref}{n["sec"]}/">{NOMBRE[n["sec"]]}</a>
   <h1>{E(n["titulo"])}</h1>
   <p class="baj">{E(n["resumen"])}</p>
   <p class="src">Redacción Paralelo 34 · {fecha_larga(n["fecha"])}</p>
   {foto}
   {ads.replace('class="ads"', 'class="ads movil"', 1) if ads else ""}
   <div class="txt">{texto}</div>
   <a class="segui" href="https://x.com/intent/follow?screen_name=Paralelo34AR" target="_blank" rel="noopener"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M18.2 2h3.4l-7.4 8.5L23 22h-6.8l-5.3-7-6.1 7H1.4l7.9-9.1L1 2h7l4.8 6.4L18.2 2Zm-1.2 18h1.9L7.1 4H5.1L17 20Z"/></svg><span><b>Seguí a Paralelo 34 en X</b><small>Las noticias que cruzan el país, al momento.</small></span><em>Seguir</em></a>
  </article>
  <aside>
   {ads}
   <div class="box"><h2 class="sec">Más de {NOMBRE[n["sec"]]}</h2><ol class="rank">{rel}</ol></div>
  </aside>
 </div>"""
    return documento(f"{n['titulo']} – Paralelo 34", n["resumen"], ruta, n["sec"], pref, tick_html, cuerpo, ld,
                     og_img=n.get("img", ""), og_tipo="article")

def fotos_que_funcionan(urls):
    """Prueba (en paralelo) que cada foto se pueda bajar. Devuelve el conjunto de las que andan."""
    from concurrent.futures import ThreadPoolExecutor
    def prueba(u):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-20000"})
            with urllib.request.urlopen(req, timeout=12) as r:
                tipo = r.headers.get("Content-Type", "")
                return u if tipo.startswith("image/") and len(r.read(20001)) > 2000 else None
        except Exception:
            return None
    with ThreadPoolExecutor(16) as ex:
        return {u for u in ex.map(prueba, set(urls)) if u}

def cargar_propias():
    """Notas redactadas por redactar.py (carpeta notas/)."""
    lista = []
    for r in glob.glob(os.path.join(BASE, "notas", "*.json")):
        if os.path.basename(r).startswith("_"):
            continue
        try:
            d = json.load(open(r, encoding="utf-8"))
            if d.get("sec") not in NOMBRE or not d.get("titulo") or not d.get("parrafos"):
                continue
            lista.append({"propia": True, "slug": d["slug"], "titulo": d["titulo"], "resumen": d["bajada"],
                          "parrafos": d["parrafos"], "sec": d["sec"], "img": d.get("img", ""), "pos": d.get("pos", ""),
                          "fecha": datetime.fromisoformat(d["fecha"]), "medios": set(range(max(1, d.get("cobertura", 1)))),
                          "link": "", "medio": "Paralelo 34"})
        except Exception as e:
            print("Nota propia con error, se ignora:", r, e)
    lista.sort(key=lambda n: n["fecha"], reverse=True)
    return lista

def armar(notas, actual, dol):
    """Reparte las notas en los bloques de la pagina."""
    por_cobertura = sorted(notas, key=lambda n: (len(n["medios"]), n["fecha"]), reverse=True)
    arriba = sorted([n for n in notas if n.get("arriba")], key=lambda n: n["fecha"], reverse=True)
    lead = arriba[0] if arriba else por_cobertura[0]  # las notas cargadas a mano van primero
    resto = [n for n in notas if n is not lead]
    if not actual:
        # portada: variedad de secciones en los destacados
        side, vistas = [n for n in arriba[1:3]], {lead["sec"]}
        for n in sorted([n for n in resto if n not in side], key=lambda n: (len(n["medios"]), n["fecha"]), reverse=True):
            if n["sec"] not in vistas:
                side.append(n); vistas.add(n["sec"])
            if len(side) == 3:
                break
    else:
        side = (arriba[1:3] + [n for n in resto if n not in arriba])[:3]
    usados = {id(lead)} | {id(n) for n in side}
    grid = [n for n in resto if id(n) not in usados][:24 if not actual else 30]
    rank = [n for n in por_cobertura if len(n["medios"]) > 1][:5] or por_cobertura[:5]
    tick = notas[:5]
    return lead, side, grid, rank, dol, tick

MIN_PROPIAS = 8           # con menos notas propias se usa el modo de respaldo (fuentes RSS)
DIAS_PORTADA = 4          # en portada y secciones se muestran las notas propias de los ultimos dias

def main():
    propias = cargar_propias()
    todas, fallas = [], []
    if len(propias) >= MIN_PROPIAS:
        modo = "propias"
        # REGLA: en portada y secciones solo van notas con foto que funcione (nunca el dibujo de reemplazo)
        recientes = propias[:150]
        ok = fotos_que_funcionan([n["img"] for n in recientes if n.get("img")])
        sin = [n["titulo"] for n in recientes if n.get("img") not in ok]
        if sin:
            print(f"Notas sin foto que funcione (no van en portada ni secciones): {len(sin)}")
        paginas = propias  # todas las notas mantienen su página (los links de X no se rompen)
        propias = [n for n in propias if n.get("img") in ok]
        if len(propias) < MIN_PROPIAS:  # si falló la prueba de fotos (por ej. sin internet), no se vacía el sitio
            print("La prueba de fotos falló casi entera: se usan las notas con foto sin probar")
            propias = [n for n in paginas if n.get("img")]
        limite = AHORA - timedelta(days=DIAS_PORTADA)
        grupos = [n for n in propias if n["fecha"] >= limite]
        if len(grupos) < MIN_PROPIAS:
            grupos = propias[:60]
        print(f"Modo notas propias: {len(propias)} notas guardadas, {len(grupos)} en portada/secciones")
    else:
        modo = "respaldo"
        for medio, sec, url in FUENTES:
            try:
                n = leer_fuente(medio, sec, url)
                print(f"OK   {medio:8} {sec:13} {len(n):3} notas")
                todas += n
            except Exception as e:
                fallas.append(url)
                print(f"FALLA {medio:8} {sec:13} {e}")
        grupos = agrupar(todas)
        print(f"Modo respaldo. Total: {len(todas)} notas, {len(grupos)} temas ({sum(1 for g in grupos if g.get('img'))} con foto), {len(fallas)} fuentes con falla")
        if len(grupos) < MIN_NOTAS:
            print("Muy pocas notas: no se publica para no romper el sitio.")
            sys.exit(1)
        encuadrar(grupos)
    fotos_manuales = {}
    if modo == "propias":
        # notas cargadas a mano desde el Drive de paralelo34ar (carpeta "Cargar notas")
        manuales, fotos_manuales = leer_manuales(bajar, NOTAS_DRIVE, NOMBRE, AHORA, AR, DOMINIO)
        if manuales:
            paginas = sorted(manuales + paginas, key=lambda n: n["fecha"], reverse=True)
            propias = sorted(manuales + propias, key=lambda n: n["fecha"], reverse=True)
            grupos = sorted(manuales + grupos, key=lambda n: n["fecha"], reverse=True)
    dol = dolar()
    global BANNERS
    BANNERS = leer_banners() + leer_banners_drive()
    BANNERS.sort(key=lambda b: b["archivo"].lower())
    print("Banners en total:", len(BANNERS))
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    shutil.copytree(os.path.join(BASE, "assets"), os.path.join(OUT, "assets"),
                    ignore=shutil.ignore_patterns("*.svgfrag"))
    if BANNERS:
        for b in BANNERS:
            dest = os.path.join(OUT, "banners", b["ruta"])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if b.get("contenido"):
                open(dest, "wb").write(b["contenido"])
                continue
            shutil.copy(os.path.join(BASE, "banners", b["ruta"]), dest)
    for ruta, datos in fotos_manuales.items():
        dest = os.path.join(OUT, ruta)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(datos)
    def escribir(ruta, contenido):
        dest = os.path.join(OUT, ruta.strip("/"), "index.html") if ruta != "/" else os.path.join(OUT, "index.html")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "w", encoding="utf-8").write(contenido)
    escribir("/", pagina("Paralelo 34 – Las noticias que cruzan el país",
                         "Paralelo 34. Las noticias que cruzan el país: política, economía, sociedad, policiales, deportes y más.",
                         "/", "", "", *armar(grupos, "", dol)))
    rutas = [("/", AHORA)]
    for s, nom in SECCIONES:
        ns = [g for g in grupos if g["sec"] == s]
        if modo == "propias" and len(ns) < 6:
            ns = [g for g in propias if g["sec"] == s][:30]
        if len(ns) < 4:
            print(f"Seccion {s}: pocas notas ({len(ns)}), se arma igual con lo que hay")
        if not ns:
            ns = grupos[:12]  # nunca una seccion vacia: se muestran las ultimas notas
        escribir(f"/{s}/", pagina(f"{nom} – Paralelo 34", f"Las últimas noticias de {nom.lower()} en Argentina y el mundo.",
                                  f"/{s}/", s, "../", *armar(ns, s, dol)))
        rutas.append((f"/{s}/", AHORA))
    if modo == "propias":
        tick_html = "   ·   ".join(E(n["titulo"]) for n in propias[:5])
        for n in paginas[:3000]:
            rel = [r for r in propias if r["sec"] == n["sec"] and r is not n][:6]
            escribir(f"/nota/{n['slug']}/", pagina_nota(n, rel, tick_html))
            rutas.append((f"/nota/{n['slug']}/", n["fecha"]))
        print(f"Paginas de notas: {min(len(paginas), 3000)}")
    open(os.path.join(OUT, "sitemap.xml"), "w").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{DOMINIO}{r}</loc><lastmod>{d.strftime('%Y-%m-%d')}</lastmod></url>\n" for r, d in rutas)
        + "</urlset>\n")
    open(os.path.join(OUT, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\n\nSitemap: {DOMINIO}/sitemap.xml\n")
    open(os.path.join(OUT, "404.html"), "w", encoding="utf-8").write(
        '<!DOCTYPE html><html lang="es-AR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Página no encontrada – Paralelo 34</title><meta http-equiv="refresh" content="3;url={DOMINIO}/"></head>'
        f'<body style="font-family:sans-serif;text-align:center;padding:60px">La página no existe. Te llevamos a la <a href="{DOMINIO}/">portada</a>.</body></html>')
    if os.path.exists(os.path.join(BASE, "CNAME")):
        shutil.copy(os.path.join(BASE, "CNAME"), OUT)
    open(os.path.join(OUT, "estado.json"), "w").write(json.dumps(
        {"actualizado": AHORA.isoformat(), "modo": modo, "notas_propias": len(propias),
         "notas_fuentes": len(todas), "temas": len(grupos),
         "temas_con_foto": sum(1 for g in grupos if g.get("img")), "fuentes_con_falla": fallas}, ensure_ascii=False, indent=1))
    print("Sitio armado en _site:", len(rutas), "paginas")

if __name__ == "__main__":
    main()
