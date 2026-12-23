#!/usr/bin/env python3
"""Suma el resultado de postear_x.py (x_result.json) al registro notas/_x.json. Lo usa el proceso de X."""
import json, sys

r = json.load(open(sys.argv[1], encoding="utf-8"))
try:
    est = json.load(open("notas/_x.json", encoding="utf-8"))
except Exception:
    est = {}
seg = r.pop("seguidores", None)
if seg is not None:
    est.setdefault("seguidores", {})[r["dia"]] = seg
tipo = r.get("tipo", "nota")
if tipo == "hilo":
    est["hilo"] = r["dia"]
elif tipo == "dato":
    est["dato"] = r["dia"]
    est["dolar_previo"] = r.get("dolar", {})
else:
    t = est.setdefault("tuits", [])
    if r["id"] not in {x["id"] for x in t}:
        t.append(r)
    est["tuits"] = t[-300:]
json.dump(est, open("notas/_x.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("Registro de X actualizado:", tipo)
