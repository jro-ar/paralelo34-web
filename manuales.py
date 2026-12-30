"""Notas cargadas a mano por Jorge desde Google Drive.

Carpeta pública "Cargar notas" del Drive de paralelo34ar (id en banners/notas_drive.txt), con una
subcarpeta por sección (Política, Economía, ...). Cada documento de Google adentro es una nota:
  1ª línea = título · 2ª línea = bajada · el resto = texto · la foto va pegada adentro del documento.
La nota sale arriba de todo en la portada y en su sección durante HORAS_ARRIBA horas y después
queda como una nota más. Si el documento no tiene foto, no se publica (regla: nunca notas sin foto).
Borrar el documento (mandarlo a la papelera) saca la nota del sitio.
"""
import hashlib, html, os, re, unicodedata
from datetime import datetime, timedelta
from html.parser import HTMLParser

HORAS_ARRIBA = 12


def _norm(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", t)


class _Doc(HTMLParser):
    """Saca de la exportación HTML de un documento de Google los párrafos y las fotos."""
    BLOQUES = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li"}

    def __init__(self):
        super().__init__()
        self.parrafos, self.fotos, self._buf, self._en, self._estilo = [], [], [], 0, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "style":
            self._estilo += 1
        if tag in self.BLOQUES:
            self._en += 1
            self._buf = []
        if tag == "img" and a.get("src"):
            self.fotos.append(a["src"])
        if tag == "br" and self._en:
            self._buf.append(" ")

    def handle_endtag(self, tag):
        if tag == "style":
            self._estilo -= 1
        if tag in self.BLOQUES and self._en:
            self._en -= 1
            t = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if t:
                self.parrafos.append(t)
            self._buf = []

    def handle_data(self, d):
        if self._en and not self._estilo:
            self._buf.append(d)


def _fecha_drive(texto, ahora_ar):
    """La columna de fecha de Drive muestra '14:05' (hoy), '29 dic' o '29/12/26'."""
    t = (texto or "").strip().lower()
    m = re.match(r"(\d{1,2}):(\d{2})", t)
    if m:
        return ahora_ar.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    m = re.match(r"(\d{1,2}) (?:de )?([a-z]{3})", t)
    if m and m.group(2) in meses:
        d = ahora_ar.replace(month=meses.index(m.group(2)) + 1, day=int(m.group(1)), hour=12, minute=0)
        return d if d <= ahora_ar else d.replace(year=d.year - 1)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", t)
    if m:
        a = int(m.group(3)); a += 2000 if a < 100 else 0
        return ahora_ar.replace(year=a, month=int(m.group(2)), day=int(m.group(1)), hour=12, minute=0)
    return ahora_ar


def _listar(bajar, carpeta_id):
    """[(id, nombre, tipo, fecha_texto)] de una carpeta pública de Drive. tipo: carpeta/doc/otro."""
    h = bajar(f"https://drive.google.com/embeddedfolderview?id={carpeta_id}").decode("utf-8", "ignore")
    out = []
    for m in re.finditer(r'<div class="flip-entry" id="entry-([\w-]+)".*?(?=<div class="flip-entry" id=|\Z)', h, re.S):
        b = m.group(0)
        nom = re.search(r'<div class="flip-entry-title">(.*?)</div>', b, re.S)
        fec = re.search(r'<div class="flip-entry-last-modified"><div>(.*?)</div>', b, re.S)
        tipo = "carpeta" if "/folders/" in b else "doc" if "/document/d/" in b else "otro"
        out.append((m.group(1), html.unescape(nom.group(1)).strip() if nom else "", tipo,
                    html.unescape(fec.group(1)).strip() if fec else ""))
    return out


def leer(bajar, carpeta_id, nombres_secciones, ahora_utc, ar, dominio):
    """Devuelve (notas, fotos) — fotos: {ruta_en_el_sitio: bytes}."""
    if not carpeta_id:
        return [], {}
    secciones = {_norm(nom): slug for slug, nom in nombres_secciones.items()}
    secciones.update({_norm(slug): slug for slug in nombres_secciones})
    notas, fotos = [], {}
    ahora_ar = ahora_utc.astimezone(ar)
    try:
        carpetas = _listar(bajar, carpeta_id)
    except Exception as e:
        print("No se pudo leer la carpeta de notas cargadas a mano:", e)
        return [], {}
    for cid, cnom, tipo, _ in carpetas:
        sec = secciones.get(_norm(cnom))
        if tipo != "carpeta" or not sec:
            continue
        try:
            docs = _listar(bajar, cid)
        except Exception as e:
            print("No se pudo leer la carpeta", cnom, e)
            continue
        for did, dnom, dtipo, dfecha in docs:
            if dtipo != "doc":
                continue
            try:
                d = _Doc()
                d.feed(bajar(f"https://docs.google.com/document/d/{did}/export?format=html").decode("utf-8", "ignore"))
                if len(d.parrafos) < 3:
                    print(f"Nota a mano incompleta (faltan título, bajada o texto), no se publica: {dnom}")
                    continue
                if not d.fotos:
                    print(f"Nota a mano sin foto, no se publica: {dnom}")
                    continue
                datos = bajar(d.fotos[0])
                ext = ".png" if datos[:4] == b"\x89PNG" else ".jpg" if datos[:2] == b"\xff\xd8" else ".webp" if datos[8:12] == b"WEBP" else ".gif" if datos[:3] == b"GIF" else ""
                if not ext:
                    print(f"La foto de la nota a mano no es una imagen válida, no se publica: {dnom}")
                    continue
                ruta = f"manual/{did}{ext}"
                fotos[ruta] = datos
                titulo, bajada, texto = d.parrafos[0], d.parrafos[1], d.parrafos[2:]
                slug_base = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()).strip("-")[:70]
                fecha = _fecha_drive(dfecha, ahora_ar).astimezone(ahora_utc.tzinfo)
                notas.append({"propia": True, "manual": True, "slug": f"{slug_base}-{hashlib.md5(did.encode()).hexdigest()[:4]}",
                              "titulo": titulo, "resumen": bajada, "parrafos": texto, "sec": sec,
                              "img": f"{dominio}/{ruta}", "pos": "", "fecha": fecha,
                              "arriba": ahora_utc - fecha < timedelta(hours=HORAS_ARRIBA),
                              "medios": {0}, "link": "", "medio": "Paralelo 34"})
                print(f"Nota cargada a mano: [{sec}] {titulo}")
            except Exception as e:
                print(f"No se pudo leer la nota a mano {dnom}: {e}")
    return notas, fotos
