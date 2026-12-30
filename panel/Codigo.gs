// Panel de carga de notas de Paralelo 34 (Google Apps Script en la cuenta paralelo34ar).
// Se abre desde https://paralelo34.com.ar/panel/ con usuario y clave.
// Cada nota se guarda como documento de Google en la subcarpeta de su sección dentro de
// "Cargar notas Paralelo 34"; el sitio la lee y la publica arriba de todo (generar.py + manuales.py).
var CARPETA = '1SZ7xTKPUo6m6hSDUMJveCj_JGDRnXzmO';
var SECCIONES = ['Política', 'Economía', 'Sociedad', 'Policiales', 'Deportes', 'Mundo', 'Espectáculos', 'Tecnología'];
var PROP = PropertiesService.getScriptProperties();

function doGet() {
  return HtmlService.createHtmlOutputFromFile('Panel')
      .setTitle('Panel – Paralelo 34')
      .addMetaTag('viewport', 'width=device-width, initial-scale=1')
      .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL);
}

// ---------- usuario y clave (la clave se guarda cifrada, nunca en texto) ----------
function huella_(clave, sal) {
  var b = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, sal + '|' + clave, Utilities.Charset.UTF_8);
  return Utilities.base64Encode(b);
}
function configurado() { return !!PROP.getProperty('usuario'); }

function crearUsuario(usuario, clave) {
  var lock = LockService.getScriptLock(); lock.waitLock(10000);
  try {
    if (configurado()) throw new Error('El usuario ya fue creado.');
    usuario = (usuario || '').trim().toLowerCase();
    if (usuario.length < 3) throw new Error('El usuario tiene que tener al menos 3 letras.');
    if ((clave || '').length < 8) throw new Error('La clave tiene que tener al menos 8 caracteres.');
    var sal = Utilities.getUuid();
    PROP.setProperties({ usuario: usuario, sal: sal, clave: huella_(clave, sal) });
  } finally { lock.releaseLock(); }
  return entrar(usuario, clave);
}

function entrar(usuario, clave) {
  var cache = CacheService.getScriptCache();
  var fallas = Number(cache.get('fallas') || 0);
  if (fallas >= 5) throw new Error('Demasiados intentos. Probá de nuevo en 15 minutos.');
  var ok = (usuario || '').trim().toLowerCase() === PROP.getProperty('usuario') &&
           huella_(clave || '', PROP.getProperty('sal')) === PROP.getProperty('clave');
  if (!ok) {
    cache.put('fallas', String(fallas + 1), 900);
    throw new Error('Usuario o clave incorrectos.');
  }
  cache.remove('fallas');
  var ficha = Utilities.getUuid() + Utilities.getUuid();
  cache.put('s_' + ficha, '1', 21600); // la sesión dura 6 horas
  return ficha;
}

function control_(ficha) {
  if (!ficha || !CacheService.getScriptCache().get('s_' + ficha)) throw new Error('SESION');
}

// ---------- notas ----------
function carpetaSeccion_(nombre) {
  var raiz = DriveApp.getFolderById(CARPETA);
  var it = raiz.getFoldersByName(nombre);
  return it.hasNext() ? it.next() : raiz.createFolder(nombre);
}

function publicar(ficha, n) {
  control_(ficha);
  if (SECCIONES.indexOf(n.seccion) < 0) throw new Error('Elegí una sección.');
  var titulo = (n.titulo || '').trim(), bajada = (n.bajada || '').trim();
  var parrafos = (n.texto || '').split(/\n+/).map(function (p) { return p.trim(); }).filter(String);
  if (!titulo || !bajada || !parrafos.length) throw new Error('Faltan el título, la bajada o el texto.');
  if (!n.foto) throw new Error('Falta la foto.');
  var blob = Utilities.newBlob(Utilities.base64Decode(n.foto), n.tipo || 'image/jpeg', 'foto');
  var doc = DocumentApp.create(titulo);
  var cuerpo = doc.getBody();
  cuerpo.appendParagraph(titulo);
  cuerpo.appendParagraph(bajada);
  var img = cuerpo.appendParagraph('').appendInlineImage(blob);
  var ancho = img.getWidth(), alto = img.getHeight();
  if (ancho > 600) { img.setWidth(600).setHeight(Math.round(alto * 600 / ancho)); }
  parrafos.forEach(function (p) { cuerpo.appendParagraph(p); });
  var primero = cuerpo.getParagraphs()[0];
  if (primero.getText() === '') primero.removeFromParent();
  doc.saveAndClose();
  DriveApp.getFileById(doc.getId()).moveTo(carpetaSeccion_(n.seccion));
  return 'ok';
}

function listar(ficha) {
  control_(ficha);
  var out = [];
  SECCIONES.forEach(function (s) {
    var it = carpetaSeccion_(s).getFilesByType(MimeType.GOOGLE_DOCS);
    while (it.hasNext()) {
      var f = it.next();
      out.push({ id: f.getId(), titulo: f.getName(), seccion: s, fecha: f.getLastUpdated().getTime() });
    }
  });
  out.sort(function (a, b) { return b.fecha - a.fecha; });
  return out.slice(0, 30).map(function (x) {
    x.fecha = Utilities.formatDate(new Date(x.fecha), 'America/Argentina/Buenos_Aires', 'dd/MM HH:mm');
    return x;
  });
}

function borrar(ficha, id) {
  control_(ficha);
  var f = DriveApp.getFileById(id);
  var p = f.getParents();
  if (!p.hasNext() || SECCIONES.indexOf(p.next().getName()) < 0) throw new Error('Esa nota no es del panel.');
  f.setTrashed(true);
  return 'ok';
}
