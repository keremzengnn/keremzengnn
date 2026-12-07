"""WinCC script analizi + opsiyon tespiti: sentetik dosyalar; gerçek müşteri verisi yok."""
from types import SimpleNamespace

from pcs7_analyzer import checks
from pcs7_analyzer.parsers.wincc import detect_options
from pcs7_analyzer.parsers.wincc_scripts import analyze_scripts, decode_text, is_third_party_progid, script_kind
from pcs7_analyzer.unknown import UnknownRecorder

VBS = """' tam satir yorumu: CreateObject("Evil.Comment")
Declare Function GetTick Lib "kernel32" () As Long
Set fso = CreateObject("Scripting.FileSystemObject")
Set o = CreateObject("Acme.Gateway.2")
Set cn = CreateObject("ADODB.Connection")
Set sh = CreateObject("WScript.Shell")
x = HMIRuntime.Tags("A").Read
y = HMIRuntime.Screens("B").Name
"""
C = '#pragma code("my.dll")\nvoid f(){ system("x"); fopen("a","r"); }\n'


def _src(files: dict[str, bytes]):
    ents = [SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d), mtime=0.0) for r, d in files.items()]
    return SimpleNamespace(entries=ents, read_bytes=lambda rel: files[rel])


def test_script_kind():
    assert script_kind("ScriptLib/a.bmo") == "vbs_module"
    assert script_kind("scriptact/a.bac") == "vbs_action"
    assert script_kind("PC1/PAS/a.pas") == "c_action"
    assert script_kind("Library/x.fct") == "c_library" and script_kind("Library/x.h") == "c_library"
    assert script_kind("GraCS/a.pdl") is None and script_kind("ScriptLib/sub/a.bmo") is None


def test_decode_text_encodings():
    assert decode_text("abc".encode("utf-16")) == "abc"
    assert decode_text("abc".encode("utf-16-le")) == "abc"
    assert decode_text("é".encode("latin1")) == "é"
    assert decode_text(b"MZ\x00\x01\x02\x03" * 50) is None


def test_analyze_scripts_patterns_and_progids():
    files = {"OS1/ScriptLib/m.bmo": VBS.encode("latin1"), "OS1/PC1/PAS/a.pas": C.encode("latin1"),
             "OS1/ScriptAct/b.bac": VBS.encode("utf-16"), "OS1/GraCS/a.pdl": b"x"}
    unk = UnknownRecorder()
    s = _src(files)
    si = analyze_scripts(s.entries, "OS1", s.read_bytes, "OS1", unk)
    assert si.files == {"vbs_module": 1, "vbs_action": 1, "c_action": 1}
    assert si.count("dll_api") == 2 + 1        # 2 VBS Declare + 1 #pragma code
    assert si.count("adodb_sql") == 2 and si.count("shell") == 2 + 1   # WScript.Shell x2, system(
    assert si.count("filesystem") == 2 + 1     # FileSystemObject x2, fopen
    assert si.count("hmi_tags") == 2 and si.count("hmi_screens") == 2
    assert si.progids_3rd == ["Acme.Gateway.2"]          # yorum satırı sayılmadı, Microsoft ön ekleri 3rd party değil
    assert "Evil.Comment" not in si.progids
    assert si.hits["dll_api"].files[0] in ("m.bmo", "a.pas", "b.bac")
    assert si.has_risk and si.has_direct_risk and len(unk) == 0
    assert "Acme" not in " ".join(x for x in si.risk_labels() if "ProgID" not in x)


def test_analyze_scripts_unreadable_and_none():
    files = {"OS1/ScriptLib/bin.bmo": b"\x00\x01\x02\x03" * 100 + b"\x00", "OS1/ScriptLib/big.bmo": b"x"}
    s = _src(files)
    s.entries[1].size = 3 * 1024 * 1024
    unk = UnknownRecorder()
    si = analyze_scripts(s.entries, "OS1", s.read_bytes, "OS1", unk)
    assert si.n_files == 2 and si.n_read == 0 and len(unk) == 2 and not si.has_risk
    assert analyze_scripts(_src({"OS1/GraCS/a.pdl": b"x"}).entries, "OS1", None, "OS1") is None


def test_third_party_progid_prefixes():
    assert not is_third_party_progid("Scripting.Dictionary") and not is_third_party_progid("Excel.Application")
    assert is_third_party_progid("Vendor.Thing")


def _os(name, si):
    info = SimpleNamespace(name=name, path=name, is_library=False)
    return SimpleNamespace(info=info, role="server", in_es=True, script_info=si)


def test_check_script_risk_direct_and_progid_only():
    s = _src({"OS1/ScriptLib/m.bmo": VBS.encode("latin1"),
              "OS2/ScriptLib/m.bmo": b'Set o = CreateObject("Acme.Gateway")\n'})
    c = checks.get_check("WINCC_SCRIPT_RISK")
    an = SimpleNamespace(os_projects=[_os(n, analyze_scripts(s.entries, n, s.read_bytes, n)) for n in ("OS1", "OS2")])
    f = c.func(c, an)
    assert [x.scope for x in f] == ["OS1", "OS2"]
    assert f[0].verified and not f[1].verified and f[1].confirm_action
    assert checks.action_for("WINCC_SCRIPT_RISK")[1] == "Siemens"
    assert "CreateObject(" not in f[0].detail                       # script içeriği raporda yok
    assert c.func(c, SimpleNamespace(os_projects=[_os("X", None)])) == []


def test_detect_options():
    files = {"OS1/WebNavigator/a.html": b"", "OS1/DataMonitor/x": b"", "OS1/User Archive/u.dat": b"",
             "OS1/Report/PRT_1.rpl": b"", "OS1/Report/l.RP1": b"", "OS1/Web/index.html": b"",
             "OS1/Lifebeat/x.txt": b"", "OS1/Horn.wav": b"", "OS1/GraCS/a.pdl": b"", "OS2/DataMonitor/q": b""}
    ops = detect_options(_src(files).entries, "OS1")
    assert [o.name for o in ops] == ["Web Navigator", "DataMonitor", "User Archive", "Reports", "Lifebeat", "Horn"]
    rep = next(o for o in ops if o.name == "Reports")
    assert rep.count == 2 and rep.label == "Reports (2)"
    assert detect_options(_src({"OS1/Web/index.html": b""}).entries, "OS1") == []     # genel Web klasörü zayıf kanıt


def test_collect_needs_library_sources_and_pdl_heads(tmp_path):
    from pcs7_analyzer.collect import needed
    from pcs7_analyzer.probes import pick_pdl_samples
    assert needed("P/wincproj/O/Library/x.fct", 1000) and needed("P/wincproj/O/Library/x.h", 1000)
    assert not needed("P/wincproj/O/Library/x.h", 3_000_000)
    ents = _src({f"P/wincproj/O/GraCS/{n}.pdl": b"x" for n in ("b", "@s", "a", "c", "d")}).entries
    assert [e.name for e in pick_pdl_samples(ents)] == ["a.pdl", "b.pdl", "c.pdl"]


def test_binary_script_message_and_probe():
    from pcs7_analyzer.probes import wincc_deep_probe
    blob = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00\x81\x82\x83\x84" * 40
    files = {"OS1/wincproj/P/ScriptLib/a.bmo": blob}
    src = _src(files)
    src.read_head = lambda rel, n: files[rel][:n]
    unk = UnknownRecorder()
    info = analyze_scripts(src.entries, "OS1/wincproj/P", src.read_bytes, "OS1", unk)
    assert info.n_binary == 1 and info.binary_bytes == len(blob)
    assert all("?" not in e.reason for e in unk.entries) and any("ikili biçim); içerik" in e.reason for e in unk.entries)
    out = "\n".join(wincc_deep_probe(src))
    assert "ikili: 1" in out and "D0CF11E0A1B11AE1" in out and "OLE imzası (D0CF11E0): var" in out
