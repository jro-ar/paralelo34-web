#!/usr/bin/env python3
"""Paralelo 34 - publica en X (@Paralelo34AR) las notas propias del sitio.

Mismo método que Actualidad Nacional y Datapolítica: navegador automático con la sesión de la
cuenta (claves PARALELO_X_AUTH_TOKEN y PARALELO_X_CT0 guardadas en GitHub), sin pagar la API de X.

Reglas:
  - Solo notas propias ya publicadas en la web, de las últimas 12 horas, que no se hayan tuiteado.
  - Una nota por corrida (cada 30 min), máximo 8 por día, entre las 8 y las 23 hs de Argentina.
  - Primero las más fuertes (las que más medios publicaron).
  - El tuit lleva título + dato clave (bajada) + foto. El link va como segundo post del hilo.
  - Sin foto no se tuitea. Sin arrobas ni hashtags.
  - Este script no guarda el estado: deja el resultado en x_result.json y el proceso lo guarda.
"""
import glob, json, os, re, sys, tempfile, time
from datetime import datetime, timedelta, timezone

AR = timezone(timedelta(hours=-3))
AHORA = datetime.now(timezone.utc)
BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(BASE, "notas")
ESTADO = os.path.join(CARPETA, "_x.json")
RESULTADO = os.path.join(BASE, "x_result.json")
ERROR = os.path.join(BASE, "x_error.txt")
DOMINIO = "https://paralelo34.com.ar"
USUARIO = "Paralelo34AR"
MAX_DIA = 8
MINUTOS_ENTRE_TUITS = 75   # repartidos en el día, no todos juntos
HORAS = (8, 23)
VENTANA_H = 12


def leer(ruta, defecto):
    try:
        return json.load(open(ruta, encoding="utf-8"))
    except Exception:
        return defecto


def error(motivo):
    print("✗", motivo)
    open(ERROR, "w", encoding="utf-8").write(motivo)


def elegir():
    """Devuelve la nota a tuitear ahora, o None."""
    est = leer(ESTADO, {})
    if est.get("pausado"):
        print("Publicación en X en pausa:", est.get("motivo", ""))
        return None
    hoy = AHORA.astimezone(AR)
    if not (HORAS[0] <= hoy.hour < HORAS[1]):
        print(f"Fuera de horario ({hoy:%H:%M}).")
        return None
    dia = hoy.strftime("%Y-%m-%d")
    hechos_hoy = sum(1 for x in est.get("tuits", []) if x.get("dia") == dia and not x.get("saltada"))
    if hechos_hoy >= MAX_DIA:
        print(f"Ya se tuitearon {hechos_hoy} notas hoy (máximo {MAX_DIA}).")
        return None
    hechos = [x for x in est.get("tuits", []) if x.get("ts")]
    if hechos:
        ultimo = max(datetime.fromisoformat(x["ts"]) for x in hechos)
        if AHORA - ultimo < timedelta(minutes=MINUTOS_ENTRE_TUITS):
            print(f"El último tuit fue hace menos de {MINUTOS_ENTRE_TUITS} minutos.")
            return None
    ya = {x["id"] for x in est.get("tuits", [])}
    cands = []
    for r in glob.glob(os.path.join(CARPETA, "2*.json")):
        n = leer(r, None)
        if not n or n["id"] in ya or not n.get("img"):
            continue
        f = datetime.fromisoformat(n["fecha"])
        if AHORA - f > timedelta(hours=VENTANA_H) or AHORA - f < timedelta(minutes=8):
            continue  # muy vieja, o recién hecha (todavía se está publicando en la web)
        cands.append((n.get("cobertura", 1), f, n))
    if not cands:
        print("No hay notas nuevas para tuitear.")
        return None
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return cands[0][2]


def link_vivo(url):
    import requests
    try:
        return requests.get(url, timeout=30).status_code == 200
    except Exception:
        return False


def bajar_foto(url):
    import requests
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


def componer(n):
    """Título + dato clave. X cuenta hasta 280; se deja margen."""
    t = n["titulo"].strip()
    b = n["bajada"].strip()
    texto = f"{t}\n\n{b}"
    if len(texto) > 270:
        texto = t
    return texto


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
    # Cartel de pantalla completa que X muestra a cuentas nuevas (sheetDialog): se cierra sin aceptar nada pago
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
    """Para el aviso de error: qué carteles de X había en pantalla (solo sus nombres técnicos)."""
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


def postear(texto, foto, respuesta):
    from playwright.sync_api import sync_playwright
    token, ct0 = os.environ.get("PARALELO_X_AUTH_TOKEN", ""), os.environ.get("PARALELO_X_CT0", "")
    if not (token and ct0):
        error("Faltan las claves de sesión de X en GitHub (PARALELO_X_AUTH_TOKEN y PARALELO_X_CT0).")
        return False
    with sync_playwright() as p:
        nav = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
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
            caja = None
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
            escribir(page, texto)
            time.sleep(1)
            entrada = page.query_selector('input[data-testid="fileInput"]')
            if not entrada:
                error("No se encontró el botón para adjuntar la foto en X. No se tuitea sin foto.")
                return False
            entrada.set_input_files(foto)
            page.wait_for_selector('[data-testid="attachments"]', timeout=25000)
            time.sleep(2)
            if respuesta:
                try:
                    page.wait_for_selector('[data-testid="addButton"]', timeout=10000).click()
                    time.sleep(1.5)
                    page.wait_for_selector('[data-testid="tweetTextarea_1"]', timeout=10000).click()
                    escribir(page, respuesta)
                    time.sleep(4)
                except Exception as e:
                    print(f"  (no se pudo sumar el link en el hilo: {str(e)[:100]})")
            cerrar_carteles(page)
            if not publicar(page):
                error("X no confirmó la publicación del tuit (la ventana quedó abierta)." + que_tapa(page))
                return False
            print("✓ Tuit publicado")
            SEGUIDORES["n"] = leer_seguidores(page)
            return True
        except Exception as e:
            error(f"Error al publicar en X: {str(e)[:200]}" + que_tapa(page))
            return False
        finally:
            nav.close()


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


def main():
    for f in (RESULTADO, ERROR):
        if os.path.exists(f):
            os.remove(f)
    n = elegir()
    if not n:
        return
    url = f"{DOMINIO}/nota/{n['slug']}/"
    if not link_vivo(url):
        print(f"La nota todavía no está en la web ({url}); se tuitea en la próxima corrida.")
        return
    foto = bajar_foto(n["img"])
    if not foto:
        print(f"Sin foto que sirva para «{n['titulo']}»: no se tuitea.")
        est_res = {"id": n["id"], "dia": AHORA.astimezone(AR).strftime("%Y-%m-%d"), "saltada": "sin foto"}
        json.dump(est_res, open(RESULTADO, "w", encoding="utf-8"), ensure_ascii=False)
        return
    texto = componer(n)
    # Link con marca para medir en Analytics cuántas visitas trae cada tuit
    respuesta = "Nota completa en Paralelo 34:\n" + url + f"?utm_source=x&utm_medium=social&utm_campaign={n['id']}"
    print(f"Tuit:\n{texto}\n---\n{respuesta}")
    if not postear(texto, foto, respuesta):
        sys.exit(1)
    json.dump({"id": n["id"], "dia": AHORA.astimezone(AR).strftime("%Y-%m-%d"), "url": url,
               "ts": AHORA.isoformat(timespec="seconds"), "seguidores": SEGUIDORES["n"]}, open(RESULTADO, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
