"""Inventario de OIC por consola: lista todos los proyectos y sus integraciones y genera un CSV,
un JSON con el detalle y una vista HTML interactiva (filtros, busqueda, orden).

Uso:  py -m oic_monitor            (opciones: py -m oic_monitor -h)
"""
import argparse
import csv
import json
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .client import OicClient
from .config import FROZEN, load_config
from .errors import OicError
from .inventory import SIN_PROYECTO, compact, first, key_of, to_row
from .payloads import extract_payloads
from .report import write_html


def main():
    ap = argparse.ArgumentParser(description="Lista proyectos e integraciones de OIC")
    ap.add_argument("--config", help="archivo JSON con credenciales OAuth (por defecto oic_config.json junto al programa)")
    ap.add_argument("--base-url", help="sobrescribe base_url del config")
    ap.add_argument("--instancia", help="sobrescribe instance del config")
    ap.add_argument("--salida", default=f"oic_integraciones_{datetime.now():%Y%m%d_%H%M}",
                    help="nombre base de los archivos de salida (.csv y .html)")
    ap.add_argument("--page-size", type=int, default=16,
                    help="tamano de pagina (la UI de OIC usa 16)")
    ap.add_argument("--sin-proyecto", action="store_true",
                    help="incluir tambien integraciones que no estan en ningun proyecto")
    ap.add_argument("--sin-detalle", action="store_true",
                    help="no consultar el detalle de cada integracion (mas rapido, sin descripcion/conexiones/endpoints)")
    ap.add_argument("--hilos", type=int, default=4, help="consultas de detalle en paralelo")
    ap.add_argument("--payloads", action="store_true",
                    help="exportar cada proyecto y guardar los request/response de ejemplo en <salida>_payloads.json")
    ap.add_argument("--debug", action="store_true",
                    help="guardar las respuestas JSON crudas en la carpeta oic_debug/")
    ap.add_argument("--no-abrir", action="store_true", help="no abrir la vista en el navegador")
    args = ap.parse_args()

    debug_dir = None
    if args.debug:
        debug_dir = Path("oic_debug")
        debug_dir.mkdir(exist_ok=True)
    cfg = load_config(args.config)
    cfg["base_url"] = args.base_url or cfg["base_url"]
    cfg["instance"] = args.instancia or cfg["instance"]
    args.instancia = cfg["instance"]
    try:
        client = OicClient.from_config(cfg, page_size=args.page_size, debug_dir=debug_dir)
        print("Obteniendo token OAuth ...")
        client.token.get()
        print(f"Obteniendo proyectos de {args.instancia} ...")
        projects = client.projects()
    except OicError as e:
        sys.exit(f"ERROR: {e}")
    print(f"  {len(projects)} proyectos")

    # (proyecto_id, integracion cruda) para poder completar con el detalle despues
    found, project_meta = [], []
    for p in projects:
        pid = first(p, "id", "code", "name")
        project_meta.append({"id": pid, "name": first(p, "name", "displayName", "id"),
                             "description": first(p, "description", "desc")})
        try:
            ints = client.project_integrations(pid)
            print(f"  [{pid}] {len(ints)} integraciones")
            found.extend((pid, i) for i in ints)
        except Exception as e:  # un proyecto con error no detiene el resto
            print(f"  [{pid}] ERROR: {e}")

    if args.sin_proyecto:
        print("Obteniendo integraciones fuera de proyectos ...")
        try:
            glob = client.global_integrations()
        except OicError as e:
            print(f"  ERROR: {e}")
            glob = []
        print(f"  {len(glob)} integraciones")
        found.extend((SIN_PROYECTO, i) for i in glob)

    # Detalle completo de cada integracion: trigger/invokes, conexiones, lookups, tracking, etc.
    pending = [k for k, (_, i) in enumerate(found) if i.get("id")]
    if pending and not args.sin_detalle:
        print(f"Consultando detalle de {len(pending)} integraciones ...")

        def fetch(k):
            pid, i = found[k]
            try:
                d = client.integration_detail(None if pid == SIN_PROYECTO else pid, i["id"])
                return k, {**i, **compact(d)}
            except Exception as e:
                print(f"  [{pid}] {i.get('id')}: {e}")
                return k, i

        with ThreadPoolExecutor(max_workers=args.hilos) as ex:
            for n, (k, merged) in enumerate(ex.map(fetch, pending), 1):
                found[k] = (found[k][0], merged)
                if n % 50 == 0:
                    print(f"  {n}/{len(pending)}")

    names = {m["id"]: m["name"] for m in project_meta}
    rows = [to_row(pid, i, names.get(pid, pid)) for pid, i in found]
    sin_desc = sum(1 for r in rows if not r["descripcion"])

    if args.payloads:
        print(f"Exportando {len(project_meta)} proyectos para obtener payloads de ejemplo ...")
        payloads = {}
        for n, m in enumerate(project_meta, 1):
            try:
                for iid, acts in extract_payloads(client.export_project(m["id"])).items():
                    payloads[key_of(m["id"], iid)] = acts
            except Exception as e:
                print(f"  [{m['id']}] ERROR: {e}")
            if n % 10 == 0:
                print(f"  {n}/{len(project_meta)}")
        pay_path = Path(args.salida + "_payloads.json")
        pay_path.write_text(json.dumps(payloads, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  {sum(len(v) for v in payloads.values())} acciones -> {pay_path.resolve()}")

    json_path = Path(args.salida + "_detalle.json")  # respuesta completa de OIC por integracion
    json_path.write_text(json.dumps([{"proyecto": pid, **i} for pid, i in found], ensure_ascii=False, indent=1),
                         encoding="utf-8")
    csv_path, html_path = Path(args.salida + ".csv"), Path(args.salida + ".html")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel lee bien los acentos
        w = csv.DictWriter(f, fieldnames=list(to_row("", {}).keys()), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    write_html(html_path, args.instancia, project_meta, rows)

    print(f"\nTotal: {len(rows)} integraciones en {len(projects)} proyectos"
          f" ({sin_desc} sin descripcion en OIC)")
    print(f"  CSV:   {csv_path.resolve()}")
    print(f"  JSON:  {json_path.resolve()}")
    print(f"  Vista: {html_path.resolve()}")
    if not args.no_abrir:
        webbrowser.open(html_path.resolve().as_uri())


def run():
    """Punto de entrada: ejecuta main() y, en el .exe abierto con doble clic, espera antes de cerrar la ventana."""
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code
        if isinstance(code, str):  # mensaje de error de sys.exit("...")
            print(code)
            code = 1
    finally:
        # con doble clic en el .exe la ventana se cerraria sin dejar leer el resultado
        if FROZEN and len(sys.argv) == 1 and sys.stdin and sys.stdin.isatty():
            input("\nPresiona Enter para cerrar...")
    sys.exit(code)
