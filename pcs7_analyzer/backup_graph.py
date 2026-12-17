"""`backup_map.json` genişletmesi (DAHİLİ, makine okunur; kullanıcı çıktısına / rapor.json'a girmez): 34 bölüm + sahiplik grafiği.

- Her bölüm: {"status": DETECTED | NOT DETECTED BY CURRENT PARSER | NOT PARSED, "count": n, "items": [{"rel", "id", ...}]}.
  Sıfır sonuç asla 'yok' demez: items boşsa 'NOT DETECTED BY CURRENT PARSER'; dosya bulundu ama çözülemediyse 'NOT PARSED'.
- `ownership`: multiproject > project > station > cpu > s7_program > {block_folder, source_folder, chart_folder};
  station > pc_station > wincc_project; multiproject > master_data_library / library; project > {networks, pdm_data,
  plant_hierarchy, os_assignments}. Sahibi bilinmeyen nesneler `unassigned` altında (global sayıma girmez).
- Yeni parser YOK: yalnız `Analysis` içinde hazır olan veriler bağlanır. Yollar `inventory.mask_path` ile maskeli (proje / müşteri
  adı yok); `id` = tam yolun / adın SHA-1 öneki (aynı nesne tüm bölümlerde aynı id; adı geri vermez). Çıktı deterministiktir.
"""
from __future__ import annotations

import hashlib

DETECTED = "DETECTED"
NOT_DETECTED = "NOT DETECTED BY CURRENT PARSER"
NOT_PARSED = "NOT PARSED"
STATUSES = (DETECTED, NOT_DETECTED, NOT_PARSED)

SECTION_KEYS = (
    "archive", "multiprojects", "projects", "libraries", "master_data_libraries", "stations", "automation_systems",
    "pc_stations", "s7_programs", "block_folders", "source_folders", "chart_folders", "hw_config_sources", "network_sources",
    "netpro_sources", "profibus_sources", "profinet_sources", "cfc_sources", "sfc_sources", "block_sources", "wincc_projects",
    "mcp_files", "graphics", "template_pictures", "scripts", "wincc_databases", "archive_configuration", "pdm_data",
    "batch_data", "route_control_data", "exported_artifacts", "unknown_files", "parser_failures")
ITEMS_MAX = 200


# ---------------------------------------------------------------------------
# yardımcılar
# ---------------------------------------------------------------------------
def _mask(rel) -> str:
    if not rel or rel == "-":
        return "-"
    try:
        from .inventory import mask_path
        return mask_path(str(rel))
    except Exception:  # noqa: BLE001 - maskeleme yoksa yol yazılmaz
        return "<yol>"


def hid(*parts) -> str:
    """Kararlı kısa id (adı / yolu geri vermez)."""
    return hashlib.sha1("|".join(str(p).casefold() for p in parts).encode("utf-8", "replace")).hexdigest()[:10]


def _pdir(rel) -> str:
    """.s7p / .s7l / .s7f yolu -> klasörü; klasör yolu aynen."""
    s = str(rel or "")
    if s.lower().endswith((".s7p", ".s7l", ".s7f")):
        return s.rsplit("/", 1)[0] if "/" in s else ""
    return s


def _item(rel, *idparts, **kw) -> dict:
    d = {"rel": _mask(rel), "id": hid(*(idparts or (rel,)))}
    d.update(kw)
    return d


def _section(items, not_parsed=None, count=None) -> dict:
    """items doluysa DETECTED; yoksa, bulunan ama çözülmeyen dosya varsa NOT PARSED; yoksa NOT DETECTED BY CURRENT PARSER."""
    items = list(items or [])
    if items:
        return {"status": DETECTED, "count": count if count is not None else len(items), "items": items[:ITEMS_MAX]}
    npi = list(not_parsed or [])
    if npi:
        return {"status": NOT_PARSED, "count": len(npi), "items": npi[:ITEMS_MAX]}
    return {"status": NOT_DETECTED, "count": 0, "items": []}


def _marker_items(d, key: str, **kw) -> list[dict]:
    """discovery işareti (yalnız sayı + en çok 3 maskeli örnek) -> öğeler."""
    n = int((d.markers or {}).get(key, 0) or 0)
    if n <= 0:
        return []
    ex = list((d.marker_examples or {}).get(key, []) or [])
    items = [{"rel": e if isinstance(e, str) else _mask(e), "id": hid(key, e), "marker": key, "marker_count": n, **kw}
             for e in ex]
    return items or [{"rel": "-", "id": hid(key, "n"), "marker": key, "marker_count": n, **kw}]


def _lst(o, name):
    v = getattr(o, name, None)
    return list(v) if v else []


def _unique_stations(o) -> list[dict]:
    """[{project, name, st (Station|None), source}] — Analysis.stations + blockmap (s7hstatx) station listesi; (proje, ad) tekil."""
    out: dict = {}
    for s in _lst(o, "stations"):
        key = (_pdir(getattr(s, "project", "-") or "-"), (s.name or "").casefold())
        out.setdefault(key, {"project": key[0], "name": s.name, "st": s, "source": getattr(s, "source", "")})
    bm = getattr(o, "blockmap", None)
    for (proj, _sid), val in sorted((getattr(bm, "stations", None) or {}).items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        nm = val[0] if isinstance(val, (tuple, list)) else str(val)
        key = (_pdir(proj), (nm or "").casefold())
        out.setdefault(key, {"project": key[0], "name": nm, "st": None, "source": "s7hstatx"})
    return [out[k] for k in sorted(out)]


def _mp_of(d, pdir: str):
    """pdir'i kapsayan en yakın .s7f (klasör içerme kuralı; .s7f kökteyse her şeyi kapsar) -> .s7f rel yolu / None."""
    best = None
    for m in sorted(d.multiprojects or []):
        md = m.rsplit("/", 1)[0] if "/" in m else ""
        if md == "" or pdir == md or pdir.startswith(md + "/"):
            if best is None or len(md) > len(best[0]):
                best = (md, m)
    return best[1] if best else None


def _is_master(o, lib_rel: str) -> bool:
    ld = _pdir(lib_rel)
    return any(b.info.is_library and b.counts and _pdir_info(b.info) == ld for b in _lst(o, "block_folders"))


def _pdir_info(info) -> str:
    try:
        from .analyze import _project_dir
        return _project_dir(info)
    except Exception:  # noqa: BLE001
        return _pdir(getattr(info, "project", ""))


# ---------------------------------------------------------------------------
# bölümler
# ---------------------------------------------------------------------------
def _sections(o) -> dict:
    d = o.discovery
    bm = getattr(o, "blockmap", None)
    mk = dict(d.markers or {})
    sec: dict = {}
    stations = _unique_stations(o)
    hw = _lst(o, "hw_tree")
    ph = dict(getattr(o, "plant_hierarchies", None) or {})
    real_os = [p for p in _lst(o, "os_projects") if not getattr(p.info, "is_library", False)]
    standalone = set(d.standalone_projects())

    sec["archive"] = _section([_item(a, "archive", a) for a in sorted(d.archives or [])],
                              _marker_items(d, "pck", kind="pck"))
    sec["multiprojects"] = _section([_item(m, m) for m in sorted(d.multiprojects or [])])
    sec["projects"] = _section([_item(p, _pdir(p), standalone=p in standalone) for p in sorted(d.projects or [])])
    sec["libraries"] = _section([_item(p, _pdir(p), master_data=_is_master(o, p)) for p in sorted(d.libraries or [])])
    sec["master_data_libraries"] = _section(
        [_item(p, _pdir(p)) for p in sorted(d.libraries or []) if _is_master(o, p)],
        [_item(p, _pdir(p), reason="library bulundu, block klasörü okunmadı") for p in sorted(d.libraries or [])])
    sec["stations"] = _section([_item(s["project"], "st", s["project"], s["name"], kind=getattr(s["st"], "kind", "") if s["st"] else "s7hstatx",
                                      source=_mask(s["source"])) for s in stations])
    sec["automation_systems"] = _section(
        [_item(s["project"], "st", s["project"], s["name"], cpu_count=len(s["st"].cpus), h_system=bool(s["st"].h_sync),
               as_kind=getattr(s["st"], "as_kind", ""))
         for s in stations if s["st"] is not None and s["st"].cpus])
    np_ = getattr(o, "netpro", None)
    pcs = _lst(np_, "pc_stations") if np_ is not None else []
    sec["pc_stations"] = _section([_item(p.project, "st", _pdir(p.project), p.name, type_code=p.type_code, apps=len(p.apps or []),
                                         os_obj=p.os_obj) for p in pcs])
    links = _lst(bm, "links") if bm is not None else []
    linked = {(l.block_folder or "").lower() for l in links if l.block_folder}
    progs = [_item(l.block_folder or l.project, "prog", l.project, l.program_id, program_id=l.program_id, linked=True,
                   has_station=bool(l.station_name), has_symbol_table=bool(l.symbol_table), confidence=l.confidence) for l in links]
    for b in _lst(o, "block_folders"):
        if not b.info.is_library and not b.info.is_empty and b.info.path.lower() not in linked:
            progs.append(_item(b.info.path, "prog-bf", b.info.path, linked=False))
    sec["s7_programs"] = _section(progs)
    sec["block_folders"] = _section([_item(b.path, "bf", b.path, library=b.is_library, empty=b.is_empty,
                                           n_records=b.n_records if b.n_records is not None else -1)
                                     for b in sorted(d.block_folders or [], key=lambda x: x.path)])
    src_items, src_np = [], _marker_items(d, "s7asrcom", kind="source_container")
    for r in _lst(o, "source_info"):
        inv = r["inv"]
        for c in inv.containers:
            src_items.append(_item(inv.path, "src", inv.path, c.container_id, container_id=c.container_id,
                                   program_id=c.program_id, sources=len(c.sources), by_kind=c.counts()))
    sec["source_folders"] = _section(src_items, src_np)
    ch_items, ch_np = [], _marker_items(d, "s7cfc", kind="chart_folder")
    for r in _lst(o, "chart_store_info"):
        ch_items.append(_item(r["env"], "chart", r["env"], cfc=r["cfc"], sfc=r["sfc"], system=r["system"], records=r["records"]))
    sec["chart_folders"] = _section(ch_items, ch_np)
    hw_items = []
    for s in sorted(d.s7h_files or []):
        low = s.lower()
        i = low.find("/homsave7/")
        proj = s[:i] if i >= 0 else _pdir(s.rsplit("/", 1)[0])
        orphan = bool(bm is not None and bm.is_orphan_s7h(proj, s)) if bm is not None else False
        hw_items.append(_item(s, s, type="s7h", orphan=orphan))
    hw_items += [_item(c, c, type="cfg") for c in sorted(d.cfg_exports or [])]
    sec["hw_config_sources"] = _section(hw_items)
    sec["network_sources"] = _section(_marker_items(d, "s7netze", kind="s7netze"))
    nps = []
    if np_ is not None:
        for pn in sorted(set(getattr(np_, "project_names", None) or [])):
            nps.append({"rel": "-", "id": hid("np", pn), "connections": sum(1 for c in _lst(np_, "connections")
                                                                           if (getattr(c, "project_name", "") or "") == pn),
                        "pc_stations": sum(1 for p in pcs if (getattr(p, "project", "") or "").rsplit("/", 1)[-1] == pn)})
    sec["netpro_sources"] = _section(nps)
    sec["profibus_sources"] = _section(_hw_groups(hw, lambda n: n.dp_baud or n.dp_subnet is not None or n.dp_system is not None, "dp"))
    sec["profinet_sources"] = _section(_hw_groups(hw, lambda n: n.pn_io_system is not None or n.pn_device_no is not None, "pn"),
                                       _marker_items(d, "gsd", kind="gsd_file"))
    sec["cfc_sources"] = _section([i for i in ch_items if i.get("cfc")], ch_np)
    sec["sfc_sources"] = _section([i for i in ch_items if i.get("sfc")], ch_np)
    bs: dict = {}
    for b in _lst(o, "block_sources"):
        g = bs.setdefault(getattr(b, "folder", "") or "-", [0, 0])
        g[0] += 1
        g[1] += 1 if getattr(b, "source", False) else 0
    sec["block_sources"] = _section([_item(f, "bsrc", f, blocks=v[0], with_source=v[1]) for f, v in sorted(bs.items())],
                                    src_np)
    sec["wincc_projects"] = _section([_item(p.info.path, "os", p.info.path, role=p.role, in_es=bool(p.in_es),
                                            wincc_build=p.info.wincc_build) for p in real_os])
    sec["mcp_files"] = _section([_item(p.info.path + "/" + p.info.mcp, "mcp", p.info.path) for p in real_os if p.info.mcp])
    gr = _marker_items(d, "pdl", kind="pdl") + _marker_items(d, "gracs", kind="gracs")
    for p in real_os:
        if p.info.custom_pictures:
            gr.append(_item(p.info.path, "gr", p.info.path, kind="custom_pictures", n=p.info.custom_pictures))
    sec["graphics"] = _section(gr)
    sec["template_pictures"] = _section([_item(p.info.path, "tpl", p.info.path, n=p.info.faceplates_and_templates)
                                         for p in real_os if p.info.faceplates_and_templates])
    sec["scripts"] = _section([_item(p.info.path, "scr", p.info.path, vbs_modules=p.info.vbs_modules, vbs_actions=p.info.vbs_actions,
                                     c_actions=p.info.c_actions)
                               for p in real_os if p.info.vbs_modules or p.info.vbs_actions or p.info.c_actions])
    mdf = _lst(o, "wincc_mdf")
    sec["wincc_databases"] = _section(
        [_item(m.source, "mdf", m.source, validated=bool(m.validated), tables=m.n_tables) for m in mdf],
        _marker_items(d, "mdf", kind="mdf"))
    arch = []
    for p in real_os:
        a = getattr(p, "archives", None) or {}
        if any(a.values()):
            arch.append(_item(p.info.path, "arch", p.info.path, segments=len(a.get("segments", [])), alg_tlg=len(a.get("alg_tlg", [])),
                              archive_manager=len(a.get("archive_manager", [])), main_mdf=bool(a.get("main_mdf")),
                              main_ldf=bool(a.get("main_ldf"))))
    sec["archive_configuration"] = _section(arch, _marker_items(d, "ldf", kind="ldf") + _marker_items(d, "pck", kind="pck"))
    sec["pdm_data"] = _section([_item(s["project"], "st", s["project"], s["name"]) for s in stations
                                if s["st"] is not None and s["st"].pdm_used])
    sec["batch_data"] = _section([], _marker_items(d, "batch", kind="batch"))
    sec["route_control_data"] = _section([], _marker_items(d, "routecontrol", kind="routecontrol"))
    ex = []
    for kind, lst in (("cfg", d.cfg_exports), ("symbol_export", d.symbol_exports), ("wincc_export", d.wincc_exports),
                      ("installed_software", d.installed_sw_files), ("alm_keys", d.alm_key_files)):
        ex += [_item(x, kind, x, type=kind) for x in sorted(lst or [])]
    sec["exported_artifacts"] = _section(ex)
    unk = getattr(o, "unknown", None)
    ents = list(getattr(unk, "entries", None) or [])
    sec["unknown_files"] = _section([_item(e.path, "unk", e.path, e.module, module=e.module, reason_class=e.cls())
                                     for e in ents if e.path and e.path != "-"], count=sum(1 for e in ents if e.path and e.path != "-"))
    pf = [_item(e.path, "pf", e.path, e.module, e.reason, module=e.module, reason_class=e.cls())
          for e in ents if e.cls() in ("B", "C")]
    pf += [_item(b.info.path, "pf-bf", b.info.path, module="blocks", reason_class="B")
           for b in _lst(o, "block_folders") if getattr(b, "error", "")]
    pf += [_item("-", "pf-bm", u, module="blockmap", reason_class="B") for u in (_lst(bm, "unknown") if bm is not None else [])]
    sec["parser_failures"] = _section(pf)
    return sec


def _hw_groups(hw, pred, tag) -> list[dict]:
    g: dict = {}
    for n in hw:
        try:
            if pred(n):
                key = (_pdir(n.project), (n.station or "").casefold())
                g[key] = g.get(key, 0) + 1
        except Exception:  # noqa: BLE001 - alan yoksa düğüm sayılmaz
            continue
    return [_item(k[0], tag, k[0], k[1], nodes=v) for k, v in sorted(g.items())]


# ---------------------------------------------------------------------------
# sahiplik grafiği
# ---------------------------------------------------------------------------
def _ownership(o) -> dict:
    d = o.discovery
    bm = getattr(o, "blockmap", None)
    links = _lst(bm, "links") if bm is not None else []
    stations = _unique_stations(o)
    np_ = getattr(o, "netpro", None)
    pcs = _lst(np_, "pc_stations") if np_ is not None else []
    os_all = [p for p in _lst(o, "os_projects") if not getattr(p.info, "is_library", False)]
    ph = dict(getattr(o, "plant_hierarchies", None) or {})
    una = {k: [] for k in ("projects", "libraries", "stations", "pc_stations", "s7_programs", "block_folders", "source_folders",
                           "chart_folders", "wincc_projects")}

    # --- projeler (klasör -> düğüm); MP üyeliği klasör içerme kuralı ---
    pnodes: dict = {}
    for p in sorted(d.projects or []):
        pd = _pdir(p)
        pnodes[pd] = {"id": hid(pd), "rel": _mask(p), "stations": [], "networks": None, "pdm_data": 0,
                      "plant_hierarchy": None, "os_assignments": []}
    mps = {m: {"id": hid(m), "rel": _mask(m), "projects": [], "master_data_libraries": [], "libraries": []}
           for m in sorted(d.multiprojects or [])}
    # --- istasyon düğümleri ---
    snodes: dict = {}
    for s in stations:
        n = {"id": hid("st", s["project"], s["name"]), "kind": "as" if s["st"] is not None and s["st"].cpus else "station",
             "cpus": [], "s7_programs_cpu_unresolved": [], "pc_station": None}
        st = s["st"]
        for i, c in enumerate(getattr(st, "cpus", None) or []):
            n["cpus"].append({"id": hid("cpu", s["project"], s["name"], i), "_name": (c[2] or "").casefold(), "s7_programs": []})
        snodes[(s["project"], (s["name"] or "").casefold())] = n
    for p in pcs:
        key = (_pdir(p.project), (p.name or "").casefold())
        n = snodes.setdefault(key, {"id": hid("st", key[0], p.name), "kind": "pc_station", "cpus": [],
                                    "s7_programs_cpu_unresolved": [], "pc_station": None})
        n["pc_station"] = {"id": hid("pc", key[0], p.name), "type_code": p.type_code, "wincc_projects": []}
    # --- OS projelerini PC station / projeye bağla ---
    os_pics: dict = {}
    for p in os_all:
        pd, nm = _pdir(p.info.project), (p.info.path.rsplit("/", 1)[-1] or "").casefold()
        osn = {"id": hid("os", p.info.path), "rel": _mask(p.info.path), "role": p.role,
               "mcp": bool(getattr(p.info, "mcp", "")), "custom_pictures": getattr(p.info, "custom_pictures", 0) or 0}
        os_pics[osn["id"]] = osn["custom_pictures"]
        if pd in pnodes:
            pst = snodes.get((pd, nm))
            hit = bool(pst and pst["pc_station"] is not None)
            if hit:
                pst["pc_station"]["wincc_projects"].append(osn)
            # PC station <-> MCP: kesin bağ yalnız OS klasör adı == PC station adı ise ("name_equal"); aksi halde bağ KURULMAZ,
            # aynı projedeki PC station'lar yalnız aday olarak listelenir (adaylar bağ değildir).
            cands = [] if hit else sorted(s["pc_station"]["id"] for (k, _n), s in snodes.items()
                                          if k == pd and s["pc_station"] is not None)
            pnodes[pd]["os_assignments"].append({"os_id": osn["id"], "pc_station_id": pst["pc_station"]["id"] if hit else None,
                                                 "match": "name_equal" if hit else "none", "pc_station_candidates": cands})
        else:
            una["wincc_projects"].append(osn)
    # --- program zincirini bağla ---
    srcs: dict = {}
    for r in _lst(o, "source_info"):
        for c in r["inv"].containers:
            srcs.setdefault((r["project_dir"], c.program_id), []).append(
                {"id": hid("src", r["inv"].path, c.container_id), "rel": _mask(r["inv"].path), "sources": len(c.sources)})
    charts: dict = {}
    for r in _lst(o, "chart_store_info"):
        charts.setdefault(r["project_dir"], []).append({"id": hid("chart", r["env"]), "rel": _mask(r["env"]),
                                                       "cfc": r["cfc"], "sfc": r["sfc"]})
    bfs = {b.info.path.lower(): b for b in _lst(o, "block_folders")}
    per_proj = {}
    for l in links:
        per_proj.setdefault(l.project, []).append(l)
    used_src: set = set()
    used_chart: set = set()
    used_bf: set = set()
    for l in links:
        pd = _pdir(l.project)
        b = bfs.get((l.block_folder or "").lower())
        pn = {"id": hid("prog", l.project, l.program_id), "program_id": l.program_id,
              "block_folder": {"id": hid("bf", b.info.path), "rel": _mask(b.info.path), "empty": b.info.is_empty} if b else None,
              "source_folder": srcs.get((l.project, l.program_id), []), "chart_folder": []}
        if (l.project, l.program_id) in srcs:
            used_src.add((l.project, l.program_id))
        if b:
            used_bf.add(b.info.path.lower())
        if len(per_proj[l.project]) == 1 and l.project in charts:
            pn["chart_folder"] = charts[l.project]
            used_chart.add(l.project)
        sn = snodes.get((pd, (l.station_name or "").casefold())) if l.station_name else None
        if sn is None or pd not in pnodes:
            una["s7_programs"].append(dict(pn, project_id=hid(pd) if pd in pnodes else None))
            continue
        sn.setdefault("_pending", []).append((l, pn))
    for sn in snodes.values():                # CPU eşlemesi: ad -> tek CPU -> sıra (rack / slot); kalan: cpu_unresolved
        pend = sorted(sn.pop("_pending", []), key=lambda x: (x[0].rack if x[0].rack is not None else 99,
                                                             x[0].slot if x[0].slot is not None else 99, x[0].program_id))
        rest = []
        for l, pn in pend:
            cpu = next((c for c in sn["cpus"] if l.cpu_name and c["_name"] == l.cpu_name.casefold() and not c["s7_programs"]), None)
            if cpu is not None:
                pn["cpu_match"] = "name"
                cpu["s7_programs"].append(pn)
            else:
                rest.append(pn)
        free = [c for c in sn["cpus"] if not c["s7_programs"]]
        if rest and (len(sn["cpus"]) == 1 or len(rest) == len(free)):
            for pn, c in zip(rest, free if len(sn["cpus"]) > 1 else sn["cpus"] * len(rest)):
                pn["cpu_match"] = "single" if len(sn["cpus"]) == 1 else "order"
                c["s7_programs"].append(pn)
        else:
            sn["s7_programs_cpu_unresolved"] += rest
    # --- istasyonları projelere, projeleri MP'lere yerleştir ---
    for (pd, _nm), sn in sorted(snodes.items()):
        for c in sn["cpus"]:
            c.pop("_name", None)
        if pd in pnodes:
            pnodes[pd]["stations"].append(sn)
        else:
            una["pc_stations" if sn["kind"] == "pc_station" else "stations"].append(sn)
    conn_by: dict = {}
    for c in (_lst(np_, "connections") if np_ is not None else []):
        k = _pdir(getattr(c, "project", "") or "")
        conn_by[k] = conn_by.get(k, 0) + 1
    subn_by: dict = {}
    for s in (_lst(np_, "subnets") if np_ is not None else []):
        k = _pdir(getattr(s, "project", "") or "")
        subn_by[k] = subn_by.get(k, 0) + 1
    pdm_by: dict = {}
    for s in stations:
        if s["st"] is not None and s["st"].pdm_used:
            pdm_by[s["project"]] = pdm_by.get(s["project"], 0) + 1
    for pd, pn in pnodes.items():
        if pd in conn_by or pd in subn_by:
            pn["networks"] = {"connections": conn_by.get(pd, 0), "subnets": subn_by.get(pd, 0)}
        pn["pdm_data"] = pdm_by.get(pd, 0)
        name = pd.rsplit("/", 1)[-1]
        phs = ph.get(name) or ph.get(pd) or next((s for s in ph.values() if s.get("project_dir") == pd), None)
        if name in ph or pd in ph or phs is not None:
            pn["plant_hierarchy"] = {"id": hid("ph", pd), "present": True}
            # PH <-> picture: PH 'picture' nesneleri ile aynı projedeki OS custom picture'ları (sahiplik = aynı proje; resim
            # bazında eşleme yok, adlar karşılaştırılmaz). Sayı yalnız hiyerarşi yapısı doğrulanmışsa (confidence high) verilir.
            ok = bool(phs) and phs.get("confidence") == "high"
            pn["plant_hierarchy"]["picture_objects"] = (phs.get("objects") or {}).get("picture", 0) if ok else None
            pn["plant_hierarchy"]["picture_owners"] = [
                {"os_id": a["os_id"], "custom_pictures": os_pics.get(a["os_id"], 0), "basis": "same_project"}
                for a in pn["os_assignments"]]
    for key, lst in charts.items():       # birden çok program: ES_LOC <-> program eşlemesi bilinmiyor -> sahibi belirsiz
        if key not in used_chart:
            una["chart_folders"] += [dict(c, project_id=hid(_pdir(key)) if _pdir(key) in pnodes else None) for c in lst]
    for key, lst in srcs.items():
        if key not in used_src:
            una["source_folders"] += [dict(c, project_id=hid(_pdir(key[0])) if _pdir(key[0]) in pnodes else None) for c in lst]
    for b in sorted(d.block_folders or [], key=lambda x: x.path):
        if b.path.lower() not in used_bf and not b.is_library:
            una["block_folders"].append({"id": hid("bf", b.path), "rel": _mask(b.path), "empty": b.is_empty,
                                         "project_id": hid(_pdir_info(b)) if _pdir_info(b) in pnodes else None})
    root_mp = [{"id": None, "rel": "-", "declared": False, "projects": [], "master_data_libraries": [], "libraries": []}]
    for p in sorted(d.projects or []):
        pd = _pdir(p)
        mp = _mp_of(d, pd)
        if mp is None and len(mps) == 1:        # tek .s7f: üyelik içerikten okunmuyor, klasör içermiyor -> tek MP varsayımı (mp_of ile aynı)
            mp = next(iter(mps))
            pnodes[pd]["membership"] = "single_mp_assumed"
        if mp is not None:
            mps[mp]["projects"].append(pnodes[pd])
        elif not mps:
            root_mp[0]["projects"].append(pnodes[pd])        # .s7f hiç yok: tek (bildirilmemiş) kök
        else:
            una["projects"].append(pnodes[pd])
    for p in sorted(d.libraries or []):
        ln = {"id": hid(_pdir(p)), "rel": _mask(p)}
        mp = _mp_of(d, _pdir(p)) or (next(iter(mps)) if len(mps) == 1 else None)
        tgt =mps[mp] if mp is not None else (root_mp[0] if not mps else None)
        if tgt is None:
            una["libraries"].append(ln)
        else:
            tgt["master_data_libraries" if _is_master(o, p) else "libraries"].append(ln)
    tops = [mps[k] for k in sorted(mps)]
    if not mps and (root_mp[0]["projects"] or root_mp[0]["libraries"] or root_mp[0]["master_data_libraries"]):
        tops = root_mp
    summary = {"multiprojects": len(mps), "projects": len(pnodes),
               "stations": sum(len(p["stations"]) for p in pnodes.values()),
               "programs_in_chain": sum(len(c["s7_programs"]) for p in pnodes.values() for s in p["stations"] for c in s["cpus"]),
               "unassigned": {k: len(v) for k, v in una.items()}}
    return {"multiprojects": tops, "unassigned": una, "summary": summary}


def build_backup_map(o) -> dict:
    """34 bölüm + `ownership`. Beklenmeyen hata bölümü düşürmez: o bölüm NOT PARSED + hata türü."""
    out: dict = {}
    try:
        secs = _sections(o)
    except Exception as ex:  # noqa: BLE001 - tüm bölümler NOT PARSED (sessiz boş sonuç değil)
        secs = {k: {"status": NOT_PARSED, "count": 0, "items": [], "error": type(ex).__name__} for k in SECTION_KEYS}
    for k in SECTION_KEYS:
        out[k] = secs.get(k) or {"status": NOT_DETECTED, "count": 0, "items": []}
    try:
        out["ownership"] = _ownership(o)
    except Exception as ex:  # noqa: BLE001
        out["ownership"] = {"status": NOT_PARSED, "error": type(ex).__name__, "multiprojects": [], "unassigned": {}, "summary": {}}
    return out


def merge_into(result: dict, o) -> dict:
    """Mevcut `backup_map` dönüşüne yeni bölümleri ekler; aynı adlı eski bölümlerin alanları korunur (eski alanlar + status / items)."""
    for k, v in build_backup_map(o).items():
        old = result.get(k)
        result[k] = {**v, **old} if isinstance(old, dict) and isinstance(v, dict) else v
    return result
