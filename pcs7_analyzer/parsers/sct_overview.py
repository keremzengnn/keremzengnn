"""SCT (Global/SCT/MP_Overview.xml) ve CFC_HWC_data.xml okuyucuları.

MP_Overview.xml: multiproject'teki proje / device / interface listesi; IP adresi onaltılık (ör. C000020A = 192.0.2.10) ya da
noktalı yazılabilir. IP müşteri verisidir: yalnız envanter Excel'inde gösterilir, tanıya / rapora / loga girmez.
CFC_HWC_data.xml: AS başına HWObject / CFCObject sayısı. CFCObject yolundan chart eşlemesi ÇIKARIMDIR (dahili güven düşük).
Boş kök = 0, hata değil.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

_HEX_IP = re.compile(r"^[0-9A-Fa-f]{8}$")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def decode_ip(v: str) -> str:
    """'C000020A' -> '192.0.2.10'; noktalı yazım olduğu gibi; boş / tanınmayan -> ''."""
    v = (v or "").strip()
    if _HEX_IP.match(v):
        n = int(v, 16)
        return ".".join(str((n >> s) & 255) for s in (24, 16, 8, 0))
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", v):
        return v
    return ""


@dataclass
class MpOverview:
    path: str = ""
    projects: int = 0
    devices: int = 0
    interfaces: int = 0
    rows: list = field(default_factory=list)        # [(device, interface, ip)]  (yalnız envanter)
    error: str = ""
    warnings: list = field(default_factory=list)

    def summary(self) -> dict:
        return {"projects": self.projects, "devices": self.devices, "interfaces": self.interfaces}


def parse_mp_overview(path, rel: str = "") -> MpOverview:
    p = Path(path)
    res = MpOverview(path=rel or p.name)
    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError) as ex:
        res.error = f"MP_Overview.xml okunamadı ({type(ex).__name__})"
        return res
    pids: set[str] = set()
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "Project":
            pids.add(el.get("projectId") or el.get("id") or el.get("name") or f"#{len(pids)}")
        elif tag == "Device":
            res.devices += 1
            if el.get("projectId"):
                pids.add(el.get("projectId"))
            dname = el.get("name", "")
            for itf in el:
                if _local(itf.tag) != "Interface":
                    continue
                res.interfaces += 1
                res.rows.append((dname, itf.get("name", ""), decode_ip(itf.get("ipAddress", ""))))
    res.projects = len(pids)
    return res


@dataclass
class CfcHwcAs:
    project: str = ""
    name: str = ""
    hw_objects: int = 0
    cfc_objects: int = 0
    cfc_paths: list = field(default_factory=list)   # CFCObject path'leri (yalnız dahili; chart eşlemesi ÇIKARIM)


@dataclass
class CfcHwc:
    path: str = ""
    stations: list = field(default_factory=list)    # list[CfcHwcAs]
    error: str = ""
    confidence: str = "low"                         # DAHİLİ: path'ten chart eşlemesi çıkarım

    def summary(self) -> dict:
        return {"as": len(self.stations), "hw_objects": sum(s.hw_objects for s in self.stations),
                "cfc_objects": sum(s.cfc_objects for s in self.stations)}


def parse_cfc_hwc(path, rel: str = "") -> CfcHwc:
    p = Path(path)
    res = CfcHwc(path=rel or p.name)
    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError) as ex:
        res.error = f"CFC_HWC_data.xml okunamadı ({type(ex).__name__})"
        return res

    def walk(el, project: str, cur: CfcHwcAs | None) -> None:
        tag = _local(el.tag)
        if tag == "Project":
            project = el.get("name", "")
        elif tag == "AS":
            cur = CfcHwcAs(project=project, name=el.get("name", ""))
            res.stations.append(cur)
        elif tag == "HWObject" and cur is not None:
            cur.hw_objects += 1
        elif tag == "CFCObject" and cur is not None:
            cur.cfc_objects += 1
            cur.cfc_paths.append(el.get("path", ""))
        for ch in el:
            walk(ch, project, cur)

    walk(root, "", None)
    return res


__all__ = ["MpOverview", "CfcHwc", "CfcHwcAs", "parse_mp_overview", "parse_cfc_hwc", "decode_ip"]
