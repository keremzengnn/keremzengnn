"""Siemens sürüm / uyumluluk kaynaklarından `data/pcs7_version_rules.json` üretir.

Kullanım:
  py -3 -X utf8 tools/extract_version_rules.py --xml <Version_Reference.xml> --xlsx <compatibility-list.xlsx> \
      -o pcs7_analyzer/data/pcs7_version_rules.json

Kaynaklar (dosyaların kendisi repoya girmez; yalnız türetilmiş veri + kısa atıf):
  1. SIMATIC PCS 7 V10.0 SP2 Version Reference (Inventory profil XML): ürün adı -> V10.0 SP2 referans sürümü.
  2. PCS 7 V10.0 compatibility list (xlsx), sayfa 'SW - PCS 7 V10.0': ürün sürümü x PCS 7 ailesi (V10.0 SP2/SP1/V10.0).
     Dipnot METNİ kopyalanmaz; yalnız dipnot numarası ('SW - Footnotes' sayfasına atıf).
  3. Upgrade zinciri adımları: elle derlenmiş atıf tablosu (STEPS, aşağıda).
Standart kütüphane yeterli (openpyxl gerekmez).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FAMILY_COLS = {"E": "V10.0 SP2", "F": "V10.0 SP1", "G": "V10.0"}
FN_RE = re.compile(r"\s*\b(\d{1,3})\)")
DOC_ID = "39980937"

# Upgrade zinciri: yalnız dokümanda yazılanlar. 'section' = dokümandaki bölüm numaraları/başlıkları (kısa atıf).
BRIEF_SECTIONS = ("1 Preparation", "2 Start PCS 7 update installation", "3 Update project (3.1-3.7)",
                  "4 Update redundant systems in normal operation", "5 Options", "6 Changed blocks",
                  "7 Previous libraries and updates")
STEPS = [
    {"from": "V9.1", "to": "V9.1 SP1", "doc": f"Entry-ID {DOC_ID}, 'Brief instructions software update from PCS 7 V9.1 to V9.1 SP1' (V1.0, 12/2021)",
     "file": "39980937_pcs7_v91_to_v91sp1_en.pdf", "sections": list(BRIEF_SECTIONS)},
    {"from": "V9.1 SP1", "to": "V9.1 SP2", "doc": f"Entry-ID {DOC_ID}, 'Brief instructions software update from PCS 7 V9.1 SP1 to V9.1 SP2' (V1.0, 08/2022)",
     "file": "39980937_pcs7_v91sp1_to_v91sp2_en.pdf", "sections": list(BRIEF_SECTIONS)},
    {"from": "V10.0", "to": "V10.0 SP1", "doc": f"Entry-ID {DOC_ID}, 'Brief instructions software update from PCS 7 V10.0 to V10.0 SP1' (V1.0, 03/2025)",
     "file": "39980937_pcs7_v10_to_V10_SP1_en.pdf", "sections": list(BRIEF_SECTIONS)},
    {"from": "V10.0 SP1 UC01", "to": "V10.0 SP2", "doc": f"Entry-ID {DOC_ID}, 'Brief instructions for updating PCS 7 V10.0 SP1 UC01 to V10.0 SP2' (V1.0, 08/2026)",
     "file": "39980937_PCS7_V10_SP1_UC01_to_V10_SP2_en.pdf", "sections": list(BRIEF_SECTIONS),
     "note": "Kaynak sürüm dokümanın başlığında 'V10.0 SP1 UC01' olarak geçer; V10.0 SP1'den UC01'e geçiş adımı bu kaynaklarda yok (doküman lazım)."},
    {"from": "V9.1 / V9.1 SP1 / V9.1 SP2 (V9.1.x)", "to": "V10.0 SP2",
     "doc": "SIMATIC PCS 7 Software update V10.0 SP2, Service Manual, 06/2026, A5E52547272-AD",
     "file": "ps7sw_b_en-US.pdf", "sections": ["4.3 Important Information for Updating Software (Requirements for Performing a Software Update)"],
     "note": "Kılavuz V9.1.x'ten V10.0.x'e yükseltmeyi belirtir; ara adım gerektiğini yazmaz."},
]
BELOW_V91 = {
    "applies_to": "V9.1 öncesi PCS 7 (V7.1 SP4 / V8.x / V9.0.x)",
    "direct_update": False,
    "action": "Bilgisayar sıfırlanıp desteklenen işletim sistemine alınır ve V10.0 SP2 yeni kurulum yapılır.",
    "supported_os": ["Windows 10 Enterprise LTSC 2019", "Windows 10 Enterprise LTSC 2021", "Windows 11 Enterprise LTSC 2024",
                     "Windows Server 2019", "Windows Server 2022", "Windows Server 2025"],
    "doc": "ps7sw_b_en-US.pdf (Software update V10.0 SP2 Service Manual, 06/2026), 4.3 Important Information for Updating Software",
    "also": "Kılavuz 'Valid for PCS 7 V7.1 SP4 or higher'; doğrudan yükseltilemeyen projelerde ara adımlar gerekir (aynı bölüm, 'Intermediate steps' notu); hangi ara adımlar: kılavuz eşlik eden dokümana atıf yapar (doküman lazım).",
}
LICENSE_STEPS = {
    "doc": "ps7sw_b_en-US.pdf, 4.3 Important Information for Updating Software",
    "from_versions": ["V7.1 SP4", "V8.0.x", "V8.1.x", "V8.2.x", "V9.0.x", "V9.1.x"], "to": "V10.0.x",
    "packages": ["V7.1 to V8.2", "V8.x to V9.x", "V9.x to V10.0.x"],
    "note": "Mevcut sürüme göre lisanslar kademeli güncellenir (fiyat/MLFB için data/license_upgrades_V10.0.csv).",
}
PRECONDITIONS = [
    {"text": "Proje en az V7.1 SP4 ile yapılandırılmış olmalı.", "doc": "ps7sw_b_en-US.pdf, 4.3"},
    {"text": "V9.0 SP3 ve üstü kaynak projede AS kütüphane güncellemesi (AS Stop) olmadan, yedekli OS ile sürekli izleyerek V10.0 SP2'ye güncelleme mümkün.", "doc": "ps7sw_b_en-US.pdf, 'Documentation for the software update' (Introduction)"},
    {"text": "V10.0 SP2 Microsoft SQL Server 2019 destekler.", "doc": "ps7sw_b_en-US.pdf, 4.3"},
    {"text": "SIMATIC PCS 7 BOX RTX güncellenemez.", "doc": "ps7sw_b_en-US.pdf, 4.x (Note)"},
    {"text": "Güncellemeden önce: yedek, proje arşivi, lisans yedeği, PDM verisi, WinCC AutoStart kapatma, proje erişim korumasını kaldırma.",
     "doc": f"Entry-ID {DOC_ID} brief instructions, 1 Preparation"},
]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("_", " ")).strip().lower()


def parse_xml(path: Path) -> dict:
    root = ET.parse(path).getroot()
    aliases: dict[str, tuple[str, str, str]] = {}
    for a in root.iter("Alias"):
        comp = a.find("Components/Component")
        if comp is None:
            continue
        for n in a.findall("AltNames/Name"):
            aliases[n.text.strip()] = (a.findtext("ProductName", "").strip(), comp.findtext("Version", "").strip(),
                                       comp.findtext("DisplayVersion", "").strip())
    ignored = [p.text.strip() for p in root.findall(".//IgnoreProducts/ProductName") if p.text]
    rows = []
    for s in root.iter("Subcondition"):
        name = (s.findtext("Value1") or "").strip()
        ref, disp = (s.findtext("Value2") or "").strip(), (s.findtext("DisplayValue2") or "").strip()
        prod, tver, tdisp = aliases.get(name, ("", "", ""))
        row = {"installed_name": name, "product": prod, "ref": ref, "ref_display": disp, "operator": "<="}
        if tver and tver != ref:
            row["target"], row["target_display"] = tver, tdisp
        rows.append(row)
    rows.sort(key=lambda r: norm(r["installed_name"]))
    return {"profile": root.get("Name", ""), "profile_version": root.get("ProfileVersion", ""),
            "ignored_products": sorted(ignored), "products": rows}


def _xlsx_sheet(z: zipfile.ZipFile, ss: list[str], path: str) -> list[tuple[int, dict[str, str]]]:
    out = []
    for row in ET.fromstring(z.read(path)).iter(M + "row"):
        d = {}
        for c in row.findall(M + "c"):
            v = c.find(M + "v")
            if v is None:
                continue
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            d[col] = ss[int(v.text)] if c.get("t") == "s" else v.text
        out.append((int(row.get("r")), d))
    return out


def _split_fn(text: str) -> tuple[str, list[int]]:
    fns = [int(x) for x in FN_RE.findall(text)]
    return re.sub(r"\s+", " ", FN_RE.sub("", text)).strip(" ,"), fns


def parse_xlsx(path: Path) -> dict:
    z = zipfile.ZipFile(path)
    ss = ["".join(t.text or "" for t in si.iter(M + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(M + "si")]
    names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).find(M + "sheets")]
    idx = names.index("SW - PCS 7 V10.0") + 1
    rows = _xlsx_sheet(z, ss, f"xl/worksheets/sheet{idx}.xml")
    group = product = os_family = ""
    pfn: list[int] = []
    compat, oses = [], []
    for _, d in rows:
        if "B" in d and d["B"].strip() and "C" not in d and "D" not in d:
            group = d["B"].strip()
            continue
        if "D" not in d:
            continue
        in_os = group == "Operating systems"
        if "C" in d and d["C"].strip():
            if in_os:
                os_family = _split_fn(d["C"])[0]
            else:
                product, pfn = _split_fn(d["C"])
        ver, vfn = _split_fn(d["D"])
        fams = {}
        for col, fam in FAMILY_COLS.items():
            cell = d.get(col)
            if cell is None or "√" not in cell:
                continue
            _, cfn = _split_fn(cell.replace("√", "").replace("(delivery version)", ""))
            fams[fam] = {"delivery": "(delivery version)" in cell, **({"fn": cfn} if cfn else {})}
        if not fams:
            continue
        if in_os:
            oses.append({"os": os_family, "edition": ver, "families": fams, **({"fn": vfn} if vfn else {})})
        else:
            e = {"group": group, "product": product, "version": ver, "families": fams}
            if vfn or pfn:
                e["fn"] = sorted(set(vfn + pfn))
            compat.append(e)
    return {"sheet": "SW - PCS 7 V10.0", "footnotes_sheet": "SW - Footnotes", "families": list(FAMILY_COLS.values()),
            "operating_systems": oses, "software": compat}


def delivery_map(software: list[dict]) -> dict:
    """STEP 7 / WinCC / PCS 7 Tools: 'delivery version' işaretli sürümler (PCS 7 ailesi başına)."""
    keys = {"STEP 7": "STEP 7", "WinCC": "WinCC", "PCS 7 Tools": "PCS 7 Tools", "CFC": "CFC", "SFC": "SFC",
            "S7-SCL": "S7-SCL", "Microsoft SQL Server": "Microsoft SQL Server", "Automation License Manager": "Automation License Manager"}
    out: dict[str, dict[str, list[str]]] = {}
    for e in software:
        if e["product"] not in keys:
            continue
        for fam, info in e["families"].items():
            if info["delivery"]:
                out.setdefault(fam, {}).setdefault(keys[e["product"]], [])
                if e["version"] not in out[fam][keys[e["product"]]]:
                    out[fam][keys[e["product"]]].append(e["version"])
    return out


def build(xml_path: Path, xlsx_path: Path) -> dict:
    ref = parse_xml(xml_path)
    comp = parse_xlsx(xlsx_path)
    return {
        "_note": "Türetilmiş veri (Siemens belge metni değil). Üretim: tools/extract_version_rules.py. Dipnot metni kopyalanmadı: yalnız numara.",
        "sources": {
            "version_reference": "SIMATIC PCS 7 V10.0 SP2 Version Reference (Inventory profil XML), profil " + ref["profile"],
            "compatibility_list": "PCS 7 V10.0 compatibility list (xlsx, 2026-08-28), sayfa 'SW - PCS 7 V10.0' / 'SW - Footnotes'",
            "upgrade_briefs": f"Entry-ID {DOC_ID} brief instructions (4 PDF)",
            "update_manual": "SIMATIC PCS 7 Software update V10.0 SP2 Service Manual, 06/2026, A5E52547272-AD",
            "step7_compat": "STEP 7 Compatibility list V5.7.4 (11/2025): sütun düzeni metinden güvenilir ayrıştırılamadı; yalnız bağımlılık notları (bkz. step7_notes)",
        },
        "target": "V10.0 SP2",
        "version_reference": ref,
        "compatibility": comp,
        "delivery_versions": delivery_map(comp["software"]),
        "step7_notes": [
            {"text": "S7-F Systems CFC ve STEP 7 V5.7'nin ilgili S7-PM paketini gerektirir.", "doc": "STEP_7_-_Compatibility_list_-_V574.pdf, S7-F Systems tablosu notu"},
            {"text": "SIMATIC Safety Matrix S7-F Systems ve CFC gerektirir.", "doc": "STEP_7_-_Compatibility_list_-_V574.pdf, Safety Matrix tablosu notu"},
            {"text": "Drive Control Chart (DCC) için S7 technology belirli CFC sürümlerini içerir; başka CFC sürümleriyle birleştirilemez.", "doc": "STEP_7_-_Compatibility_list_-_V574.pdf, S7 technology notu"},
        ],
        "upgrade": {"steps": STEPS, "below_v91": BELOW_V91, "license_steps": LICENSE_STEPS, "preconditions": PRECONDITIONS},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xml", required=True)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    data = build(Path(a.xml), Path(a.xlsx))
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"ürün (XML): {len(data['version_reference']['products'])}, yazılım satırı: {len(data['compatibility']['software'])}, "
          f"OS satırı: {len(data['compatibility']['operating_systems'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
