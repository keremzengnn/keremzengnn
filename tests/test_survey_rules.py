"""Ekip anketi kuralları: COMM_HIDDEN (PUT/GET ↔ NetPro), proje standart sınıfı (PROJ_STANDARD), gerekli setup / add-on listesi,
mevcut mimari özeti, doküman sayfa numaraları (sentetik; müşteri verisi yok)."""
from collections import Counter
from types import SimpleNamespace as NS

from pcs7_analyzer import analyze as A
from pcs7_analyzer import report
from pcs7_analyzer.checks import ACTIONS, NotChecked, get_check
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import Confidence, Severity


def run(cid, an):
    c = get_check(cid)
    return c.func(c, an)


def folder(label="AS01", project="P1", sfb=None, names=None, **kw):
    d = dict(as_label=label, info=NS(project=project, path=f"{project}/ombstx/offline/0001", dbf=f"{project}/ombstx/offline/0001/SUBBLK.DBF"),
             counts={"FB": 10}, features=[], libraries={}, sfb_instances=sfb or {}, fb_by_name=names or {}, fb_instances={},
             standard_blocks=[], mapping_confidence="high", custom_blocks=[], protected=[], unknown_authors=[],
             unused_library_fbs=[], block_names=[])
    d.update(kw)
    return NS(**d)


def conn(station, project="P1", partner=""):
    return NS(project=project, station=station, partner_station=partner)


def an_(folders, netpro="none", station="AS01", **kw):
    bm = NS(for_folder=lambda p: NS(station_name=station) if station else None)
    if netpro == "none":
        np = None
    else:
        np = NS(connections=netpro, per_station_counts={"X": {"project": "P1"}}, consistent=True)
    d = dict(as_folders=folders, netpro=np, blockmap=bm, installed_software=None, stations=[], os_projects=[],
             global_features=[], required_setups=[], project_class=None)
    d.update(kw)
    return NS(**d)


# ---------------------------------------------------------------- COMM_HIDDEN

def test_comm_hidden_registered_with_action():
    assert get_check("COMM_HIDDEN").severity is Severity.HIGH and get_check("PROJ_STANDARD")
    act, who = ACTIONS["COMM_HIDDEN"]
    assert "Karşı CPU" in act and who == "Siemens + Müşteri"


def test_comm_hidden_no_connection_is_verified_finding():
    fs = run("COMM_HIDDEN", an_([folder(sfb={14: 2})], netpro=[conn("AS09")]))
    assert len(fs) == 1 and fs[0].confidence == Confidence.HIGH and fs[0].severity is Severity.HIGH
    assert "NetPro'da bu station (AS01) için bağlantı yok" in fs[0].detail and "GET (SFB14" in fs[0].detail


def test_comm_hidden_connection_present_or_no_blocks():
    assert run("COMM_HIDDEN", an_([folder(sfb={15: 1})], netpro=[conn("AS01")])) == []
    assert run("COMM_HIDDEN", an_([folder(sfb={15: 1})], netpro=[conn("AS09", partner="AS01")])) == []
    assert run("COMM_HIDDEN", an_([folder()], netpro=[])) == []
    assert run("COMM_HIDDEN", an_([folder(sfb={3: 4})], netpro=[])) == []          # SFB 3 haberleşme değil


def test_comm_hidden_by_name_and_standard_block():
    fs = run("COMM_HIDDEN", an_([folder(names={"BSEND": 63}, standard_blocks=["FB64 URCV"])], netpro=[conn("AS09")]))
    assert len(fs) == 1 and "BSEND (FB63" in fs[0].detail and "URCV (FB64, isimden)" in fs[0].detail


def test_comm_hidden_netpro_unread_is_low_with_confirm():
    fs = run("COMM_HIDDEN", an_([folder(sfb={12: 1})], netpro="none"))
    assert len(fs) == 1 and fs[0].confidence == Confidence.LOW and not fs[0].verified
    assert "müşteriyle teyit et" in fs[0].confirm_action and "okunamadı" in fs[0].detail


def test_comm_hidden_unattributable_station():
    # station bilinmiyor + projede bağlantı var -> hüküm yok; bağlantı da yoksa LOW
    assert run("COMM_HIDDEN", an_([folder(sfb={14: 1})], netpro=[conn("AS09")], station="")) == []
    fs = run("COMM_HIDDEN", an_([folder(sfb={14: 1})], netpro=[], station=""))
    assert len(fs) == 1 and fs[0].confidence == Confidence.LOW


def test_comm_hidden_low_when_mapping_heuristic():
    f = folder(sfb={14: 1}, mapping_confidence="low")
    fs = run("COMM_HIDDEN", an_([f], netpro=[conn("AS09")]))
    assert len(fs) == 1 and fs[0].confidence == Confidence.LOW and fs[0].severity is Severity.MEDIUM


# ---------------------------------------------------------------- proje sınıfı

_CB_NR = iter(range(1000, 100000))


def cb(author="BM", category="Custom"):
    return NS(kind="FB", number=next(_CB_NR), author=author, category=category, name="X")


def test_project_class_standard():
    an = an_([folder(libraries={"APL": {"AdvLib91": 40}})])
    A._analyze_project_class(an)
    assert an.project_class.label == "Standart" and an.project_class.reasons == []
    assert run("PROJ_STANDARD", an) == []


def test_project_class_nonstandard_reasons_and_thresholds():
    f = folder(custom_blocks=[cb() for _ in range(3)], counts={"FB": 10}, features=["Modbus TCP / Siemens add-on"])
    an = an_([f])
    A._analyze_project_class(an)
    pc = an.project_class
    assert pc.label == "Standart dışı"
    txt = "; ".join(pc.reasons)
    assert "Siemens dışı / tanınmayan author'lu FB: 3" in txt and "add-on library: Modbus" in txt
    assert "custom FB 3 / 10 (%30)" in txt and ">%20 veya >25" in txt          # sayı raporda gösterilir
    assert pc.metrics["custom_fb"] == 3 and pc.metrics["total_fb"] == 10 and pc.metrics["confirmed"]
    fs = run("PROJ_STANDARD", an)
    assert len(fs) == 1 and fs[0].severity is Severity.MEDIUM and fs[0].confidence == Confidence.HIGH


def test_project_class_protected_label_not_unknown_author():
    """b.protected = Siemens dışı şifreli block'lar (integratör dahil): 'tanınmayan author' denmez."""
    an = an_([folder(custom_blocks=[cb()], protected=["FB900", "FB901"], counts={"FB": 100})])
    A._analyze_project_class(an)
    txt = "; ".join(an.project_class.reasons)
    assert "know-how protected, Siemens dışı author'lu block: 2" in txt and "tanınmayan author'lu block" not in txt


def test_blk_custom_no_instance_count_without_dbt():
    """SUBBLK.DBT yoksa instance sayısı bilinmiyor: '[0 inst.]' yazılmaz (DBT varsa yazılır)."""
    x = NS(number=900, name="MOTOR", lang="1", instances=0, category="Custom", author="BM")
    no_memo = run("BLK_CUSTOM", an_([folder(custom_blocks=[x], memo_available=False)]))
    assert "FB900 MOTOR STL" in no_memo[0].detail and "inst." not in no_memo[0].detail
    memo = run("BLK_CUSTOM", an_([folder(custom_blocks=[x], memo_available=True)]))
    assert "[0 inst.]" in memo[0].detail


def test_project_class_count_threshold_and_ratio_boundary():
    big = folder(custom_blocks=[cb() for _ in range(26)], counts={"FB": 1000})
    an = an_([big])
    A._analyze_project_class(an)
    assert any("custom FB 26 / 1000" in r for r in an.project_class.reasons)
    edge = folder(custom_blocks=[], counts={"FB": 10})
    an2 = an_([edge])
    A._analyze_project_class(an2)
    assert an2.project_class.label == "Standart"


def test_project_class_only_unconfirmed_reasons_goes_to_confirm():
    f = folder(protected=["FB909"], custom_blocks=[cb("XYZ", "Tanınmayan author")], counts={"FB": 400})
    an = an_([f])
    A._analyze_project_class(an)
    assert an.project_class.label == "Standart dışı" and not an.project_class.metrics["confirmed"]
    fs = run("PROJ_STANDARD", an)
    assert fs[0].confidence == Confidence.LOW and not fs[0].verified
    assert report.project_line(an) == "**Proje:** Standart dışı."      # sınıf teklif / Ek ile aynı, doğrulanmamış neden yazılmaz


def test_project_class_integrator_motor_is_not_standard_library():
    own = NS(kind="FB", number=900, author="BM", category="Custom", name="MOTOR")
    an = an_([folder(custom_blocks=[own], block_names=["MOTOR"], counts={"FB": 100})])
    A._analyze_project_class(an)
    assert not any("Standard Library" in r for r in an.project_class.reasons)
    an2 = an_([folder(block_names=["MOTOR"])])               # Siemens Standard Library block'u (custom değil)
    A._analyze_project_class(an2)
    assert any("Standard Library" in r for r in an2.project_class.reasons)


def test_project_class_legacy_library_and_no_data():
    f = folder(libraries={"PCS 7 Library V7.1": {"COMM71": 3}}, features=["PCS 7 Lib V7.1"])
    an = an_([f])
    A._analyze_project_class(an)
    assert "eski library: PCS 7 Library V7.1" in "; ".join(an.project_class.reasons)
    empty = an_([])
    A._analyze_project_class(empty)
    assert empty.project_class is None
    try:
        run("PROJ_STANDARD", empty)
        assert False
    except NotChecked:
        pass


def test_project_line_text():
    an = an_([folder(custom_blocks=[cb() for _ in range(30)])])
    A._analyze_project_class(an)
    assert report.project_line(an).startswith("**Proje:** Standart dışı (")
    ok = an_([folder()])
    A._analyze_project_class(ok)
    assert report.project_line(ok) == "**Proje:** Standart."


# ---------------------------------------------------------------- gerekli setup / add-on

def sw(*items):
    return NS(items=[NS(name=n, category=c, label=v) for n, c, v in items], source_file="installedsft.csv")


def test_required_setups_from_authors_features_and_installed():
    f1 = folder("AS01", libraries={"APL": {"AdvLib91": 5}, "PCS 7 Industry Library": {"AdvLibIL": 2}},
                features=["APL", "SFC", "Modbus TCP / Siemens add-on"], unknown_authors=["ZZ9"])
    f1.libraries["custom"] = {"ZZ9": 4}
    an = an_([f1], stations=[NS(name="AS01", source="x.cfg", pdm_used=True)],
             installed_software=sw(("SIMATIC PCS 7 Advanced Process Library", "apl", "V10.0 SP1"),
                                   ("SIMATIC Safety Matrix", "other", "V8.2")))
    A._analyze_required_setups(an)
    by = {r.name: r for r in an.required_setups}
    assert by["Advanced Process Library (APL)"].installed == "Evet (V10.0 SP1)"
    assert "AdvLib* author'lu block'lar (AS01)" in by["Advanced Process Library (APL)"].reason
    assert by["SFC"].installed == "Listede yok"
    assert by["PCS 7 Industry Library"].installed == "Listede yok"
    assert by["Modbus TCP (Siemens add-on)"].reason.startswith("SIEMENS author")
    assert "SIMATIC PDM" in by and by["SIMATIC PDM"].reason.startswith("HW Config")
    assert by["Safety Matrix"].installed.startswith("Evet") and "Safety Matrix" in an.global_features
    unk = by["Tanınmayan add-on: ZZ9"]
    assert "4 block" in unk.reason and unk.installed == "-" and unk.confidence == Confidence.LOW.value
    assert "Basis Library" not in by and "Logic Matrix" not in by


def test_required_setups_without_installed_list_and_safety_matrix_not_guessed():
    an = an_([folder(libraries={"APL": {"AdvLib91": 5}})])
    A._analyze_required_setups(an)
    assert [r.installed for r in an.required_setups] == ["Installed Software verilmedi"]
    assert "Safety Matrix" not in an.global_features          # block izinden Safety Matrix tespiti yok (yalnız Installed Software)


def test_required_setup_rows_and_architecture():
    an = an_([folder(libraries={"APL": {"AdvLib91": 5}})],
             stations=[NS(name="AS01", project="P1", cpus=[("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H")], inventory=Counter(), h_sync=0,
                          pdm_used=False),
                       NS(name="AS02", project="P1", cpus=[("6ES7 416-3ES07-0AB0", "V7.0", "CPU 416-3")], inventory=Counter(), h_sync=0,
                          pdm_used=None)],
             os_projects=[NS(role="server", in_es=True, opc=[]), NS(role="standby", in_es=True, opc=[]),
                          NS(role="client", in_es=True, opc=[]), NS(role="client", in_es=True, opc=[]),
                          NS(role="es", in_es=True, opc=[])],
             net_structure=None)
    A._analyze_required_setups(an)
    rows = report.required_setup_rows(an)
    assert rows[0][0] == "Advanced Process Library (APL)" and len(rows[0]) == len(report.SETUP_HEADERS) == 3
    assert rows[0][1] == "V9.1"                                   # mevcut sürüm: block author'ından
    items = report.architecture_items(an)
    assert len(items) <= report.ARCH_MAX
    txt = " ".join(items)
    assert "2 station (H: 1, H olmayan: 1)" in txt
    assert "İstasyonlar:** ES 1 · Server 1 (redundant) · Standby 1 · Client 2." in txt
    assert "Opsiyon / add-on:** 1 kullanılıyor" in txt


# ---------------------------------------------------------------- doküman sayfası

def test_finding_source_has_page_number():
    from pcs7_analyzer.checks import _f
    srcs = _f(get_check("LIB_SFC"), "x").sources
    assert any("9.5" in s and ", s. " in s for s in srcs)


# ---------------------------------------------------------------- uçtan uca (demo)

def test_demo_end_to_end(tmp_path):
    from pcs7_analyzer.excel_report import SHEETS, build_workbook
    root = build_demo_project(tmp_path)
    an = A.analyze(root, released_csv=tmp_path / "released_demo.csv")
    assert an.project_class is not None and an.project_class.label == "Standart dışı"
    assert an.required_setups
    full = report.render_markdown(an, report.build_document(an, full=True))
    word = report.build_document(an, full=False)
    assert "## Kullanılan opsiyon / add-on" in full and "Mevcut mimari" in full and "**Proje:** Standart dışı" in full
    assert any(getattr(b, "text", "") == "Mevcut mimari" for b in word)
    assert any(getattr(b, "headers", None) == report.SETUP_HEADERS for b in report.build_document(an, full=True))
    assert not any(getattr(b, "headers", None) == report.SETUP_HEADERS for b in word)      # Word kısa: setup detayı yok
    tables = [b.caption for b in word if getattr(b, "caption", "").startswith("Tablo ")]
    assert [c.split(":")[0] for c in tables] == [f"Tablo {i}" for i in range(1, len(tables) + 1)]
    arch = next(b for b in word if getattr(b, "items", None) and any("**AS:**" in i for i in b.items))
    assert len(arch.items) <= report.ARCH_MAX
    assert "Setup_Addon" in SHEETS and "Setup_Addon" in [s["name"] for s in build_workbook(an).sheets]
    assert "COMM_HIDDEN" in {f.check_id for f in an.findings}      # demo: GET var, NetPro yok -> teyit
