"""从 github.com/czgreat/aramhex-data 下载并缓存统计数据。

流程：
1. 同时向所有镜像请求 ``latest.json``（含最新数据目录、文件清单、SHA-256 和更新序号 seq），
   用最先返回的（稍等片刻取序号最大的那份），并把这个镜像排到下载顺序最前面。
2. 手上的数据（例如安装包自带的）已经是这一期时直接结束，不再下载。
3. 用不可变的 tag ``data-v<seq>`` 并行下载需要的文件，逐个校验 SHA-256；某个镜像失败就换下一个。
4. 写入 ``<cache>/<patch>-<mode>-v<seq>/``，完成后更新 ``current.txt``。

国内访问 raw.githubusercontent.com 经常连不上，所以内置了 jsDelivr 镜像，并且连接超时设得很短；
也可以用 :meth:`DataSource.import_local` 从本地克隆或解压的仓库导入。
"""

from __future__ import annotations

import hashlib
import json
import queue
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

from grandmaster.version import USER_AGENT

REPO = "czgreat/aramhex-data"

# {ref} 为分支或 tag，{path} 为仓库内路径
DEFAULT_MIRRORS = (
    "https://raw.githubusercontent.com/" + REPO + "/{ref}/{path}",
    "https://cdn.jsdelivr.net/gh/" + REPO + "@{ref}/{path}",
    "https://fastly.jsdelivr.net/gh/" + REPO + "@{ref}/{path}",
)

CORE_FILES = ("meta.json", "augments.json", "heroes.json", "hero_augments.json")
EXTRA_FILES = (
    "core_builds.json",
    "hero_augment_items.json",
    "item_metadata.json",
    # 完整出装：每件传说装备、每双鞋的持有局数和胜场，以及对应的分母
    "hero_items.json",
    "equipment_recommendation_heroes.json",
    "hero_item_holdings.json",
    "equipment_heroes.json",
)
BAND_NAMES = ("casual", "mid", "high")
BAND_FILES = ("heroes.json", "hero_augments.json")

ProgressFn = Callable[[str, int, int], None]

# (连接, 读取) 超时：连不上的镜像 5 秒就放弃，换下一个；能连上的给足时间下载
DEFAULT_TIMEOUT = (5.0, 20.0)
MANIFEST_GRACE_S = 1.5  # 第一份清单到手后再等这么久，看看别的镜像有没有更新的（jsDelivr 可能有缓存）
DOWNLOAD_WORKERS = 4


class HttpSession(Protocol):  # requests.Session 的最小子集，便于测试替换
    def get(self, url: str, timeout: float = ...): ...


class DataSourceError(RuntimeError):
    pass


@dataclass(frozen=True)
class LocalDataset:
    directory: Path
    patch: str
    mode: str
    seq: int | None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DataSource:
    def __init__(
        self,
        cache_dir: str | Path,
        mirrors: Iterable[str] | None = None,
        session: HttpSession | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.mirrors = tuple(mirrors) if mirrors else DEFAULT_MIRRORS
        if session is None:
            import requests

            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
        self.session = session
        self.timeout = timeout
        self._order: list[str] = list(self.mirrors)  # 下载时尝试镜像的顺序，清单最先返回的排第一

    # ------------------------------------------------------------------ 网络
    def _get(self, path: str, ref: str, expected_sha: str | None = None, mirrors: Iterable[str] | None = None) -> bytes:
        errors: list[str] = []
        for template in list(mirrors) if mirrors is not None else list(self._order):
            url = template.format(ref=ref, path=path)
            try:
                resp = self.session.get(url, timeout=self.timeout)
                status = getattr(resp, "status_code", 200)
                if status != 200:
                    errors.append(f"{url} -> HTTP {status}")
                    continue
                data = resp.content
            except Exception as exc:  # 网络错误换下一个镜像
                errors.append(f"{url} -> {exc.__class__.__name__}: {exc}")
                continue
            if expected_sha and _sha256(data) != expected_sha:
                errors.append(f"{url} -> SHA-256 不匹配")
                continue
            return data
        raise DataSourceError(f"下载 {path} 失败：\n" + "\n".join(errors))

    @staticmethod
    def _parse_manifest(data: bytes) -> dict:
        try:
            manifest = json.loads(data.decode("utf-8-sig"))
        except ValueError as exc:
            raise DataSourceError(f"latest.json 解析失败：{exc}") from exc
        if not isinstance(manifest, dict) or "path" not in manifest or "files" not in manifest:
            raise DataSourceError("latest.json 缺少 path/files 字段")
        return manifest

    def fetch_manifest(self) -> dict:
        """同时向所有镜像请求 latest.json，不用等连不上的镜像超时。

        用后台（daemon）线程，这样慢的镜像不会拖住程序退出。
        """
        mirrors = list(self.mirrors)
        if len(mirrors) == 1:
            return self._parse_manifest(self._get("latest.json", ref="main", mirrors=mirrors))

        results: queue.Queue = queue.Queue()

        def fetch(template: str) -> None:
            try:
                manifest = self._parse_manifest(self._get("latest.json", ref="main", mirrors=[template]))
                results.put((template, manifest, None))
            except Exception as exc:  # 网络错误、解析错误都只算这个镜像失败
                results.put((template, None, exc))

        for template in mirrors:
            threading.Thread(target=fetch, args=(template,), daemon=True, name="grandmaster-manifest").start()

        got: list[tuple[str, dict]] = []
        errors: list[str] = []
        deadline: float | None = None
        for _ in mirrors:
            try:
                wait = None if deadline is None else max(0.0, deadline - time.monotonic())
                template, manifest, exc = results.get(timeout=wait)
            except queue.Empty:
                break  # 宽限时间到了，不再等剩下的镜像
            if manifest is None:
                errors.append(str(exc).replace("下载 latest.json 失败：\n", ""))
                continue
            got.append((template, manifest))
            if deadline is None:
                deadline = time.monotonic() + MANIFEST_GRACE_S
        if not got:
            raise DataSourceError("下载 latest.json 失败：\n" + "\n".join(errors))

        # 序号最大的那份；一样大时用最先返回的。返回过清单的镜像排在下载顺序前面
        best_template, best = max(got, key=lambda tm: (tm[1].get("seq") or 0, -got.index(tm)))
        responded = [t for t, _ in got]
        self._order = [best_template] + [t for t in responded if t != best_template] + [
            t for t in mirrors if t not in responded
        ]
        return best

    @staticmethod
    def wanted_files(manifest: dict, bands: Iterable[str] = BAND_NAMES) -> list[str]:
        available = set(manifest.get("files", {}))
        wanted = [f for f in CORE_FILES if f in available]
        missing = [f for f in CORE_FILES if f not in available and f != "meta.json"]
        if missing:
            raise DataSourceError(f"数据清单缺少必要文件：{missing}")
        wanted += [f for f in EXTRA_FILES if f in available]
        for band in bands:
            wanted += [f"bands/{band}/{name}" for name in BAND_FILES if f"bands/{band}/{name}" in available]
        return wanted

    def sync(
        self,
        bands: Iterable[str] = BAND_NAMES,
        progress: ProgressFn | None = None,
        newer_than: int | None = None,
    ) -> LocalDataset | None:
        """下载最新数据（本地缓存已是最新则直接返回缓存目录）。

        ``newer_than`` 是手上已经在用的数据的序号（例如安装包自带的）。线上没有更新的一期时
        返回 ``None``，什么都不下载。
        """
        manifest = self.fetch_manifest()
        seq = manifest.get("seq")
        if newer_than is not None and seq is not None and int(seq) <= int(newer_than):
            return None
        target = self.cache_dir / self._dir_name(manifest)
        files = self.wanted_files(manifest, bands)

        if self._is_complete(target, manifest, files):
            self._set_current(target)
            return self._local(target, manifest)

        ref = f"data-v{seq}" if seq is not None else "main"
        tmp = target.with_name(target.name + ".partial")
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        base = manifest["path"].rstrip("/")

        def download(rel: str) -> str:
            sha = (manifest["files"].get(rel) or {}).get("sha256")
            try:
                data = self._get(f"{base}/{rel}", ref=ref, expected_sha=sha)
            except DataSourceError:
                if ref == "main":
                    raise
                # tag 还没同步到镜像时退回 main（SHA-256 仍然校验）
                data = self._get(f"{base}/{rel}", ref="main", expected_sha=sha)
            out = tmp / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            return rel

        with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS, thread_name_prefix="grandmaster-dl") as pool:
            futures = [pool.submit(download, rel) for rel in files]
            try:
                for done, fut in enumerate(as_completed(futures), 1):
                    rel = fut.result()
                    if progress:
                        progress(rel, done, len(files))
            except BaseException:
                for f in futures:
                    f.cancel()
                raise
        (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        tmp.rename(target)
        self._set_current(target)
        return self._local(target, manifest)

    # ------------------------------------------------------------------ 本地
    def import_local(self, repo_root: str | Path, bands: Iterable[str] = BAND_NAMES) -> LocalDataset:
        """从本地的 aramhex-data 仓库（git clone 或解压的 zip）导入最新数据。"""
        root = Path(repo_root)
        latest = root / "latest.json"
        if not latest.exists():
            raise DataSourceError(f"{root} 下没有 latest.json，请选择 aramhex-data 仓库的根目录")
        manifest = json.loads(latest.read_text(encoding="utf-8-sig"))
        src = root / manifest["path"]
        files = self.wanted_files(manifest, bands)
        target = self.cache_dir / self._dir_name(manifest)
        tmp = target.with_name(target.name + ".partial")
        if tmp.exists():
            shutil.rmtree(tmp)
        for rel in files:
            data = (src / rel).read_bytes()
            sha = (manifest["files"].get(rel) or {}).get("sha256")
            if sha and _sha256(data) != sha:
                raise DataSourceError(f"{rel} 的 SHA-256 与清单不一致，本地仓库可能不完整")
            out = tmp / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        tmp.rename(target)
        self._set_current(target)
        return self._local(target, manifest)

    def current(self) -> LocalDataset | None:
        """返回当前使用的本地数据；没有则返回 None。"""
        pointer = self.cache_dir / "current.txt"
        candidates: list[Path] = []
        if pointer.exists():
            candidates.append(self.cache_dir / pointer.read_text(encoding="utf-8").strip())
        if self.cache_dir.exists():
            candidates += sorted(
                (p for p in self.cache_dir.iterdir() if p.is_dir() and not p.name.endswith(".partial")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        for d in candidates:
            if (d / "heroes.json").exists() and (d / "manifest.json").exists():
                manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
                return self._local(d, manifest)
        return None

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _dir_name(manifest: dict) -> str:
        seq = manifest.get("seq")
        suffix = f"-v{seq}" if seq is not None else ""
        return f"{manifest.get('patch', 'unknown')}-{manifest.get('mode', 'normal')}{suffix}"

    @staticmethod
    def _local(directory: Path, manifest: dict) -> LocalDataset:
        return LocalDataset(directory, str(manifest.get("patch", "?")), str(manifest.get("mode", "normal")), manifest.get("seq"))

    @staticmethod
    def _is_complete(target: Path, manifest: dict, files: list[str]) -> bool:
        if not (target / "manifest.json").exists():
            return False
        for rel in files:
            path = target / rel
            if not path.exists():
                return False
            sha = (manifest["files"].get(rel) or {}).get("sha256")
            if sha and _sha256(path.read_bytes()) != sha:
                return False
        return True

    def _set_current(self, target: Path) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "current.txt").write_text(target.name, encoding="utf-8")
