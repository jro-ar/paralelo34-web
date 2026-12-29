#!/usr/bin/env python3
"""Paralelo 34 - publica en X (@Paralelo34AR). Plan de crecimiento.

Mismo método que Actualidad Nacional y Datapolítica: navegador automático con la sesión de la
cuenta (claves PARALELO_X_AUTH_TOKEN y PARALELO_X_CT0 guardadas en GitHub), sin pagar la API de X.

Qué publica (una cosa por corrida; las corridas son cada 15-30 min):
  1. HILO "Lo que tenés que saber hoy" (8 a 11 hs, una vez por día): las 5 noticias clave, de secciones distintas.
  2. DATO DEL DÍA con placa propia (lunes a viernes, 18 a 21 hs): así cerró el dólar, con la variación del día.
  3. NOTAS: título + dato clave (bajada) + foto; el link va como segundo post del hilo.
     Solo en horarios pico (8-10, 12-14 y 19-23), una cada 55 minutos como mínimo, máximo 8 por día.
     Los temas grandes (PRIMICIA: 3 o más medios a la vez) salen fuera de los horarios pico, entre las 8 y las 23.
Reglas fijas: sin arrobas, sin hashtags, sin responder ni polemizar. Sin foto no se tuitea una nota.
Este script no guarda el estado: deja el resultado en x_result.json y el proceso lo guarda (guardar_x.py).
"""
import glob, json, os, re, sys, tempfile, time
from datetime import datetime, timedelta, timezone

AR = timezone(timedelta(hours=-3))
AHORA = datetime.now(timezone.utc)
HOY = AHORA.astimezone(AR)
DIA = HOY.strftime("%Y-%m-%d")
BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(BASE, "notas")
ESTADO = os.path.join(CARPETA, "_x.json")
RESULTADO = os.path.join(BASE, "x_result.json")
ERROR = os.path.join(BASE, "x_error.txt")
DOMINIO = "https://paralelo34.com.ar"
USUARIO = "Paralelo34AR"

MAX_DIA = 8                       # notas por día (sin contar hilo y dato)
MINUTOS_ENTRE_TUITS = 55
MINUTOS_PRIMICIA = 30
HORAS = (8, 23)
PICOS = [(8, 10), (12, 14), (19, 23)]
HORAS_HILO = (8, 11)
HORAS_DATO = (18, 21)
VENTANA_H = 16                    # antigüedad máxima de una nota para tuitearla
COBERTURA_PRIMICIA = 3

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def leer(ruta, defecto):
    try:
        return json.load(open(ruta, encoding="utf-8"))
    except Exception:
        return defecto


def error(motivo):
    print("✗", motivo)
    open(ERROR, "w", encoding="utf-8").write(motivo)


def utm(url, campania):
    return f"{url}?utm_source=x&utm_medium=social&utm_campaign={campania}"


def notas_propias():
    out = []
    for r in glob.glob(os.path.join(CARPETA, "2*.json")):
        n = leer(r, None)
        if n and n.get("titulo") and n.get("slug"):
            n["_f"] = datetime.fromisoformat(n["fecha"])
            out.append(n)
    return out


# ---------------------------------------------------------------- qué toca publicar ahora
def tarea():
    """Devuelve ("hilo", datos) / ("dato", datos) / ("nota", nota) o None."""
    est = leer(ESTADO, {})
    if est.get("pausado"):
        print("Publicación en X en pausa:", est.get("motivo", ""))
        return None
    if not (HORAS[0] <= HOY.hour < HORAS[1]):
        print(f"Fuera de horario ({HOY:%H:%M}).")
        return None
    if HORAS_HILO[0] <= HOY.hour < HORAS_HILO[1] and est.get("hilo") != DIA:
        h = armar_hilo()
        if h:
            return ("hilo", h)
    if HOY.weekday() < 5 and HORAS_DATO[0] <= HOY.hour < HORAS_DATO[1] and est.get("dato") != DIA:
        d = datos_dolar(est)
        if d:
            return ("dato", d)
    n = elegir(est)
    return ("nota", n) if n else None


def elegir(est):
    """Nota a tuitear ahora, o None."""
    hechos_hoy = sum(1 for x in est.get("tuits", []) if x.get("dia") == DIA and not x.get("saltada"))
    if hechos_hoy >= MAX_DIA:
        print(f"Ya se tuitearon {hechos_hoy} notas hoy (máximo {MAX_DIA}).")
        return None
    ya = {x["id"] for x in est.get("tuits", [])}
    cands = []
    for n in notas_propias():
        if n["id"] in ya or not n.get("img"):
            continue
        if AHORA - n["_f"] > timedelta(hours=VENTANA_H) or AHORA - n["_f"] < timedelta(minutes=8):
            continue  # muy vieja, o recién hecha (todavía se está publicando en la web)
        cands.append(n)
    if not cands:
        print("No hay notas nuevas para tuitear.")
        return None
    cands.sort(key=lambda n: (n.get("cobertura", 1), n["_f"]), reverse=True)
    mejor = cands[0]
    primicia = mejor.get("cobertura", 1) >= COBERTURA_PRIMICIA and AHORA - mejor["_f"] < timedelta(hours=3)
    en_pico = any(a <= HOY.hour < b for a, b in PICOS)
    if not en_pico and not primicia:
        print(f"Fuera de horario pico ({HOY:%H:%M}) y sin tema grande.")
        return None
    hechos = [x for x in est.get("tuits", []) if x.get("ts")]
    if hechos:
        ultimo = max(datetime.fromisoformat(x["ts"]) for x in hechos)
        espera = MINUTOS_PRIMICIA if primicia else MINUTOS_ENTRE_TUITS
        if AHORA - ultimo < timedelta(minutes=espera):
            print(f"El último tuit fue hace menos de {espera} minutos.")
            return None
    return mejor


# ---------------------------------------------------------------- hilo de la mañana
def armar_hilo():
    desde = AHORA - timedelta(hours=24)
    ns = sorted([n for n in notas_propias() if n["_f"] >= desde],
                key=lambda n: (n.get("cobertura", 1), n["_f"]), reverse=True)
    elegidas, secs = [], set()
    for n in ns:
        if n["sec"] in secs:
            continue
        elegidas.append(n)
        secs.add(n["sec"])
        if len(elegidas) == 5:
            break
    if len(elegidas) < 3:
        print("Hilo: no hay suficientes notas de las últimas 24 horas.")
        return None
    fecha = f"{DIAS[HOY.weekday()]} {HOY.day} de {MESES[HOY.month - 1]}"
    textos = [f"Lo que tenés que saber hoy, {fecha}:"]
    for i, n in enumerate(elegidas, 1):
        url = utm(f"{DOMINIO}/nota/{n['slug']}/", "hilo-" + n["id"])
        t = f"{i}. {n['titulo']}\n\n{n['bajada']}\n\n{url}"
        if len(n["titulo"]) + len(n["bajada"]) + 30 > 270:   # X cuenta cada link como 23 caracteres
            t = f"{i}. {n['titulo']}\n\n{url}"
        textos.append(t)
    return {"textos": textos, "foto_url": next((n["img"] for n in elegidas if n.get("img")), ""),
            "ids": [n["id"] for n in elegidas]}


# ---------------------------------------------------------------- dato del día: dólar
def num(v):
    return f"${v:,.0f}".replace(",", ".")


def datos_dolar(est):
    import requests
    try:
        d = requests.get("https://dolarapi.com/v1/dolares", timeout=30).json()
    except Exception as e:
        print("Dato del día: no se pudo leer el dólar:", e)
        return None
    casas = {x["casa"]: x for x in d}
    filas = []
    for casa, nombre in (("blue", "Blue"), ("oficial", "Oficial"), ("bolsa", "MEP"), ("contadoconliqui", "CCL")):
        x = casas.get(casa)
        if not x or not x.get("venta"):
            continue
        try:
            f = datetime.fromisoformat(x["fechaActualizacion"].replace("Z", "+00:00")).astimezone(AR)
        except Exception:
            continue
        if f.strftime("%Y-%m-%d") != DIA:
            continue  # sin cotización de hoy (feriado o fin de semana): no se inventa nada
        filas.append({"casa": casa, "nombre": nombre, "venta": float(x["venta"])})
    if len(filas) < 2 or filas[0]["casa"] != "blue":
        print("Dato del día: no hay cotizaciones de hoy (¿feriado?).")
        return None
    previo = est.get("dolar_previo", {})
    for f in filas:
        p = previo.get(f["casa"])
        f["var"] = (f["venta"] - p) if p else None
    return {"filas": filas, "hoy": {f["casa"]: f["venta"] for f in filas}}


def texto_dato(d):
    fecha = f"{DIAS[HOY.weekday()]} {HOY.day}/{HOY.month:02d}"
    L = [f"Así cerró el dólar hoy, {fecha}:", ""]
    for f in d["filas"]:
        v = ""
        if f["var"]:
            v = f" ({'+' if f['var'] > 0 else '-'}{num(abs(f['var']))})"
        L.append(f"{f['nombre']}: {num(f['venta'])}{v}")
    return "\n".join(L)


def crear_placa(d, nav):
    """Placa 1200x675 con la marca, hecha con el navegador. Devuelve la ruta del PNG."""
    logo = open(os.path.join(BASE, "assets", "logo.svgfrag"), encoding="utf-8").read()
    fecha = f"{DIAS[HOY.weekday()].capitalize()} {HOY.day} de {MESES[HOY.month - 1]} de {HOY.year}"
    filas = ""
    for f in d["filas"]:
        var = ""
        if f["var"]:
            color = "#4ADE80" if f["var"] < 0 else "#FF6B6B"
            var = f'<span class="v" style="color:{color}">{"▲" if f["var"] > 0 else "▼"} {num(abs(f["var"]))}</span>'
        filas += f'<div class="f"><span class="n">{f["nombre"]}</span><span class="p">{num(f["venta"])}</span>{var}</div>'
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;800&display=swap" rel="stylesheet">
<style>
*{{margin:0;box-sizing:border-box}}body{{width:1200px;height:675px;background:#0E1B2C;color:#fff;
font-family:Montserrat,Arial,sans-serif;padding:40px 70px;position:relative;overflow:hidden}}
.logo{{height:52px;width:auto}} h1{{font-size:54px;font-weight:800;margin:22px 0 4px;letter-spacing:-1px}}
.d{{color:#FFB400;font-size:26px;font-weight:600;margin-bottom:18px}}
.f{{display:flex;align-items:baseline;gap:28px;padding:7px 0;border-top:2px solid rgba(255,255,255,.12)}}
.n{{width:240px;font-size:30px;font-weight:600;color:#cfd6df}}.p{{font-size:42px;font-weight:800}}
.v{{font-size:28px;font-weight:600;margin-left:auto}}
.pie{{position:absolute;bottom:22px;left:70px;right:70px;display:flex;justify-content:space-between;
font-size:22px;color:#9aa6b4}}.raya{{position:absolute;left:0;right:0;bottom:70px;height:6px;background:#FFB400}}
</style></head><body>{logo}<h1>Dólar hoy</h1><div class="d">{fecha} · valores de venta al cierre</div>
{filas}<div class="raya"></div><div class="pie"><span>paralelo34.com.ar</span><span>Las noticias que cruzan el país</span></div>
</body></html>"""
    pg = nav.new_page(viewport={"width": 1200, "height": 675})
    pg.set_content(html, wait_until="networkidle")
    time.sleep(1)
    ruta = os.path.join(tempfile.gettempdir(), f"placa-dolar-{DIA}.png")
    pg.screenshot(path=ruta)
    pg.close()
    return ruta


# ---------------------------------------------------------------- herramientas
def link_vivo(url):
    import requests
    try:
        return requests.get(url, timeout=30).status_code == 200
    except Exception:
        return False


def bajar_foto(url):
    import requests
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200 or "image" not in r.headers.get("content-type", "") or len(r.content) < 5000:
            return None
        ext = ".png" if "png" in r.headers.get("content-type", "") else ".jpg"
        t = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
        t.write(r.content)
        t.close()
        return t.name
    except Exception:
        return None


def es_urgente(n):
    """Tema grande y fresco: 3 o más medios lo publicaron y la nota tiene menos de 2 horas."""
    return n.get("cobertura", 1) >= COBERTURA_PRIMICIA and AHORA - datetime.fromisoformat(n["fecha"]) < timedelta(hours=2)


def componer(n):
    """Título + dato clave. Los temas grandes salen en formato de último momento. X cuenta hasta 280."""
    titulo, bajada = n["titulo"].strip(), n["bajada"].strip()
    if es_urgente(n):
        for texto in (f"🔴 URGENTE | {titulo}\n\n{bajada}\n\nNoticia en desarrollo.",
                      f"🔴 URGENTE | {titulo}\n\n{bajada}", f"🔴 URGENTE | {titulo}"):
            if len(texto) <= 270:
                return texto
    texto = f"{titulo}\n\n{bajada}"
    return texto if len(texto) <= 270 else titulo


def escribir(page, texto):
    lineas = texto.split("\n")
    for i, linea in enumerate(lineas):
        if linea:
            page.keyboard.type(linea, delay=8)
        if i < len(lineas) - 1:
            page.keyboard.press("Shift+Enter")


def cerrar_carteles(page):
    """Cierra avisos que X muestra a cuentas nuevas (cookies, bienvenida, notificaciones)."""
    for sel in ('button:has-text("Rechazar cookies no esenciales")', 'button:has-text("Refuse non-essential cookies")',
                'button:has-text("Ahora no")', 'button:has-text("Not now")', '[data-testid="xMigrationBottomBar"] button'):
        try:
            for el in page.query_selector_all(sel)[:2]:
                if el.is_visible():
                    el.click(timeout=3000)
                    time.sleep(0.8)
        except Exception:
            pass
    try:
        hoja = page.query_selector('[data-testid="sheetDialog"]')
        if hoja and hoja.is_visible():
            for txt in ("Entendido", "Got it", "Ahora no", "Not now", "Omitir", "Skip", "Cerrar", "Close", "Listo", "Done", "OK"):
                b = hoja.query_selector(f'button:has-text("{txt}"), [role="button"]:has-text("{txt}")')
                if b and b.is_visible():
                    b.click(timeout=3000)
                    time.sleep(1)
                    break
            else:
                cerrar = hoja.query_selector('[aria-label="Cerrar"], [aria-label="Close"]')
                if cerrar:
                    cerrar.click(timeout=3000)
                else:
                    page.keyboard.press("Escape")
                time.sleep(1)
    except Exception:
        pass


def ventana_abierta(page):
    return "compose" in page.url and page.query_selector('[data-testid="tweetTextarea_0"]') is not None


def publicar(page):
    """Aprieta Publicar. Si algo lo tapa, prueba otras formas, sin repetir si ya salió."""
    for modo in ("normal", "forzado", "teclado"):
        try:
            if modo == "teclado":
                page.click('[data-testid="tweetTextarea_0"]', force=True, timeout=5000)
                page.keyboard.press("Control+Enter")
            else:
                page.wait_for_selector('[data-testid="tweetButton"]', timeout=10000).click(force=(modo == "forzado"), timeout=10000)
        except Exception as e:
            print(f"  publicar ({modo}): {str(e)[:80]}")
        for _ in range(8):
            time.sleep(1.5)
            if not ventana_abierta(page):
                return True
    return False


def que_tapa(page):
    """Para el aviso de error: qué carteles de X había en pantalla."""
    try:
        ids = page.eval_on_selector_all('#layers [data-testid], [role="dialog"] [data-testid]',
                                        "els => [...new Set(els.map(e => e.dataset.testid))].slice(0, 25)")
        txt = ""
        hoja = page.query_selector('[data-testid="sheetDialog"]')
        if hoja:
            txt = re.sub(r"\S+@\S+|\d{3,}", "…", re.sub(r"\s+", " ", hoja.inner_text()))[:160]
        return " | carteles en pantalla: " + ", ".join(ids) + (f" | texto del cartel: {txt}" if txt else "")
    except Exception:
        return ""


SEGUIDORES = {"n": None}


def leer_seguidores(page):
    """Número de seguidores de la cuenta, para el informe semanal. Si no se puede leer, None."""
    try:
        page.goto(f"https://x.com/{USUARIO}", wait_until="domcontentloaded", timeout=45000)
        el = page.wait_for_selector('a[href$="/verified_followers"], a[href$="/followers"]', timeout=20000)
        txt = (el.inner_text() or "").lower().replace("\xa0", " ")
        m = re.search(r"([\d.,]+)\s*(mil|k|m)?", txt)
        if m and not m.group(2):
            n = int(re.sub(r"[.,]", "", m.group(1)))
            print(f"Seguidores: {n}")
            return n
    except Exception as e:
        print(f"(no se pudieron leer los seguidores: {str(e)[:80]})")
    return None


def postear(textos, foto=None, placa=None):
    """Publica un hilo: textos[0] con la foto (o la placa) y el resto como respuestas encadenadas."""
    from playwright.sync_api import sync_playwright
    token, ct0 = os.environ.get("PARALELO_X_AUTH_TOKEN", ""), os.environ.get("PARALELO_X_CT0", "")
    if not (token and ct0):
        error("Faltan las claves de sesión de X en GitHub (PARALELO_X_AUTH_TOKEN y PARALELO_X_CT0).")
        return False
    with sync_playwright() as p:
        nav = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        if placa:
            try:
                foto = crear_placa(placa, nav)
            except Exception as e:
                error(f"No se pudo armar la placa: {str(e)[:150]}")
                nav.close()
                return False
        ctx = nav.new_context(viewport={"width": 1280, "height": 800}, locale="es-AR",
                              user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                          "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"))
        ctx.add_cookies([
            {"name": "auth_token", "value": token, "domain": ".x.com", "path": "/", "secure": True, "httpOnly": True, "sameSite": "None"},
            {"name": "ct0", "value": ct0, "domain": ".x.com", "path": "/", "secure": True, "httpOnly": False, "sameSite": "Lax"},
        ])
        page = ctx.new_page()
        try:
            page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            cerrar_carteles(page)
            if "login" in page.url.lower() or "/flow" in page.url.lower():
                error("La sesión de X venció: hay que renovar PARALELO_X_AUTH_TOKEN y PARALELO_X_CT0 en GitHub.")
                return False
            for intento in range(3):
                try:
                    page.goto("https://x.com/compose/tweet", wait_until="domcontentloaded", timeout=45000)
                    time.sleep(3)
                    cerrar_carteles(page)
                    caja = page.wait_for_selector('[data-testid="tweetTextarea_0"]', timeout=30000)
                    try:
                        caja.click(timeout=10000)
                    except Exception:
                        page.keyboard.press("Escape")
                        time.sleep(1)
                        caja = page.wait_for_selector('[data-testid="tweetTextarea_0"]', timeout=15000)
                        caja.click(force=True, timeout=10000)
                    break
                except Exception as e:
                    print(f"  intento {intento + 1}/3: no se pudo abrir la ventana del tuit ({str(e)[:80]})")
                    if intento == 2:
                        raise
                    time.sleep(10)
            escribir(page, textos[0])
            time.sleep(1)
            if foto:
                entrada = page.query_selector('input[data-testid="fileInput"]')
                if not entrada:
                    error("No se encontró el botón para adjuntar la foto en X.")
                    return False
                entrada.set_input_files(foto)
                page.wait_for_selector('[data-testid="attachments"]', timeout=25000)
                time.sleep(2)
            for i, t in enumerate(textos[1:], 1):
                page.wait_for_selector('[data-testid="addButton"]', timeout=10000).click()
                time.sleep(1.5)
                page.wait_for_selector(f'[data-testid="tweetTextarea_{i}"]', timeout=10000).click()
                escribir(page, t)
                time.sleep(2)
            time.sleep(3)
            cerrar_carteles(page)
            if not publicar(page):
                error("X no confirmó la publicación (la ventana quedó abierta)." + que_tapa(page))
                return False
            print("✓ Publicado en X")
            SEGUIDORES["n"] = leer_seguidores(page)
            return True
        except Exception as e:
            error(f"Error al publicar en X: {str(e)[:200]}" + que_tapa(page))
            return False
        finally:
            nav.close()


# ---------------------------------------------------------------- principal
def guardar(res):
    res.update({"dia": DIA, "ts": AHORA.isoformat(timespec="seconds"), "seguidores": SEGUIDORES["n"]})
    json.dump(res, open(RESULTADO, "w", encoding="utf-8"), ensure_ascii=False)


def main():
    for f in (RESULTADO, ERROR):
        if os.path.exists(f):
            os.remove(f)
    t = tarea()
    if not t:
        return
    tipo, d = t
    if tipo == "hilo":
        print("Hilo:\n" + "\n---\n".join(d["textos"]))
        if not postear(d["textos"], foto=bajar_foto(d["foto_url"])):
            sys.exit(1)
        guardar({"tipo": "hilo", "ids": d["ids"]})
    elif tipo == "dato":
        texto = texto_dato(d)
        resp = "Todas las noticias del día en Paralelo 34:\n" + utm(DOMINIO + "/", "dolar-" + DIA)
        print(f"Dato:\n{texto}\n---\n{resp}")
        if not postear([texto, resp], placa=d):
            sys.exit(1)
        guardar({"tipo": "dato", "dolar": d["hoy"]})
    else:
        n = d
        url = f"{DOMINIO}/nota/{n['slug']}/"
        if not link_vivo(url):
            print(f"La nota todavía no está en la web ({url}); se tuitea en la próxima corrida.")
            return
        foto = bajar_foto(n["img"])
        if not foto:
            print(f"Sin foto que sirva para «{n['titulo']}»: no se tuitea.")
            json.dump({"tipo": "nota", "id": n["id"], "dia": DIA, "saltada": "sin foto"},
                      open(RESULTADO, "w", encoding="utf-8"), ensure_ascii=False)
            return
        texto = componer(n)
        resp = "Nota completa en Paralelo 34:\n" + utm(url, n["id"])
        print(f"Tuit:\n{texto}\n---\n{resp}")
        if not postear([texto, resp], foto=foto):
            sys.exit(1)
        guardar({"tipo": "nota", "id": n["id"], "url": url})


if __name__ == "__main__":
    main()
