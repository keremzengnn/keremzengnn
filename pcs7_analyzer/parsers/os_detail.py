"""
OS (WinCC) projesi detay okuyucusu: envanterde "bir PCS 7 OS'inde neye bakılır" sorusunun backup'tan okunabilen kısmı.

`os_detail(src, os_project) -> OsDetail`. Salt-okur; hiçbir alan müşteri metni (picture / tag / script adı, PC adı) taşımaz:
yalnız sayılar, Siemens şema adları (exe, LCID, WinCC sürüm dizisi) ve sınıflar. Bozuk dosya çökertmez (alan notuna yazılır).

Kaynaklar ve biçim bilgisi (gerçek paketlerde yapı teyitli, 2026-12-15; ayrıntı docs/os_findings.md):
- GraCS/*.pdl = OLE compound file. Akışlar: 'Contents' (picture verisi), '\\x05SummaryInformation' (prop 6: 'Saved with Version: Vx'
  satırları), 'AP_INPROC_ADMIN/PCODE/SCODE' (C action'lar; boş = 12/4/4 bayt), 'Events' / 'Scripting' (VBS action'lar),
  'DynamicsStream'. Gömülü action tespiti akış boyutundan (ÇIKARIM): PCODE > 4 bayt = C action; Events / Scripting > 0 = VBS.
  Dosya geneli metin taraması KULLANILMAZ (OLE'nin boş sektörlerinde silinmiş eski kod duruyor; yanıltıcı).
- 'Contents' başı: 16 bayt GUID + 2 bayt, FF FE FF + uzunluk + UTF-16 picture adı, 2 x int32 0, int32 genişlik, int32 yükseklik.
- OS projesi ana .mdf (<os>.mdf): TXTLanguages (LCID @0), CC_Prj_Options ('HMIProject.DefaultLanguage'), TimeSyncGeneral
  (anahtar / değer), TimeSyncDevices (erişim noktası türü: IE / LAN), TM_Hierarchie (picture tree: seq, nesne, ebeveyn + PDL adı),
  MCPTSTARTUNIT (runtime başlangıç listesi exe), MSClass / MSType / MSMsgGroup / MSBlock / MSMsgs (Alarm Logging),
  PDE#ARCHIVES / PDE#TIMES (Tag Logging), UA#Archive (User Archive), PRT#JOBS (rapor), PW_USER / PW_AREA / PW_PERM, LBM_INFO
  (Lifebeat). <os>Tlg.mdf 'Archive' = archive tag (wincc_alg.read_tlg), <os>Alg.mdf AlgCSData<LANG> = alarm metin dilleri.
- Bağlantılar: wincc_conn.parse_mdf (MCPTCONNECTION + MCPTCHANNELUNIT); TCP/IP burada Industrial Ethernet'ten ayrı sayılır.

Her alanın durumu `OsDetail.status[alan] = FieldStatus(status, reason_class, note)`; status FOUND / PARTIAL / NOT_PARSABLE /
NOT_IN_BACKUP, reason_class A-J (A beklenen ama bulunamadı, B bulundu / parser anlamıyor, C kısmen, D normalde backup'ta yok,
E online PLC, F OS server, G ES yazılım envanteri, H ALM, I müşteri dokümanı, J 3. parti).
"""
from __future__ import annotations

import re
import struct
from collections import Counter
from dataclasses import dataclass, field

FOUND, PARTIAL, NOT_PARSABLE, NOT_IN_BACKUP = "FOUND", "PARTIAL", "NOT_PARSABLE", "NOT_IN_BACKUP"
REASONS = {"A": "beklenen ama bulunamadı", "B": "bulundu, parser anlamıyor", "C": "kısmen çıkarıldı",
           "D": "normalde proje backup'ında yok", "E": "online PLC gerekir", "F": "OS server gerekir",
           "G": "ES yazılım envanteri gerekir", "H": "ALM gerekir", "I": "müşteri dokümanı gerekir",
           "J": "3. parti üretici verisi gerekir"}

PDL_HEAD = 4 * 1024 * 1024          # PDL başına okunan en çok bayt (gerçek custom PDL medyanı < 1 MB)
PDL_BUDGET = 256 * 1024 * 1024      # OS başına PDL okuma toplamı (aşılırsa kalanlar 'okunmadı')
MAX_MDF = 512 * 1024 * 1024         # wincc_mdf ile aynı sınır
MAX_SIDE_MDF = 256 * 1024 * 1024    # Alg / Tlg .mdf

# Her OS projesinde görülen PCS 7 standart global C action'ları (8/8 gerçek pakette) ve standart başlık dosyaları
STANDARD_PAS = frozenset({"autoload.pas", "checkifopen.pas", "checklevel.pas", "dojobasync.pas", "langchg.pas"})
STANDARD_LIB = frozenset({"ap_pbib.h", "apdefap.h"})

# MCPTSTARTUNIT exe -> okunur ad (Siemens runtime bileşenleri; listede olması = başlangıç listesinde tanımlı)
STARTUP_APPS = {"pdlrt.exe": "Graphics Runtime", "msrt.exe": "Alarm Logging Runtime", "pdert.exe": "Tag Logging Runtime",
                "gscrt.exe": "Global Script Runtime", "textbirt.exe": "Text Library Runtime", "rptrt.exe": "Report Runtime",
                "ccusracv.exe": "User Archive", "cctmtimesync.exe": "Time Synchronization", "hmrt.exe": "Horn",
                "sfcrt.exe": "SFC Runtime", "oslthandlerx.exe": "OS Lifebeat / LTM handler", "ccperfmon.exe": "Performance monitor",
                "opc-da_enable.exe": "OPC DA", "ccrestservice.exe": "REST service", "cccloudconnect.exe": "Cloud Connector",
                "ccalgialarmdatacollector.exe": "Alarm data collector", "cconlcmp.exe": "Online compile (Delta)",
                "ccemergencywatchrtserver.exe": "Emergency watch", "cccsigrtserver.exe": "Group display (CSig)",
                "ccttrtserver.exe": "Picture Tree runtime", "s7jcbaax.exe": "S7 job / channel helper"}

LCID = {0x0407: "de-DE", 0x0409: "en-US", 0x0809: "en-GB", 0x040A: "es-ES", 0x0C0A: "es-ES", 0x040C: "fr-FR",
        0x0410: "it-IT", 0x041F: "tr-TR", 0x0419: "ru-RU", 0x0804: "zh-CN", 0x0411: "ja-JP", 0x0412: "ko-KR",
        0x0416: "pt-BR", 0x0816: "pt-PT", 0x0415: "pl-PL", 0x0405: "cs-CZ", 0x040E: "hu-HU", 0x0413: "nl-NL",
        0x041D: "sv-SE", 0x0406: "da-DK", 0x0414: "nb-NO", 0x040B: "fi-FI", 0x0408: "el-GR", 0x0418: "ro-RO",
        0x0401: "ar-SA", 0x0429: "fa-IR", 0x041A: "hr-HR", 0x0424: "sl-SI", 0x041B: "sk-SK", 0x0402: "bg-BG"}


@dataclass(frozen=True)
class FieldStatus:
    status: str
    reason_class: str = ""     # A-J; FOUND için boş
    note: str = ""

    @property
    def label(self) -> str:
        r = f" ({self.reason_class}: {REASONS.get(self.reason_class, '')})" if self.reason_class else ""
        return self.status + r


@dataclass
class PdlInfo:
    ole: bool = False
    dir_complete: bool = False
    size: tuple[int, int] | None = None       # (genişlik, yükseklik)
    c_action: bool | None = None
    vbs_action: bool | None = None
    saved_with: str | None = None             # son 'Saved with Version' değeri (ör. 'V7.3 Upd4')


@dataclass
class OsDetail:
    os_project: str
    pdl: dict = field(default_factory=dict)            # total / system / standard / custom / faceplate / f_faceplate / typicals; *_bytes
    resolution: Counter = field(default_factory=Counter)      # 'GxY' -> custom picture sayısı
    saved_with: Counter = field(default_factory=Counter)      # son kaydeden WinCC sürümü -> custom picture sayısı
    embedded: dict = field(default_factory=dict)       # examined, c, vbs, any, unknown, not_read, budget_skipped
    scripts: dict = field(default_factory=dict)        # c_action_std / c_action_custom / c_function / vbs_module / vbs_action / header
    connections: Counter = field(default_factory=Counter)     # named / industrial_ethernet / tcpip / opc / diğer
    languages: list = field(default_factory=list)      # proje (text library) dilleri: 'de-DE' / 'LCID 0x...'
    default_language: str | None = None
    alarm_languages: list = field(default_factory=list)       # Alg.mdf AlgCSData<KOD> (ör. 'ENU')
    time_sync: dict = field(default_factory=dict)      # configured, active, devices {IE/LAN: n}, third_party, as_side
    picture_tree: dict = field(default_factory=dict)   # pictures, in_gracs, custom_in_tree, custom_total, depth, ph_picture_links
    faceplates: dict = field(default_factory=dict)     # apl / f / lm / sfc / other, types {önek: n}, block_icon_migration
    alarm: dict = field(default_factory=dict)          # classes / types / groups / blocks / messages
    archive: dict = field(default_factory=dict)        # pv_archives / cycles / archive_tags / user_archives / report_jobs
    users: dict = field(default_factory=dict)          # users_groups / areas / permissions
    options: dict = field(default_factory=dict)        # lifebeat / web_navigator / opc_ua / opc_da / redundancy / ssm
    startup_apps: list = field(default_factory=list)   # okunur adlar (MCPTSTARTUNIT)
    status: dict = field(default_factory=dict)         # alan -> FieldStatus
    notes: list = field(default_factory=list)          # okuma hataları (müşteri metni yok)
    sources: dict = field(default_factory=dict)        # alan -> dosya yolu (göreli)
    tags: dict = field(default_factory=dict)           # internal / external / total [+ unresolved] (MCPTVARIABLEDESC bağlantı ayrımı; okunamıyorsa boş)
    alarm_by_class: dict = field(default_factory=dict)       # MSMsgs CLASS numarası -> mesaj sayısı
    alarm_priorities: dict = field(default_factory=dict)     # MSMsgs Priority -> mesaj sayısı
    languages_filled: list = field(default_factory=list)     # TXTTABLE'da metni dolu (satırların >= %50'si) diller
    language_fill: dict = field(default_factory=dict)        # dil adı -> TXTTABLE'da dolu satır sayısı

    def summary_rows(self) -> list[tuple[str, str, str]]:
        """Envanter için (Konu, Değer, Durum) satırları; değer metni müşteri adı içermez."""
        st = self.status
        rows = []

        def add(key: str, label: str, value: str) -> None:
            s = st.get(key)
            rows.append((label, value, s.label if s else ""))

        p = self.pdl
        add("pdl", "Picture (PDL)", f"toplam {p.get('total', 0)} · custom {p.get('custom', 0)} · faceplate "
            f"{p.get('faceplate', 0) + p.get('f_faceplate', 0)} · typicals {p.get('typicals', 0)} · sistem {p.get('system', 0)}"
            if p else "")
        add("resolution", "Picture boyutu (custom)", ", ".join(f"{k}: {v}" for k, v in self.resolution.most_common()))
        e = self.embedded
        if st.get("embedded") and st["embedded"].status == FOUND:
            add("embedded", "PDL içi action (custom)", f"C {e.get('c', 0)} · VBS {e.get('vbs', 0)} · toplam {e.get('any', 0)} picture")
        else:
            add("embedded", "PDL içi action (custom)", f"doğrulanamadı ({e.get('examined', 0)}/{p.get('custom', 0)} picture incelendi)")
        s = self.scripts
        add("scripts", "Script dosyaları", f"C action custom {s.get('c_action_custom', 0)} (standart {s.get('c_action_std', 0)}) · "
            f"C fonksiyon {s.get('c_function', 0)} · VBS modül {s.get('vbs_module', 0)} · VBS action {s.get('vbs_action', 0)}"
            if s else "")
        add("connections", "Bağlantılar", ", ".join(f"{k} {v}" for k, v in sorted(self.connections.items())))
        add("languages", "Proje dilleri", ", ".join(self.languages) +
            (f" (varsayılan {self.default_language})" if self.default_language else ""))
        t = self.time_sync
        if t.get("configured"):
            v = ("aktif" if t.get("active") else "devre dışı") + ("; " + ", ".join(f"{k} {n}" for k, n in t.get("devices", {}).items())
                                                                 if t.get("devices") else "")
        elif t.get("configured") is False:
            v = "yapılandırma kaydı yok"
        else:
            v = ""
        add("time_sync", "Time synchronization (OS)", v)
        pt = self.picture_tree
        add("picture_tree", "Picture tree", f"{pt.get('pictures', 0)} picture, derinlik {pt.get('depth', 0)}, custom picture'ın "
            f"{pt.get('custom_in_tree', 0)}/{pt.get('custom_total', 0)}'i ağaçta"
            + (f", PH picture bağlantısı {pt['ph_picture_links']}" if pt.get("ph_picture_links") is not None else "") if pt else "")
        f = self.faceplates
        add("faceplates", "Faceplate PDL", f"APL {f.get('apl', 0)} · F {f.get('f', 0)} · Logic Matrix {f.get('lm', 0)} · SFC "
            f"{f.get('sfc', 0)} · diğer {f.get('other', 0)} ({len(f.get('types', {}))} block tipi)" if f else "")
        a = self.alarm
        add("alarm", "Alarm Logging", " · ".join(f"{k} {v}" for k, v in a.items()))
        add("archive", "Arşiv / rapor", " · ".join(f"{k} {v}" for k, v in self.archive.items()))
        add("users", "User Administrator", " · ".join(f"{k} {v}" for k, v in self.users.items()))
        add("options", "Opsiyon izleri", ", ".join(k for k, v in self.options.items() if v))
        return rows


# ---------------------------------------------------------------------------
# PDL (OLE compound file)
# ---------------------------------------------------------------------------
_OLE_SIG = bytes.fromhex("D0CF11E0A1B11AE1")
_ENDCHAIN = -2
_SAVED = re.compile(r"Saved with Version:\s*(V[0-9][0-9.]*(?:\s+(?:Upd|SP|incl\.)\s*[0-9A-Za-z.]+)*)")


def _ole(d: bytes):
    """-> (streams {ad: (start, size)}, dir_complete, read_stream(name, limit) ) veya None (OLE değil)."""
    if len(d) < 512 or d[:8] != _OLE_SIG:
        return None
    shift, mshift = struct.unpack_from("<HH", d, 30)
    if shift not in (9, 12) or mshift > shift:
        return None
    ss, mss = 1 << shift, 1 << mshift
    nfat = struct.unpack_from("<I", d, 44)[0]
    dir_start = struct.unpack_from("<i", d, 48)[0]
    mini_cut = struct.unpack_from("<I", d, 56)[0]
    mfat_start = struct.unpack_from("<i", d, 60)[0]
    difat = struct.unpack_from("<109i", d, 76)

    def sec(i: int) -> bytes | None:
        o = (i + 1) * ss
        return d[o:o + ss] if 0 <= i and o + ss <= len(d) else None

    fat: list[int] = []
    for s in difat[:min(nfat, 109)]:
        b = sec(s)
        if b is None:
            break
        fat.extend(struct.unpack("<%di" % (ss // 4), b))

    def chain(st: int, limit: int = 1 << 20):
        """-> (sektör listesi, tam mı)"""
        out, seen = [], set()
        while st >= 0 and len(out) < limit:
            if st in seen or st >= len(fat):
                return out + ([st] if st not in seen else []), False
            seen.add(st)
            out.append(st)
            st = fat[st]
        return out, st == _ENDCHAIN or len(out) >= limit

    def read_big(st: int, size: int, limit: int) -> bytes:
        need = min(size, limit)
        secs, _ok = chain(st, need // ss + 1)
        buf = bytearray()
        for i in secs:
            b = sec(i)
            if b is None:
                break
            buf += b
            if len(buf) >= need:
                break
        return bytes(buf[:need])

    dsecs, dir_ok = chain(dir_start)
    dirb = b"".join(x for x in (sec(i) for i in dsecs) if x is not None)
    dir_ok = dir_ok and all(sec(i) is not None for i in dsecs)
    streams: dict[str, tuple[int, int]] = {}
    root = None
    for k in range(min(len(dirb) // 128, 4096)):
        e = dirb[k * 128:(k + 1) * 128]
        nl = struct.unpack_from("<H", e, 64)[0]
        typ = e[66]
        if typ == 0 or not 2 <= nl <= 64:
            continue
        name = e[:nl - 2].decode("utf-16-le", "replace")
        st = struct.unpack_from("<i", e, 116)[0]
        size = struct.unpack_from("<Q", e, 120)[0]
        if typ == 5:
            root = (st, size)
        elif typ == 2:
            streams.setdefault(name, (st, size))
    mini = b""
    mfat: list[int] = []
    if root and root[1]:
        mini = read_big(root[0], root[1], 8 * 1024 * 1024)
        if mfat_start >= 0:
            mb = read_big(mfat_start, 1 << 22, 1 << 20)
            mfat = list(struct.unpack("<%di" % (len(mb) // 4), mb[:len(mb) // 4 * 4]))

    def read_stream(name: str, limit: int) -> bytes:
        st, size = streams[name]
        if size < mini_cut:
            buf, seen = bytearray(), set()
            while 0 <= st < len(mfat) and st not in seen and len(buf) < min(size, limit):
                seen.add(st)
                buf += mini[st * mss:(st + 1) * mss]
                st = mfat[st]
            return bytes(buf[:min(size, limit)])
        return read_big(st, size, limit)

    return streams, dir_ok, read_stream


def _propset_string(b: bytes, pid: int) -> str | None:
    """OLE property set (ilk bölüm) içinden VT_LPWSTR / VT_LPSTR özellik değeri."""
    try:
        if len(b) < 48 or struct.unpack_from("<I", b, 24)[0] < 1:
            return None
        off = struct.unpack_from("<I", b, 44)[0]
        _size, cnt = struct.unpack_from("<II", b, off)
        for k in range(min(cnt, 256)):
            p, po = struct.unpack_from("<II", b, off + 8 + 8 * k)
            if p != pid:
                continue
            o = off + po
            vt, n = struct.unpack_from("<II", b, o)
            if vt == 31:
                return b[o + 8:o + 8 + 2 * min(n, 4096)].decode("utf-16-le", "replace")
            if vt == 30:
                return b[o + 8:o + 8 + min(n, 8192)].decode("latin1", "replace")
            return None
    except struct.error:
        return None
    return None


def contents_size(b: bytes) -> tuple[int, int] | None:
    """'Contents' akışı başından picture genişlik / yükseklik. Biçim tutmazsa None (tahmin yok)."""
    o = b.find(b"\xff\xfe\xff", 0, 64)
    if o < 0 or len(b) < o + 4:
        return None
    n, s = b[o + 3], o + 4
    if n == 0xFF:
        if len(b) < o + 6:
            return None
        n, s = struct.unpack_from("<H", b, o + 4)[0], o + 6
    p = s + 2 * n
    if len(b) < p + 16:
        return None
    z1, z2, w, h = struct.unpack_from("<4i", b, p)
    if z1 or z2 or not (100 <= w <= 10000 and 100 <= h <= 10000):
        return None
    return w, h


def pdl_info(d: bytes) -> PdlInfo:
    info = PdlInfo()
    o = _ole(d)
    if o is None:
        return info
    streams, dir_ok, rs = o
    info.ole, info.dir_complete = True, dir_ok
    if "Contents" in streams:
        try:
            info.size = contents_size(rs("Contents", 1024))
        except (struct.error, IndexError):
            pass
    pc = streams.get("AP_INPROC_PCODE")
    if pc is not None:
        info.c_action = pc[1] > 4
    elif dir_ok and "Contents" in streams:
        info.c_action = False
    vbs = [streams[n][1] for n in ("Events", "Scripting") if n in streams]
    if any(vbs):
        info.vbs_action = True
    elif dir_ok and "Contents" in streams:
        info.vbs_action = False
    si = "\x05SummaryInformation"
    if si in streams:
        try:
            txt = _propset_string(rs(si, 256 * 1024), 6) or ""
            found = _SAVED.findall(txt)
            if found:
                info.saved_with = re.sub(r"\s+", " ", found[-1]).strip()
        except (struct.error, IndexError, KeyError):
            pass
    return info


def scan_custom_pdls(src, custom, pdl_head: int = PDL_HEAD, budget: int = PDL_BUDGET):
    """Custom PDL'leri küçükten büyüğe okur: (entry, kind, PdlInfo | None). kind: ok / not_ole / budget / not_read (pakette içerik yok,
    özet de yok) / read_error. Paket (`PackageSource.pdl_infos`, `_pcs7_pdl_info.csv`) özeti varsa PDL içeriği okunmaz, kayıtlı
    sonuç kullanılır: paket = orijinal (kırpılmış PDL başı yanıltmaz). `custom`: OS başına tek proje (bütçe OS başınadır)."""
    stored = getattr(src, "pdl_infos", None) or {}
    used = 0
    for e in sorted(custom, key=lambda x: (int(x.size or 0), x.rel)):
        if e.rel in stored:
            kind, info = stored[e.rel]
            yield e, kind, info
            continue
        if used >= budget:
            yield e, "budget", None
            continue
        try:
            d = src.read_head(e.rel, pdl_head)
        except FileNotFoundError:
            yield e, "not_read", None
            continue
        except Exception:  # noqa: BLE001
            yield e, "read_error", None
            continue
        used += len(d)
        try:
            info = pdl_info(d)
        except Exception:  # noqa: BLE001
            info = PdlInfo()
        yield e, ("ok" if info.ole else "not_ole"), info


PDL_INFO_FILE = "_pcs7_pdl_info.csv"
PDL_INFO_HEADER = "#pcs7_pdl_info"
PDL_INFO_VERSION = "1"


def pdl_info_row(rel: str, kind: str, info: PdlInfo | None) -> list[str]:
    """Paket özet satırı: rel, kind, genişlik, yükseklik, C action (1/0/boş), VBS (1/0/boş), kaydeden sürüm."""
    w, h = (info.size if info is not None and info.size else ("", ""))
    flag = lambda v: "" if v is None else ("1" if v else "0")  # noqa: E731
    return [rel, kind, str(w), str(h), flag(info.c_action if info else None), flag(info.vbs_action if info else None),
            (info.saved_with or "") if info else ""]


def pdl_info_from_row(r: list[str]):
    """-> (rel, kind, PdlInfo | None) veya None (bozuk satır)."""
    if len(r) < 7 or r[1] not in ("ok", "not_ole", "budget", "read_error"):
        return None
    if r[1] in ("budget", "read_error", "not_ole"):
        return r[0], r[1], (PdlInfo() if r[1] == "not_ole" else None)
    try:
        size = (int(r[2]), int(r[3])) if r[2] and r[3] else None
    except ValueError:
        return None
    t = lambda v: None if v == "" else v == "1"  # noqa: E731
    return r[0], "ok", PdlInfo(ole=True, dir_complete=True, size=size, c_action=t(r[4]), vbs_action=t(r[5]),
                               saved_with=r[6] or None)


def collect_pdl_info_rows(src, log=None) -> list[list[str]]:
    """Paketleme sırasında (tam backup okunurken) her custom PDL için özet satırı: OS projesi (GraCS'in üst klasörü) başına
    `scan_custom_pdls` ile aynı bütçe / sıra. Okunan PDL yoksa boş liste. Hata istisna fırlatmaz (PDL başına yalıtılmış)."""
    from .wincc import picture_kind
    groups: dict[str, list] = {}
    for e in src.entries:
        parts = e.rel.split("/")
        if len(parts) >= 2 and parts[-2].lower() == "gracs" and e.name.lower().endswith(".pdl") \
                and picture_kind("gracs/" + e.name.lower()) == "custom":
            groups.setdefault("/".join(parts[:-2]), []).append(e)
    rows: list[list[str]] = []
    for osdir, lst in sorted(groups.items()):
        n = 0
        try:
            for e, kind, info in scan_custom_pdls(src, lst):
                if kind == "not_read":
                    continue
                rows.append(pdl_info_row(e.rel, kind, info))
                n += 1
        except Exception as ex:  # noqa: BLE001
            if log:
                log(f"UYARI: PDL özeti alınamadı ({type(ex).__name__})")
        if log and lst:
            log(f"  PDL özeti: {n}/{len(lst)} custom picture")
    return rows


# ---------------------------------------------------------------------------
# yardımcılar
# ---------------------------------------------------------------------------
def _os_path(os_project) -> str:
    if isinstance(os_project, str):
        return os_project.strip("/")
    return str(getattr(os_project, "path", "") or "").strip("/")


def _os_name(path: str, os_project) -> str:
    n = path.rsplit("/", 1)[-1] if path else ""
    return n or str(getattr(os_project, "root_name", "") or "") or "?"


def faceplate_class(name: str) -> tuple[str, str] | None:
    """'@PG_<tip>_...pdl' -> (sınıf, tip önek). Sınıf yalnız kesin ad kalıbından: apl ('@PG_APL_'), f ('@PG_SWC_MOS', '@PG_F_'),
    lm ('@PG_LM_'), sfc ('@PG_@SFC'), diğerleri 'other' (APL / PCS 7 Library / custom ayrımı addan kesin değil)."""
    low = name.lower()
    if not (low.startswith("@pg_") and low.endswith(".pdl")):
        return None
    rest = name[4:-4]
    typ = rest.split("_", 1)[0].upper()
    if low.startswith("@pg_apl_"):
        return "apl", typ
    if low.startswith(("@pg_swc_mos", "@pg_f_")):
        return "f", typ
    if low.startswith("@pg_lm_"):
        return "lm", typ
    if low.startswith("@pg_@sfc"):
        return "sfc", typ
    return "other", typ


def _lcid(v: int) -> str:
    return LCID.get(v, f"LCID 0x{v:04X}")


def _valid_lcid(v: int) -> bool:
    return 0x0401 <= v <= 0x7FFF and (v & 0x3FF) <= 0x7F


class _Mdf:
    """Kullanıcı tablosu satırları (tek geçişte sayfa indeksi). Zincir çözülemezse keys boş."""

    def __init__(self, data: bytes):
        from .wincc_alg import _page_header, table_keys
        self.data = data
        self._schema = None
        self.keys = table_keys(data) or {}
        want = set(self.keys.values())
        self.pages: dict[tuple[int, int], list[int]] = {}
        if want:
            for pg in range(len(data) // 8192):
                h = _page_header(data, pg)
                if h in want:
                    self.pages.setdefault(h, []).append(pg)

    def has(self, table: str) -> bool:
        return table.upper() in self.keys

    def rows(self, table: str):
        from .wincc_alg import _page_rows
        key = self.keys.get(table.upper())
        for pg in self.pages.get(key, ()) if key else ():
            yield from _page_rows(self.data, pg)

    def count(self, table: str) -> int | None:
        return sum(1 for _ in self.rows(table)) if self.has(table) else None

    def cols(self, table: str):
        """syscolpars sütun listesi (Col); şema okunamadıysa None."""
        if self._schema is None:
            from .wincc_mdf import table_columns
            self._schema = table_columns(self.data)
        return self._schema.get(table.upper()) or None

    def ints(self, table: str, names: list[str], validate=None):
        """Sabit genişlikli tamsayı sütunları (şifre sütunu reddedilir); şema / doğrulama tutmazsa None."""
        from .wincc_mdf import read_ints
        cl = self.cols(table)
        if not cl or not self.has(table):
            return None
        return read_ints([fx for fx, _v in self.rows(table)], cl, names, validate)


def _s(v: bytes) -> str:
    try:
        return v.decode("utf-16-le")
    except UnicodeDecodeError:
        return ""


# ---------------------------------------------------------------------------
# ana fonksiyon
# ---------------------------------------------------------------------------
def os_detail(src, os_project, ph=None, pdl_head: int = PDL_HEAD, pdl_budget: int = PDL_BUDGET,
              max_mdf: int = MAX_MDF, read_ph: bool = True, custom_fb_names=None) -> OsDetail:
    """src: Source (entries, read_head, read_bytes, materialize). os_project: OsProjectInfo veya OS klasörünün göreli yolu.
    ph: PlantHierarchy / `PlantHierarchy.summary()` sözlüğü (veya liste); verilmezse ve read_ph ise ES projesindeki
    AMObjs/AMDBase.db okunur (picture bağlantı sayısı için). read_ph=False + ph yok: PH okunmaz (analiz zaten okudu).
    custom_fb_names: custom FB header adları; '@PG_<ad>[_...].pdl' tam eşleşenler `faceplates['custom']` olur."""
    path = _os_path(os_project)
    det = OsDetail(_os_name(path, os_project))
    pref = path + "/" if path else ""
    files = [e for e in src.entries if e.rel.startswith(pref)]
    for name, fn in (("pdl", _pdl), ("scripts", _scripts), ("options", _options), ("mdf", _mdf_part),
                     ("picture_tree_ph", _ph_part)):
        try:
            if name == "pdl":
                fn(src, det, files, pref, pdl_head, pdl_budget)
            elif name == "mdf":
                fn(src, det, files, pref, max_mdf)
            elif name == "picture_tree_ph":
                fn(src, det, path, ph, read_ph)
            else:
                fn(det, files, pref)
        except Exception as ex:  # noqa: BLE001 - bölüm yalıtılır, diğerleri sürer
            det.notes.append(f"{name}: okunamadı ({type(ex).__name__})")
    if custom_fb_names and det.faceplates:
        try:
            apply_custom_faceplates(det, files, pref, custom_fb_names)
        except Exception as ex:  # noqa: BLE001
            det.notes.append(f"faceplate: okunamadı ({type(ex).__name__})")
    det.status.setdefault("picture_text_languages", FieldStatus(
        NOT_PARSABLE, "B", "PDL 'Contents' içindeki çok dilli metin yapısı çözülmedi"))
    det.status.setdefault("as_time_sync", FieldStatus(
        NOT_PARSABLE, "B", "CPU / CP saat parametreleri (HW) eşlenmedi (bkz. probes.cpu_param_probe)"))
    det.status.setdefault("startup_picture", FieldStatus(
        NOT_PARSABLE, "B", "Graphics Runtime başlangıç resmi / pencere ayarının .mdf'teki yeri bulunamadı"))
    return det


def apply_custom_faceplates(det: OsDetail, files, pref, names) -> None:
    """Custom FB header adıyla tam eşleşen faceplate PDL'leri: '@PG_<AD>.pdl' veya '@PG_<AD>_<sonek>.pdl' (ad sınırı '_' / uzantı).
    det.faceplates['custom'] = eşleşen PDL sayısı, ['custom_types'] = eşleşen FB adı sayısı. Ad yazılmaz (sayı)."""
    want = sorted({str(n).strip().upper() for n in names if str(n).strip()}, key=len, reverse=True)
    pdl_n, hit = 0, set()
    for e in _gracs_pdls(files, pref):
        low = e.name.lower()
        if not (low.startswith("@pg_") and low.endswith(".pdl")):
            continue
        rest = e.name[4:-4].upper()
        for n in want:
            if rest == n or rest.startswith(n + "_"):
                pdl_n += 1
                hit.add(n)
                break
    det.faceplates["custom"] = pdl_n
    det.faceplates["custom_types"] = len(hit)


def _gracs_pdls(files, pref):
    out = []
    for e in files:
        sub = e.rel[len(pref):]
        parts = sub.split("/")
        if len(parts) == 2 and parts[0].lower() == "gracs" and parts[1].lower().endswith(".pdl"):
            out.append(e)
    return out


def _pdl(src, det: OsDetail, files, pref, pdl_head: int, budget: int) -> None:
    from .wincc import picture_kind
    pdls = _gracs_pdls(files, pref)
    if not pdls:
        det.status["pdl"] = FieldStatus(NOT_IN_BACKUP, "A", "GraCS altında PDL yok")
        det.status["resolution"] = det.status["embedded"] = FieldStatus(NOT_IN_BACKUP, "A", "PDL yok")
        return
    c = Counter()
    by = Counter()
    custom = []
    fp = Counter()
    types = Counter()
    for e in pdls:
        k = picture_kind("gracs/" + e.name.lower())
        k = "standard" if k == "other" else k
        c[k] += 1
        by[k + "_bytes"] += int(e.size or 0)
        if k == "custom":
            custom.append(e)
        f = faceplate_class(e.name)
        if f:
            fp[f[0]] += 1
            types[f[1]] += 1
    det.pdl = {"total": len(pdls), **{k: c.get(k, 0) for k in ("custom", "faceplate", "f_faceplate", "typicals", "system")},
               "total_bytes": sum(int(e.size or 0) for e in pdls), "custom_bytes": by.get("custom_bytes", 0),
               "custom_max_bytes": max((int(e.size or 0) for e in custom), default=0)}
    det.faceplates = {k: fp.get(k, 0) for k in ("apl", "f", "lm", "sfc", "other")}
    det.faceplates["types"] = dict(sorted(types.items()))
    det.status["pdl"] = FieldStatus(FOUND)
    det.status["faceplates"] = FieldStatus(FOUND, "", "sınıf yalnız kesin ad kalıbından; 'other' = APL / PCS 7 Library / custom "
                                           "ayrımı addan yapılamaz (block tipi listesiyle eşlenebilir)")
    det.sources["pdl"] = pref + "GraCS"
    # içerik: yalnız custom picture'lar (küçükten büyüğe, bütçe)
    emb = Counter()
    sizes_read = 0
    for _e, kind, info in scan_custom_pdls(src, custom, pdl_head, budget):
        if kind == "budget":
            emb["budget_skipped"] += 1
            continue
        if kind == "not_read":
            emb["not_read"] += 1                    # pakette yalnız listede
            continue
        if kind == "read_error":
            emb["not_read"] += 1
            emb["read_error"] += 1
            continue
        if kind == "not_ole" or info is None or not info.ole:
            emb["not_ole"] += 1
            continue
        if info.size:
            det.resolution[f"{info.size[0]}x{info.size[1]}"] += 1
            sizes_read += 1
        if info.saved_with:
            det.saved_with[info.saved_with] += 1
        if info.c_action is None or info.vbs_action is None:
            emb["unknown"] += 1
            continue
        emb["examined"] += 1
        emb["c"] += info.c_action
        emb["vbs"] += info.vbs_action
        emb["any"] += info.c_action or info.vbs_action
    det.embedded = {k: emb.get(k, 0) for k in ("examined", "c", "vbs", "any", "unknown", "not_read", "not_ole", "budget_skipped")}
    if emb["read_error"]:
        det.notes.append(f"PDL okunamadı: {emb['read_error']} dosya")
    n = len(custom)
    if not n:
        det.status["resolution"] = det.status["embedded"] = FieldStatus(FOUND, "", "custom picture yok")
        return
    if emb["examined"] == n:
        det.status["embedded"] = FieldStatus(FOUND, "", "akış adı / boyutundan (C: AP_INPROC_PCODE, VBS: Events / Scripting)")
    elif emb["examined"]:
        det.status["embedded"] = FieldStatus(PARTIAL, "C", f"{emb['examined']}/{n} custom picture incelendi; sayı yazılmaz")
    else:
        why = "pakette PDL içeriği yok (yalnız liste)" if emb["not_read"] else "OLE dizini okunamadı"
        det.status["embedded"] = FieldStatus(NOT_PARSABLE, "C" if emb["not_read"] else "B", why)
    if sizes_read == n:
        det.status["resolution"] = FieldStatus(FOUND, "", "PDL 'Contents' başlığı (picture boyutu; monitör çözünürlüğü değil)")
    elif sizes_read:
        det.status["resolution"] = FieldStatus(PARTIAL, "C", f"{sizes_read}/{n} custom picture'da boyut okundu")
    else:
        det.status["resolution"] = FieldStatus(NOT_PARSABLE, "C" if emb["not_read"] else "B",
                                               "pakette PDL içeriği yok" if emb["not_read"] else "'Contents' başlığı okunamadı")


def _scripts(det: OsDetail, files, pref) -> None:
    from .wincc_scripts import script_kind
    c = Counter()
    for e in files:
        sub = e.rel[len(pref):]
        kind = script_kind(sub)
        name = e.name.lower()
        if kind == "c_action":
            c["c_action_std" if name in STANDARD_PAS else "c_action_custom"] += 1
        elif kind == "c_library":
            if name.endswith(".h"):
                c["header_std" if name in STANDARD_LIB else "header"] += 1
            else:
                c["c_function"] += 1
        elif kind in ("vbs_module", "vbs_action"):
            c[kind] += 1
        elif name.endswith(".vbs"):
            c["vbs_file"] += 1
    det.scripts = {k: c.get(k, 0) for k in ("c_action_std", "c_action_custom", "c_function", "header", "header_std",
                                            "vbs_module", "vbs_action", "vbs_file")}
    det.status["scripts"] = FieldStatus(FOUND, "", "custom = PCS 7 standart ad listesinde olmayan (STANDARD_PAS / STANDARD_LIB); "
                                        "0 = dosya sisteminde tespit edilmedi")


def _options(det: OsDetail, files, pref) -> None:
    low = {e.rel[len(pref):].lower(): e for e in files}
    has = lambda *ps: any(p in low for p in ps)  # noqa: E731
    det.options = {
        "web_navigator": has("webnavigator/projectdata.xml"),
        "opc_ua_config": has("opc/uaserver/opcuaserverwincc.xml"),
        "opc_da_config": has("opc/dataaccess/sopcsrvr.ini"),
        "redundancy_data": has("redundancy/data.cs"),
        "ssm_config": has("ssm/ssm.cfg"),
        "os_project_editor_log": has("ssm/projecteditor.txt"),
        "block_icon_migration": has("wscripts/pcs7blockiconmigration.cfg", "wscripts/pcs7blockiconmigration.txt"),
        # TemplateControl.cfg: konum sabit değil, OS klasörü altında dosya adıyla aranır
        "template_control": any(r.rsplit("/", 1)[-1] == "templatecontrol.cfg" for r in low),
    }
    if det.options["template_control"]:
        det.sources["template_control"] = next(e.rel for r, e in low.items() if r.rsplit("/", 1)[-1] == "templatecontrol.cfg")
    if det.options["block_icon_migration"]:
        det.sources["block_icon_migration"] = next(
            e.rel for r, e in low.items()
            if r in ("wscripts/pcs7blockiconmigration.cfg", "wscripts/pcs7blockiconmigration.txt"))
    if det.options["web_navigator"]:
        det.sources["web_navigator"] = low["webnavigator/projectdata.xml"].rel
    det.faceplates.setdefault("types", {})
    det.faceplates["block_icon_migration"] = det.options["block_icon_migration"]
    det.status["options"] = FieldStatus(PARTIAL, "C", "dosya varlığı; içerik okunmaz (OpcUaServerWinCC.xml her projede var: "
                                        "OPC UA kullanımı kanıtı değil; SSM/Ssm.cfg monitör düzeni için aday, biçim görülmedi)")
    det.status["ssm_resolution"] = FieldStatus(
        NOT_PARSABLE, "B" if det.options["ssm_config"] else "A",
        "OS Project Editor ekran düzeni (SSM/Ssm.cfg) biçimi çözülmedi; paket içeriği almıyor")


def _main_mdf(files, pref, osname: str):
    from .wincc_mdf import is_segment
    cands = [e for e in files if e.rel[len(pref):].count("/") == 0 and e.name.lower().endswith(".mdf")
             and not is_segment(e.rel)]
    exact = [e for e in cands if e.name.lower() == osname.lower() + ".mdf"]
    if exact:
        return exact[0]
    rest = [e for e in cands if not e.name.lower().endswith(("alg.mdf", "tlg.mdf", "rt.mdf"))]
    return max(rest, key=lambda e: e.size) if rest else None


def _side_mdf(files, pref, osname: str, suffix: str):
    for e in files:
        if e.rel[len(pref):].count("/") == 0 and e.name.lower() == f"{osname.lower()}{suffix}.mdf":
            return e
    return None


def _mdf_part(src, det: OsDetail, files, pref, max_mdf: int) -> None:
    from .wincc_conn import parse_mdf_raw as parse_mdf
    main = _main_mdf(files, pref, det.os_project)
    mdf_keys = ("connections", "languages", "time_sync", "picture_tree", "alarm", "archive", "users", "startup", "tags")
    if main is None:
        for k in mdf_keys:
            det.status[k] = FieldStatus(NOT_IN_BACKUP, "A", "OS projesi .mdf yok")
        return
    if main.size > max_mdf:
        for k in mdf_keys:
            det.status[k] = FieldStatus(NOT_PARSABLE, "C", f".mdf {main.size} bayt > sınır")
        return
    try:
        data = src.read_bytes(main.rel)
    except FileNotFoundError:
        for k in mdf_keys:
            det.status[k] = FieldStatus(NOT_PARSABLE, "C", "pakette .mdf içeriği yok")
        return
    for k in mdf_keys:
        det.sources[k] = main.rel
    m = _Mdf(data)
    if not (m.has("MCPTCONNECTION") and m.has("MCPTCHANNELUNIT")):
        for k in mdf_keys:
            det.status[k] = FieldStatus(NOT_PARSABLE, "B", ".mdf tablo zinciri doğrulanamadı")
        return
    # bağlantılar
    try:
        rows, ok = _connections(m)
        if not ok:
            rows, ok = parse_mdf(data)
        for _name, ch in rows if ok else ():
            low = ch.lower()
            kind = ("kanal çözülemedi" if low.startswith(("kanal", "?")) else "named" if low.startswith("named connections") else "tcpip" if low.startswith("tcp/ip") else
                    "industrial_ethernet" if low.startswith("industrial ethernet") else "opc" if low.startswith("opc") else
                    "profibus" if low.startswith("profibus") else "s7_1200_1500" if low.startswith("oms") else
                    "system_info" if low.startswith("system info") else "diğer")
            det.connections[kind] += 1
        unresolved = det.connections.pop("kanal çözülemedi", 0)
        if not ok:
            det.status["connections"] = FieldStatus(NOT_PARSABLE, "B", "MCPTCONNECTION / MCPTCHANNELUNIT okunamadı")
        elif unresolved:
            det.connections["kanal çözülemedi"] = unresolved
            det.status["connections"] = FieldStatus(PARTIAL, "C", f"{unresolved} bağlantının kanal birimi çözülemedi")
        else:
            det.status["connections"] = FieldStatus(FOUND, "", "MCPTCONNECTION + MCPTCHANNELUNIT (kanal birimi adı); "
                                                    "Internal tags sayılmaz; 0 = harici bağlantı yok")
    except Exception as ex:  # noqa: BLE001
        det.status["connections"] = FieldStatus(NOT_PARSABLE, "B", type(ex).__name__)
    # diller
    langs = []
    for fx, _v in m.rows("TXTLANGUAGES"):
        if len(fx) >= 4:
            v = struct.unpack_from("<i", fx, 0)[0]
            if _valid_lcid(v):
                langs.append(_lcid(v))
    det.languages = sorted(set(langs))
    for fx, vals in m.rows("CC_PRJ_OPTIONS"):
        if vals and _s(vals[0]) == "HMIProject.DefaultLanguage" and len(fx) >= 4:
            v = struct.unpack_from("<i", fx, 0)[0]
            det.default_language = _lcid(v) if _valid_lcid(v) else None
    det.status["languages"] = (FieldStatus(FOUND, "", "TXTLanguages LCID") if det.languages else
                               FieldStatus(NOT_PARSABLE, "B", "TXTLanguages okunamadı") if m.has("TXTLANGUAGES") else
                               FieldStatus(NOT_IN_BACKUP, "A", "TXTLanguages tablosu yok"))
    # time sync
    if m.has("TIMESYNCGENERAL"):
        gen = {}
        for _fx, vals in m.rows("TIMESYNCGENERAL"):
            if len(vals) >= 2:
                gen[_s(vals[0]).strip().lower()] = _s(vals[1]).strip().lower()
        dev = Counter()
        for _fx, vals in m.rows("TIMESYNCDEVICES"):
            if len(vals) >= 3:
                t = _s(vals[2]).strip().upper()
                dev[t if t in ("IE", "LAN") else "diğer"] += 1
        det.time_sync = {"configured": True, "active": gen.get("deactivated") not in ("yes", "1", "true"),
                         "devices": dict(dev), "third_party": gen.get("3rdpartysync") in ("yes", "1", "true"),
                         "time_receiving_utility": gen.get("usestimereceivingutility") in ("yes", "1", "true")}
        det.status["time_sync"] = FieldStatus(FOUND, "", "TimeSyncGeneral / TimeSyncDevices (erişim noktası türü IE / LAN); "
                                              "master / slave modu eşlenmedi")
    else:
        det.time_sync = {"configured": False}
        det.status["time_sync"] = FieldStatus(PARTIAL, "C", "TimeSync tabloları yok: editör hiç kaydedilmemiş olabilir "
                                              "(ÇIKARIM); OS PC'de ayrıca teyit")
    # picture tree
    if m.has("TM_HIERARCHIE"):
        nodes: dict[int, int] = {}
        pics = []
        for fx, vals in m.rows("TM_HIERARCHIE"):
            if len(fx) < 12:
                continue
            _seq, obj, parent = struct.unpack_from("<iii", fx, 0)
            nodes[obj] = parent
            n = _s(vals[0]).strip().lower() if vals else ""
            if n.endswith(".pdl"):
                pics.append((obj, n))

        def depth(o: int) -> int:
            d, seen = 0, set()
            while o in nodes and o not in seen and nodes[o] in nodes:
                seen.add(o)
                o = nodes[o]
                d += 1
            return d

        gr = {e.name.lower() for e in _gracs_pdls(files, pref)}
        cust = {n for n in gr if not n.startswith("@")}
        names = {n for _o, n in pics}
        det.picture_tree = {"pictures": len(pics), "in_gracs": sum(1 for n in names if n in gr),
                            "custom_in_tree": len(names & cust), "custom_total": len(cust),
                            "depth": max((depth(o) for o, _n in pics), default=0)}
        det.status["picture_tree"] = FieldStatus(FOUND, "", "TM_Hierarchie (Picture Tree Manager)")
    else:
        det.status["picture_tree"] = FieldStatus(PARTIAL, "C", "TM_Hierarchie yok (client / picture tree kullanılmamış)")
    # Alarm / Tag Logging / kullanıcı
    det.alarm = {k: v for k, v in (("classes", m.count("MSCLASS")), ("types", m.count("MSTYPE")),
                                   ("groups", m.count("MSMSGGROUP")), ("blocks", m.count("MSBLOCK")),
                                   ("messages", m.count("MSMSGS"))) if v is not None}
    det.archive = {k: v for k, v in (("pv_archives", m.count("PDE#ARCHIVES")), ("cycles", m.count("PDE#TIMES")),
                                     ("user_archives", m.count("UA#ARCHIVE")), ("report_jobs", m.count("PRT#JOBS")))
                   if v is not None}
    det.users = {k: v for k, v in (("users_groups", m.count("PW_USER")), ("areas", m.count("PW_AREA")),
                                   ("permissions", m.count("PW_PERM"))) if v is not None}
    for name, fn in (("tags", _tags), ("users_split", _users_split), ("alarm_detail", _alarm_detail),
                     ("text_fill", _text_fill)):
        try:
            fn(m, det)
        except Exception as ex:  # noqa: BLE001 - şema okuma hatası diğer .mdf alanlarını bozmaz
            det.notes.append(f"{name}: okunamadı ({type(ex).__name__})")
    det.options["lifebeat"] = m.has("LBM_INFO")
    det.status["alarm"] = FieldStatus(FOUND if det.alarm else NOT_PARSABLE, "" if det.alarm else "B", "satır sayısı (canlı kayıt)")
    det.status["users"] = FieldStatus(FOUND if det.users else NOT_PARSABLE, "" if det.users else "B",
                                      "PW_USER = kullanıcı + grup kaydı; şifre okunmaz")
    det.status["lifebeat"] = FieldStatus(PARTIAL, "C", "LBM_INFO kaydı var / yok; izlenen cihaz listesi çözülmedi")
    apps = []
    for _fx, vals in m.rows("MCPTSTARTUNIT"):
        if vals:
            exe = _s(vals[0]).strip().lower()
            apps.append(STARTUP_APPS.get(exe, "diğer"))
    det.startup_apps = sorted(set(apps))
    det.status["startup"] = FieldStatus(FOUND if apps else NOT_PARSABLE, "" if apps else "B",
                                        "başlangıç listesindeki bileşenler; etkin / pasif bayrağı ÇIKARIM, yazılmadı")
    # yan .mdf'ler
    _side(src, det, files, pref)
    det.status["archive"] = FieldStatus(FOUND if det.archive else NOT_PARSABLE, "" if det.archive else "B",
                                        "PDE#ARCHIVES / PDE#TIMES / UA#Archive / PRT#JOBS; archive tag = <os>Tlg.mdf 'Archive'")


def _connections(m: _Mdf) -> tuple[list[tuple[str, str]], bool]:
    """Tablo adıyla (sütun sayısından bağımsız): MCPTCHANNELUNIT (int16 @0 = birim kimliği, var[0] = birim adı),
    MCPTCONNECTION (int16 @6 = birim kimliği, var[0] = bağlantı adı). Internal tag kanalı atlanır. Ad yalnız tekilleştirme için."""
    units: dict[int, str] = {}
    for fx, vals in m.rows("MCPTCHANNELUNIT"):
        if len(fx) >= 2 and vals:
            units.setdefault(struct.unpack_from("<h", fx, 0)[0], _s(vals[0]).strip())
    if not units:
        return [], False
    out, seen = [], set()
    for fx, vals in m.rows("MCPTCONNECTION"):
        if len(fx) < 8 or not vals:
            continue
        name = _s(vals[0])
        if not name or name in seen:
            continue
        seen.add(name)
        ch = units.get(struct.unpack_from("<h", fx, 6)[0], "kanal çözülemedi")
        if ch.lower().startswith("internal tag"):
            continue
        out.append((name, ch))
    return out, True


_VALID_MIN = 0.99     # doğrulayıcı: satırların en az bu oranı beklenen kümeye düşmeli, yoksa ofset adayı reddedilir


def _ratio_ok(hits: int, total: int, minimum: float = _VALID_MIN) -> bool:
    return total == 0 or hits >= minimum * total


def _tags(m: _Mdf, det: OsDetail) -> None:
    """MCPTVARIABLEDESC.CONNECTIONID -> MCPTCONNECTION.CHANNELUNITID -> MCPTCHANNELUNIT adı. 'Internal Tag' birimi = iç tag,
    diğer birimler (Named Connections, TCP/IP, OPC, OMS+ ...) = dış tag. Bağlantı kimliği tabloda yoksa 'unresolved'."""
    if not m.has("MCPTVARIABLEDESC"):
        det.status["tags"] = FieldStatus(NOT_IN_BACKUP, "A", "MCPTVARIABLEDESC tablosu yok")
        return
    units: dict[int, str] = {}
    for fx, vals in m.rows("MCPTCHANNELUNIT"):
        if len(fx) >= 2 and vals:
            units.setdefault(struct.unpack_from("<h", fx, 0)[0], _s(vals[0]).strip().lower())
    conn_rows = m.ints("MCPTCONNECTION", ["CONNECTIONID", "CHANNELUNITID"])
    if conn_rows is None:     # eski şema: CONNECTIONID syscolpars'ta yok, sabit alanın başında (silinmiş sütun boşluğu)
        conn_rows = m.ints("MCPTCONNECTION", ["?1", "CHANNELUNITID"])
    rows = None
    conn_kind = {cid: units.get(u) for cid, u in (conn_rows or ())}
    external_ids = {c for c, k in conn_kind.items() if k and not k.startswith("internal tag")}

    def valid(r):
        nz = [c for (c,) in r if c != 0]
        hits = sum(1 for c in nz if c in conn_kind)
        # silinmiş / yeniden kullanılmış sayfalardaki eski satırlar (aynı sabit uzunlukta, gerçek projede %1-2) gürültü: eşik %95;
        # çözülemeyen kimlikler 'unresolved' olarak ayrı yazılır
        return _ratio_ok(hits, len(nz), 0.95) and (hits > 0 or not external_ids)
    if conn_rows is not None:
        rows = m.ints("MCPTVARIABLEDESC", ["CONNECTIONID"], valid)
    if rows is None:
        det.status["tags"] = FieldStatus(NOT_PARSABLE, "B", "MCPTVARIABLEDESC.CONNECTIONID ofseti doğrulanamadı "
                                         "(şema / bağlantı tablosu)")
        return
    internal = external = unresolved = 0
    for (cid,) in rows:
        kind = conn_kind.get(cid)
        if kind is None:
            # eski şemada iç tag'lerin bağlantısı yok (CONNECTIONID = 0, 'Internal Tag' birimi tanımsız)
            if cid == 0:
                internal += 1
            else:
                unresolved += 1
        elif kind.startswith("internal tag"):
            internal += 1
        else:
            external += 1
    det.tags = {"internal": internal, "external": external, "total": internal + external + unresolved}
    if unresolved:
        det.tags["unresolved"] = unresolved
    det.status["tags"] = FieldStatus(FOUND, "", "MCPTVARIABLEDESC.CONNECTIONID -> MCPTCONNECTION -> kanal birimi "
                                     "('Internal Tag' = iç tag); canlı kayıt")


def _users_split(m: _Mdf, det: OsDetail) -> None:
    """PW_USER: GRPID = -1 olan kayıt grup, diğerleri kullanıcı (GRPID bir grubun ID'sini gösterir). Yalnız ID / GRPID okunur;
    NAME dahil hiçbir metin, PASS / PassWordHash asla okunmaz."""
    if not m.has("PW_USER"):
        return

    def valid(r):
        groups = {i for i, g in r if g == -1}
        users = [g for _i, g in r if g != -1]
        return _ratio_ok(sum(1 for g in users if g in groups or g == 0), len(users))
    rows = m.ints("PW_USER", ["ID", "GRPID"], valid)
    if rows is None:
        return
    groups = sum(1 for _i, g in rows if g == -1)
    det.users["groups"] = groups
    det.users["users"] = len(rows) - groups
    # sabit uzunluğu en sık görülenden farklı satırlar (yeniden kullanılmış sayfalardaki eski kayıtlar) dışarıda kalır:
    # toplam kullanıcı + grup ile tutarlı olsun (eski ham sayım bunları da içerebiliyordu)
    det.users["users_groups"] = len(rows)


def _alarm_detail(m: _Mdf, det: OsDetail) -> None:
    """MSMsgs: kullanılan class / type / öncelik sayıları (CLASS ↔ MSClass.NAME numarası doğrulaması)."""
    if not m.has("MSMSGS"):
        return
    cl = m.ints("MSCLASS", ["NAME"])
    class_ids = {c for (c,) in cl} if cl else None
    rows = m.ints("MSMSGS", ["CLASS", "TYPE", "PRIORITY"],
                  (lambda r: _ratio_ok(sum(1 for c, _t, _p in r if c in class_ids), len(r))) if class_ids else None)
    if rows is None:
        return
    by_class, by_prio = Counter(r[0] for r in rows), Counter(r[2] for r in rows)
    det.alarm["messages"] = len(rows)           # ham sayım, farklı uzunluktaki (eski sayfa) satırları da içerebiliyordu
    det.alarm["classes_used"] = len(by_class)
    det.alarm["types_used"] = len({r[1] for r in rows})
    det.alarm["priorities"] = len(by_prio)
    det.alarm_by_class = dict(sorted(by_class.items()))
    det.alarm_priorities = dict(sorted(by_prio.items()))


def _text_fill(m: _Mdf, det: OsDetail) -> None:
    """TXTTABLE L<LCID> sütunları: dolu metin sayısı. TXTLanguages tüm kurulu dilleri listeler (5 projede aynı 5 dil);
    asıl proje dili = metni dolu olanlar. Değişken sütun sırası yalnız colid boşluğu yoksa güvenilir."""
    from .wincc_mdf import _VAR_XTYPE
    cl = m.cols("TXTTABLE")
    if not cl or not m.has("TXTTABLE"):
        return
    var = [c for c in cl if c.xtype in _VAR_XTYPE]
    lang_idx = [(i, c) for i, c in enumerate(var) if re.fullmatch(r"L\d{3,5}", c.name)]
    if not lang_idx:
        return
    last = lang_idx[-1][0]
    if any(var[i + 1].colid != var[i].colid + 1 for i in range(last)):
        return                                     # silinmiş değişken sütun araya girmiş: indeksler kayar
    filled: Counter = Counter()
    total = 0
    for _fx, vals in m.rows("TXTTABLE"):
        total += 1
        for i, c in lang_idx:
            if i < len(vals) and _s(vals[i]).strip("\x00 \t\r\n"):
                filled[c.name] += 1
    if not total:
        return
    det.language_fill = {_lcid(int(c.name[1:])): filled[c.name] for _i, c in lang_idx}
    det.languages_filled = sorted(k for k, v in det.language_fill.items() if v >= 0.5 * total)


def _side(src, det: OsDetail, files, pref) -> None:
    from .wincc_alg import read_alg, read_tlg
    for suffix, fn in (("alg", read_alg), ("tlg", read_tlg)):
        e = _side_mdf(files, pref, det.os_project, suffix)
        if e is None or e.size > MAX_SIDE_MDF:
            continue
        try:
            r = fn(src.read_bytes(e.rel))
        except FileNotFoundError:
            continue
        except Exception as ex:  # noqa: BLE001
            det.notes.append(f"{suffix}.mdf: okunamadı ({type(ex).__name__})")
            continue
        if not r:
            continue
        if suffix == "alg":
            det.alarm_languages = sorted(r.get("languages", {}))
        else:
            det.archive["archive_tags"] = r.get("archive_tags", 0)


def _ph_picture_links(ph) -> int | None:
    from .plant_hierarchy import OBJECT_KINDS
    pic = [k for k, v in OBJECT_KINDS.items() if v == "picture"]
    best = None
    for p in ph if isinstance(ph, (list, tuple)) else [ph]:
        if isinstance(p, dict):                      # analiz özeti (PlantHierarchy.summary()): tekrar okuma yok
            if not p.get("tree_ok"):
                continue
            n = int((p.get("objects") or {}).get("picture", 0))
        elif p is None or not getattr(p, "tree_ok", False):
            continue
        else:
            n = sum(1 for node in p.nodes.values() for o in node.objects if o[0] in pic)
        best = n if best is None else max(best, n)
    return best


def os_project_dir(path: str) -> str:
    """OS klasörünün bulunduğu S7 proje klasörü ('<proje>/wincproj/<OS>' -> '<proje>'); PH eşlemesi için."""
    path = (path or "").strip("/")
    i = path.lower().rfind("/wincproj/")
    return path[:i] if i >= 0 else (path.rsplit("/", 1)[0] if "/" in path else "")


def ph_project_dir(rel: str) -> str:
    """'<proje>/AMObjs/AMDBase.db' -> '<proje>'."""
    low = rel.lower().replace("\\", "/")
    i = low.rfind("/amobjs/")
    return rel.replace("\\", "/")[:i] if i >= 0 else ""


def _ph_part(src, det: OsDetail, path: str, ph, read_ph: bool) -> None:
    if not det.picture_tree:
        return
    if ph is None and read_ph:
        ph = _find_ph(src, path)
    n = _ph_picture_links(ph) if ph is not None else None
    det.picture_tree["ph_picture_links"] = n
    if n is not None:
        det.status["picture_tree_ph"] = FieldStatus(FOUND, "", "PH'deki picture nesnesi sayısı ↔ picture tree picture sayısı "
                                                    "(sayı karşılaştırması; 'uyulmuş' hükmü verilmez)")
    else:
        det.status["picture_tree_ph"] = FieldStatus(NOT_PARSABLE, "C", "PH (AMObjs/AMDBase.db) yok / ağaç doğrulanamadı")


def _find_ph(src, path: str):
    """OS projesinin bulunduğu S7 projesindeki AMObjs/AMDBase.db (wincproj'un üst klasörü)."""
    from .plant_hierarchy import parse_amdbase
    proj = os_project_dir(path)
    want = (proj + "/amobjs/amdbase.db").lower().lstrip("/")
    for e in src.entries:
        if e.rel.lower() == want:
            try:
                return parse_amdbase(src.materialize(e.rel))
            except Exception:  # noqa: BLE001
                return None
    return None
