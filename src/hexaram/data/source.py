"""从 github.com/czgreat/aramhex-data 下载并缓存统计数据。

流程：
1. 依次尝试镜像读取 ``latest.json``（含最新数据目录、文件清单、SHA-256 和更新序号 seq）。
2. 用不可变的 tag ``data-v<seq>`` 下载需要的文件，逐个校验 SHA-256；某个镜像失败就换下一个。
3. 写入 ``<cache>/<patch>-<mode>-v<seq>/``，完成后更新 ``current.txt``。

国内访问 raw.githubusercontent.com 可能不稳定，所以内置了 jsDelivr 镜像；
也可以用 :meth:`DataSource.import_local` 从本地克隆或解压的仓库导入。
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

REPO = "czgreat/aramhex-data"

# {ref} 为分支或 tag，{path} 为仓库内路径
DEFAULT_MIRRORS = (
    "https://raw.githubusercontent.com/" + REPO + "/{ref}/{path}",
    "https://cdn.jsdelivr.net/gh/" + REPO + "@{ref}/{path}",
    "https://fastly.jsdelivr.net/gh/" + REPO + "@{ref}/{path}",
)

CORE_FILES = ("meta.json", "augments.json", "heroes.json", "hero_augments.json")
EXTRA_FILES = ("core_builds.json", "hero_augment_items.json", "item_metadata.json")
BAND_NAMES = ("casual", "mid", "high")
BAND_FILES = ("heroes.json", "hero_augments.json")

ProgressFn = Callable[[str, int, int], None]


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
        timeout: float = 20.0,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.mirrors = tuple(mirrors) if mirrors else DEFAULT_MIRRORS
        if session is None:
            import requests

            session = requests.Session()
            session.headers["User-Agent"] = "hex-aram-assistant"
        self.session = session
        self.timeout = timeout

    # ------------------------------------------------------------------ 网络
    def _get(self, path: str, ref: str, expected_sha: str | None = None) -> bytes:
        errors: list[str] = []
        for template in self.mirrors:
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

    def fetch_manifest(self) -> dict:
        data = self._get("latest.json", ref="main")
        try:
            manifest = json.loads(data.decode("utf-8-sig"))
        except ValueError as exc:
            raise DataSourceError(f"latest.json 解析失败：{exc}") from exc
        if "path" not in manifest or "files" not in manifest:
            raise DataSourceError("latest.json 缺少 path/files 字段")
        return manifest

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

    def sync(self, bands: Iterable[str] = BAND_NAMES, progress: ProgressFn | None = None) -> LocalDataset:
        """下载最新数据（已是最新则直接返回本地目录）。"""
        manifest = self.fetch_manifest()
        seq = manifest.get("seq")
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
        for i, rel in enumerate(files, 1):
            if progress:
                progress(rel, i, len(files))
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
