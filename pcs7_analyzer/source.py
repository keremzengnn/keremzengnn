"""
Girdi kaynağı: proje klasörü veya doğrudan backup .zip'i (açmadan).

Tüm analiz bir dosya indeksi (Entry listesi) üzerinden çalışır; sadece içeriği okunması gereken
dosyalar (DBF/DBT, cfg, s7h, mcp …) `materialize()` ile gerçek path'e çevrilir. Zip'te bu dosyalar
tam path'leri korunarak temp klasöre çıkarılır (düzleşme yok). Kaynağa asla yazılmaz.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


def long_path(p: Path) -> Path:
    """Windows'ta 260 karakter (MAX_PATH) sınırını aşan path'ler için \\\\?\\ önekli mutlak path."""
    if os.name != "nt":
        return Path(p)
    s = str(Path(p).absolute())
    if s.startswith("\\\\?\\"):
        return Path(s)
    if s.startswith("\\\\"):                       # UNC: \\server\share -> \\?\UNC\server\share
        return Path("\\\\?\\UNC\\" + s[2:])
    return Path("\\\\?\\" + s)


@dataclass(frozen=True)
class Entry:
    rel: str        # kaynağa göre relatif, '/' ayraçlı, orijinal harf büyüklüğüyle
    size: int
    mtime: float

    @property
    def name(self) -> str:
        return self.rel.rsplit("/", 1)[-1]

    @property
    def parent(self) -> str:
        return self.rel.rsplit("/", 1)[0] if "/" in self.rel else ""


class Source:
    label: str
    entries: list[Entry]
    warnings: list[str]

    def materialize(self, rel: str) -> Path:
        raise NotImplementedError

    def read_head(self, rel: str, n: int) -> bytes:
        raise NotImplementedError

    def materialize_with_memo(self, rel: str) -> Path:
        """
        DBF'yi aç ve aynı adlı memo dosyasını (.DBT / .FPT, harf büyüklüğüne duyarsız) aynı klasöre çıkar;
        dbfread'in memo'yu bulacağı DBF path'ini döndür. Memo yoksa (veya pakette içeriği yoksa) sadece DBF.
        Memo akışla kopyalanır (materialize), belleğe alınmaz. Klasör ve zip kaynağında sonuç aynıdır.
        """
        p = self.materialize(rel)
        idx = getattr(self, "_lc_index", None)
        if idx is None:
            idx = {e.rel.lower(): e.rel for e in self.entries}
            self._lc_index = idx
        stem = rel.rsplit(".", 1)[0] if "." in rel.rsplit("/", 1)[-1] else rel
        for ext in (".fpt", ".dbt"):
            mrel = idx.get((stem + ext).lower())
            if mrel is None:
                continue
            try:
                self.materialize(mrel)
            except (OSError, KeyError):
                continue
            break
        return p

    def read_bytes(self, rel: str) -> bytes:
        return self.materialize(rel).read_bytes()

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FolderSource(Source):
    def __init__(self, root: Path, progress=None):
        self.root = Path(root).resolve()
        self.label = str(self.root)
        self._walk_root = long_path(self.root)
        self.warnings = []
        self.entries = []
        n = 0
        for dirpath, dirnames, filenames in os.walk(self._walk_root, onerror=self._onerror):
            dirnames.sort()
            d = Path(dirpath)
            for fn in sorted(filenames):
                p = d / fn
                try:
                    st = p.stat()
                except OSError as e:
                    self.warnings.append(f"Okunamadı: {p} ({e.strerror})")
                    continue
                self.entries.append(Entry(p.relative_to(self._walk_root).as_posix(), st.st_size, st.st_mtime))
                n += 1
                if progress and n % 20000 == 0:
                    progress(f"{n} dosya indekslendi")

    def _onerror(self, err: OSError) -> None:
        self.warnings.append(f"Okunamadı: {err.filename} ({err.strerror})")

    def materialize(self, rel: str) -> Path:
        p = self.root / PurePosixPath(rel)
        return long_path(p) if len(str(p)) >= 240 else p

    def read_head(self, rel: str, n: int) -> bytes:
        with open(self.materialize(rel), "rb") as f:
            return f.read(n)


class BadArchive(zipfile.BadZipFile):
    """Bozuk veya okunamayan .zip girdisi (mesaj Türkçe, kullanıcıya gösterilir).
    BadZipFile alt sınıfı: iç içe zip'lerdeki mevcut `except BadZipFile` uyarı akışı aynen çalışır."""


class ZipSource(Source):
    def __init__(self, zip_path: Path, progress=None, temp_dir: Path | None = None):
        self.path = Path(zip_path).resolve()
        self.label = str(self.path)
        self.warnings = []
        try:
            self.zf = zipfile.ZipFile(self.path)
        except (zipfile.BadZipFile, OSError) as ex:
            raise BadArchive(f"Zip dosyası açılamadı (bozuk veya okunamıyor): {self.path} ({type(ex).__name__}: {ex})") from ex
        self._tmp = Path(tempfile.mkdtemp(prefix="pcs7an_", dir=temp_dir))
        self._info: dict[str, zipfile.ZipInfo] = {}
        self.entries = []
        seen = set()
        for zi in self.zf.infolist():
            if zi.is_dir():
                continue
            rel = zi.filename.replace("\\", "/").lstrip("/")
            if rel in seen:
                self.warnings.append(f"Zip'te aynı path iki kez var (üstteki kullanıldı): {rel}")
                continue
            seen.add(rel)
            try:
                mtime = time.mktime(zi.date_time + (0, 0, -1))
            except (OverflowError, ValueError):
                mtime = 0.0
            self._info[rel] = zi
            self.entries.append(Entry(rel, zi.file_size, mtime))
        self.entries.sort(key=lambda e: e.rel)
        if progress:
            progress(f"Zip indekslendi: {len(self.entries)} dosya")

    def materialize(self, rel: str) -> Path:
        out = self._tmp / PurePosixPath(rel)
        if len(str(out)) >= 240:
            out = long_path(out)
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            # Önce .part'a yaz: bozuk / şifreli üye yarım dosya bırakmasın (sonraki çağrı onu geçerli sanmasın)
            part = out.with_name(out.name + ".part")
            try:
                with self.zf.open(self._info[rel]) as src, open(part, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError) as ex:
                part.unlink(missing_ok=True)
                raise OSError(f"zip üyesi okunamadı (bozuk / şifreli / desteklenmeyen sıkıştırma): {rel} "
                              f"({type(ex).__name__}: {ex})") from ex
            except BaseException:
                part.unlink(missing_ok=True)
                raise
            os.replace(part, out)
            m = self._entry_mtime(rel)
            if m:
                os.utime(out, (m, m))
        return out

    def _entry_mtime(self, rel: str) -> float:
        dt = self._info[rel].date_time
        try:
            return time.mktime(dt + (0, 0, -1))
        except (OverflowError, ValueError):
            return 0.0

    def read_head(self, rel: str, n: int) -> bytes:
        try:
            with self.zf.open(self._info[rel]) as f:
                return f.read(n)
        except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError) as ex:
            raise OSError(f"zip üyesi okunamadı (bozuk / şifreli / desteklenmeyen sıkıştırma): {rel} "
                          f"({type(ex).__name__}: {ex})") from ex

    def close(self) -> None:
        self.zf.close()
        shutil.rmtree(self._tmp, ignore_errors=True)


NESTED_SEP = "!/"


class PackageSource(ZipSource):
    """
    `--collect` ile üretilmiş paket: dosya listesi manifest'ten (orijinal path, boyut, tarih); içeriği sadece
    pakete alınmış dosyalar için okunabilir. Analiz orijinal backup'la aynı dosya listesini görür.
    """

    def __init__(self, zip_path: Path, progress=None, temp_dir: Path | None = None):
        super().__init__(zip_path, progress, temp_dir)
        from .collect import MANIFEST, read_manifest
        bad: list[str] = []
        orig, rows = read_manifest(self.zf.read(MANIFEST), bad)
        if bad:
            self.warnings.append(f"Paket manifest'inde {len(bad)} satır okunamadı (atlandı), ilk: {bad[0]}")
        self.original_label = orig
        self.entries = sorted((Entry(r, size, mtime) for r, size, mtime, _ in rows), key=lambda e: e.rel)
        self._included = {r for r, _, _, inc in rows if inc and r in self._info}
        # custom PDL özeti (collect: _pcs7_pdl_info.csv): {rel: (kind, PdlInfo | None)}; os_detail PDL içeriği yerine bunu kullanır
        self.pdl_infos: dict = {}
        try:
            from .parsers.os_detail import PDL_INFO_FILE, PDL_INFO_HEADER, pdl_info_from_row
            if PDL_INFO_FILE in self._info:
                import csv as _csv
                import io as _io
                rd = _csv.reader(_io.StringIO(self.zf.read(PDL_INFO_FILE).decode("utf-8", "replace")))
                head = next(rd, None)
                if head and head[0] == PDL_INFO_HEADER:
                    next(rd, None)
                    for r in rd:
                        x = pdl_info_from_row(r)
                        if x:
                            self.pdl_infos[x[0]] = (x[1], x[2])
        except Exception as ex:  # noqa: BLE001 - özet okunamazsa os_detail eski davranışa (kırpılmış PDL / liste) döner
            self.warnings.append(f"Paket PDL özeti okunamadı ({type(ex).__name__})")
        if progress:      # rapora uyarı olarak yazılmaz: orijinal yol kullanıcı adı / müşteri klasörü içerir (yalnız log)
            progress(f"Paket: {len(self.entries)} dosya ({len(self._included)} içerikli); büyük dosyaların sadece "
                     "adı / boyutu / tarihi var")

    def materialize(self, rel: str) -> Path:
        if rel not in self._included:
            raise FileNotFoundError(f"pakette içerik yok (sadece listede): {rel}")
        return super().materialize(rel)

    def read_head(self, rel: str, n: int) -> bytes:
        if rel not in self._included:
            raise FileNotFoundError(f"pakette içerik yok (sadece listede): {rel}")
        return super().read_head(rel, n)


class NestedSource(Source):
    """
    Temel kaynağın içindeki .zip'leri de açar (1 seviye). İç arşivin dosyaları
    '<arşiv yolu>!/<iç yol>' olarak indekse eklenir; böylece farklı backup'lar path'leriyle ayrı kalır.
    """

    def __init__(self, base: Source, progress=None):
        self.base = base
        self.label = base.label
        self.warnings = list(base.warnings)
        self.subs: dict[str, ZipSource] = {}
        self.expanded: list[str] = []
        entries = list(base.entries)
        for e in base.entries:
            if not e.rel.lower().endswith(".zip"):
                continue
            try:
                zs = ZipSource(base.materialize(e.rel))
            except (zipfile.BadZipFile, OSError, RuntimeError) as ex:
                self.warnings.append(f"İç arşiv açılamadı: {e.rel} ({ex})")
                continue
            self.subs[e.rel] = zs
            self.expanded.append(e.rel)
            entries += [Entry(f"{e.rel}{NESTED_SEP}{x.rel}", x.size, x.mtime) for x in zs.entries]
            self.warnings += [f"{e.rel}: {w}" for w in zs.warnings]
            if progress:
                progress(f"İç arşiv açıldı: {e.rel} ({len(zs.entries)} dosya)")
        self.entries = sorted(entries, key=lambda x: x.rel)

    def _route(self, rel: str):
        if NESTED_SEP in rel:
            outer, inner = rel.split(NESTED_SEP, 1)
            if outer in self.subs:
                return self.subs[outer], inner
        return self.base, rel

    def materialize(self, rel: str) -> Path:
        src, r = self._route(rel)
        return src.materialize(r)

    def read_head(self, rel: str, n: int) -> bytes:
        src, r = self._route(rel)
        return src.read_head(r, n)

    def close(self) -> None:
        for s in self.subs.values():
            s.close()
        self.base.close()


def open_source(path: Path, progress=None, nested: bool = True) -> Source:
    path = Path(path)
    base: Source | None = None
    if path.is_dir():
        base = FolderSource(path, progress)
    elif path.is_file() and path.suffix.lower() == ".zip" and not zipfile.is_zipfile(path):
        raise BadArchive(f"Zip dosyası açılamadı (bozuk veya zip değil): {path}")
    elif path.is_file() and zipfile.is_zipfile(path):
        from .collect import MANIFEST
        try:
            with zipfile.ZipFile(path) as zf:
                is_package = MANIFEST in zf.NameToInfo
        except (zipfile.BadZipFile, OSError) as ex:
            raise BadArchive(f"Zip dosyası açılamadı (bozuk veya okunamıyor): {path} ({type(ex).__name__}: {ex})") from ex
        if is_package:
            try:
                return PackageSource(path, progress)
            except Exception as ex:  # noqa: BLE001 - bozuk manifest: normal zip olarak oku (çökme yok)
                base = ZipSource(path, progress)
                base.warnings.append(f"Paket manifest'i okunamadı ({type(ex).__name__}: {ex}): "
                                     "zip normal backup olarak okunuyor (büyük dosyalar pakette yok)")
        else:
            base = ZipSource(path, progress)
    if base is not None:
        if nested and any(e.rel.lower().endswith(".zip") for e in base.entries):
            return NestedSource(base, progress)
        return base
    if path.suffix.lower() in (".7z", ".rar"):
        raise ValueError(f"{path.suffix} desteklenmiyor: önce klasöre açın (path yapısını koruyarak) veya .zip verin")
    raise ValueError(f"Klasör veya .zip değil: {path}")
