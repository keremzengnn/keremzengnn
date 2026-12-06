"""
WinCC OS projesinin rolü (single / server / client) - dosyadan, salt-okur.

Kaynak: `<OS proje>/winccom/SETTINGS.OM` (INI, latin1, dosya adı harf duyarsız), `[Properties] ProjectType=`.
SAHA GÖZLEMİ (40+ gerçek OS projesi; Siemens belgesi DEĞİL, resmi eşleme yok): 1 = single station, 2 = server
(multi-user), 3 = client.

Kurallar:
- ProjectType=2, `[SymbolicName]` boş veya `Permanent=VOLATILE` ve `<PC adı>/Packages/*.pck` (projenin kendi export
  paketi) yok -> server, OS compile yapılmamış (configured=False).
- ProjectType yoksa (OS PC kopyaları, PCS 7 olmayan WinCC): `<PC>/Packages/*.pck` -> server (low);
  yalnız `Packages/*.pck` (import) -> client (low); hiçbiri -> '?' (varsayılan client YOK).
- ProjectType varken import edilmiş paket client kanıtı DEĞİLDİR (server başka server paketlerini import edebilir).
- Standby dosyadan kanıtlanamaz: asla 'standby' döndürülmez. .mcp IsServer, Redundancy, arşiv, ServerTags.xml kullanılmaz.
- SymbolicName değeri müşteri adı içerir: sadece varlığı (bool) döner, değer yazılmaz.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

MAX_SETTINGS_BYTES = 64 * 1024
_ROLE_BY_TYPE = {1: "single", 2: "server", 3: "client"}


@dataclass(frozen=True)
class RoleEvidence:
    project_type: int | None
    role: str                      # 'single' | 'server' | 'client' | '?'
    symbolic_name_present: bool
    configured: bool
    own_packages: int
    imported_packages: int
    source_rel: str
    confidence: str                # 'high' | 'low'


def _rel_size(e) -> tuple[str, int]:
    if isinstance(e, (tuple, list)):
        return str(e[0]), int(e[1]) if len(e) > 1 else 0
    return str(e.rel), int(getattr(e, "size", 0))


def parse_settings(text: str) -> dict[str, dict[str, str]]:
    """Küçük harfli {bölüm: {anahtar: değer}}; bozuk satırlar atlanır."""
    out: dict[str, dict[str, str]] = {}
    cur: dict[str, str] | None = None
    for line in text.splitlines():
        s = line.strip().lstrip("﻿")
        if not s or s[0] in ";#":
            continue
        if s.startswith("[") and "]" in s:
            cur = out.setdefault(s[1:s.index("]")].strip().lower(), {})
        elif "=" in s and cur is not None:
            k, v = s.split("=", 1)
            cur[k.strip().lower()] = v.strip()
    return out


def read_role(entries: Iterable, os_path: str,
              read_bytes: Callable[[str], bytes]) -> RoleEvidence:
    """
    entries: (rel, size) çiftleri veya `.rel/.size` nesneleri (Source.entries). os_path: OS proje klasörü
    (kaynağa göre relatif, '/' ayraçlı). read_bytes(rel) -> bytes (Source.read_bytes).
    """
    base = os_path.replace("\\", "/").strip("/")
    pre = (base + "/") if base else ""
    pre_l = pre.lower()
    settings_rel = ""
    settings_size = 0
    own = imported = 0
    try:
        for e in entries:
            rel, size = _rel_size(e)
            rl = rel.replace("\\", "/").lower()
            if not rl.startswith(pre_l):
                continue
            parts = rl[len(pre_l):].split("/")
            if len(parts) == 2 and parts[0] == "winccom" and parts[1] == "settings.om":
                settings_rel, settings_size = rel.replace("\\", "/"), size
            elif parts[-1].endswith(".pck"):
                if len(parts) == 3 and parts[1] == "packages":
                    own += 1
                elif len(parts) == 2 and parts[0] == "packages":
                    imported += 1
    except Exception:
        return RoleEvidence(None, "?", False, True, 0, 0, "", "low")

    ptype: int | None = None
    sym = False
    volatile = False
    if settings_rel and 0 < settings_size <= MAX_SETTINGS_BYTES:
        try:
            raw = read_bytes(settings_rel)
            data = parse_settings(raw[:MAX_SETTINGS_BYTES].decode("latin1", "replace"))
            v = data.get("properties", {}).get("projecttype", "")
            if v.strip().lstrip("+-").isdigit():
                ptype = int(v.strip())
            sn = data.get("symbolicname", {})
            volatile = sn.get("permanent", "").upper() == "VOLATILE"
            sym = any(val for k, val in sn.items() if k != "permanent")
        except Exception:
            ptype = None

    if ptype in _ROLE_BY_TYPE:
        configured = True
        if ptype == 2 and own == 0 and (not sym or volatile):
            configured = False
        return RoleEvidence(ptype, _ROLE_BY_TYPE[ptype], sym, configured, own, imported,
                            settings_rel, "high")
    if own:
        return RoleEvidence(ptype, "server", sym, True, own, imported, settings_rel, "low")
    if imported:
        return RoleEvidence(ptype, "client", sym, True, own, imported, settings_rel, "low")
    return RoleEvidence(ptype, "?", sym, True, own, imported, settings_rel, "low")
