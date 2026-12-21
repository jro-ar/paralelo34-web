# Paralelo 34 — paralelo34.com.ar

Sitio de noticias que se arma solo cada 30 minutos con GitHub Actions y se publica en GitHub Pages.

- `generar.py`: lee los canales RSS oficiales de los medios, arma portada y secciones en `_site`.
- `estilo.css`: diseño del sitio.
- `assets/`: logo, íconos e imagen para compartir.
- Si hay menos de 25 temas, el proceso falla a propósito y queda en línea la versión anterior.
