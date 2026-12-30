// Panel de carga de notas de Paralelo 34 (Google Apps Script, cuenta paralelo34ar).
// Cada nota se guarda como un documento de Google en la subcarpeta de su sección dentro de
// "Cargar notas Paralelo 34". El sitio la lee y la publica arriba de todo (generar.py + manuales.py).
var CARPETA = '1SZ7xTKPUo6m6hSDUMJveCj_JGDRnXzmO';
var SECCIONES = ['Política', 'Economía', 'Sociedad', 'Policiales', 'Deportes', 'Mundo', 'Espectáculos', 'Tecnología'];

function doGet() {
  return HtmlService.createHtmlOutputFromFile('Panel')
      .setTitle('Cargar nota – Paralelo 34')
      .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function carpetaSeccion_(nombre) {
  var raiz = DriveApp.getFolderById(CARPETA);
  var it = raiz.getFoldersByName(nombre);
  return it.hasNext() ? it.next() : raiz.createFolder(nombre);
}

function publicar(n) {
  if (SECCIONES.indexOf(n.seccion) < 0) throw new Error('Elegí una sección.');
  var titulo = (n.titulo || '').trim(), bajada = (n.bajada || '').trim();
  var parrafos = (n.texto || '').split(/\n+/).map(function (p) { return p.trim(); }).filter(String);
  if (!titulo || !bajada || !parrafos.length) throw new Error('Faltan el título, la bajada o el texto.');
  if (!n.foto) throw new Error('Falta la foto.');
  var blob = Utilities.newBlob(Utilities.base64Decode(n.foto), n.tipo || 'image/jpeg', 'foto');
  var doc = DocumentApp.create(titulo);
  var cuerpo = doc.getBody();
  cuerpo.clear();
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

function listar() {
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

function borrar(id) {
  DriveApp.getFileById(id).setTrashed(true);
  return 'ok';
}
