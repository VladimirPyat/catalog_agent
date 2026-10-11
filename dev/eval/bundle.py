"""Сборка `dev/colab_eval/catalog_agent/` для Google Colab (копия реального runtime)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from catalog.filters import get_all_filters
from core.settings import PROJECT_ROOT
from db.orm import Category, Product
from db.session import make_engine, make_session_factory

from .dataset import DEFAULT_DATASET_DIR, DEFAULT_DRAFT, file_sha256, read_taxonomy_sha256
from .oracle import CATEGORY_SLUGS, csv_row_counts

BUNDLE_ROOT = PROJECT_ROOT / "dev" / "colab_eval" / "catalog_agent"
SRC_PACKAGES = ("core", "db", "catalog", "llm", "agent")


class BundleError(RuntimeError):
    """Ошибка preflight или сборки бандла."""


def _git_meta() -> dict[str, Any]:
    def run(args: list[str]) -> str:
        try:
            out = subprocess.run(
                args,
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError:
            return ""
        return out.stdout.strip() if out.returncode == 0 else ""

    head = run(["git", "rev-parse", "HEAD"])
    dirty = run(["git", "status", "--porcelain"])
    return {"git_head": head, "git_dirty": bool(dirty)}


def _hash_tree(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        if path.is_file():
            digest.update(path.as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def db_category_counts(database_url: str | None = None) -> dict[str, int]:
    """Число неудалённых товаров по slug в БД."""
    factory = make_session_factory(make_engine(database_url))
    with factory() as session:
        rows = session.execute(
            select(Category.slug, func.count(Product.id))
            .join(Product, Product.category_id == Category.id)
            .where(Product.is_deleted.is_(False))
            .group_by(Category.slug)
        ).all()
    return {str(slug): int(count) for slug, count in rows}


def taxonomy_hash_from_db(database_url: str | None = None) -> str:
    """SHA-256 таксономии, вычисленной из текущей БД (как `write_taxonomy`)."""
    factory = make_session_factory(make_engine(database_url))
    with factory() as session:
        data = get_all_filters(session)
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def preflight(
    *,
    csv_dir: Path | None = None,
    database_url: str | None = None,
    taxonomy_sha_path: Path | None = None,
) -> dict[str, Any]:
    """Проверки: DB counts = CSV; taxonomy hash совпадает с файлом."""
    csv_counts = csv_row_counts(csv_dir)
    db_counts = db_category_counts(database_url)
    issues: list[str] = []
    for slug in CATEGORY_SLUGS:
        c = csv_counts.get(slug)
        d = db_counts.get(slug)
        if c != d:
            issues.append(f"count mismatch {slug}: csv={c} db={d}")
    file_hash = read_taxonomy_sha256(taxonomy_sha_path)
    db_hash = taxonomy_hash_from_db(database_url)
    if file_hash != db_hash:
        issues.append(f"taxonomy hash mismatch file={file_hash} db={db_hash}")
    if issues:
        raise BundleError("; ".join(issues))
    return {"csv_counts": csv_counts, "db_counts": db_counts, "taxonomy_sha256": file_hash}


def _copytree(src: Path, dst: Path) -> None:
    if dst.exists():
        # Replace package tree but never touch results/.
        shutil.copytree(
            src,
            dst,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
    else:
        shutil.copytree(
            src,
            dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )


def _replace_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        # Soft-delete pattern via .trash when replacing generated code dirs.
        trash = PROJECT_ROOT / ".trash" / "colab_bundle" / dst.name
        trash.parent.mkdir(parents=True, exist_ok=True)
        if trash.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            trash = trash.parent / f"{dst.name}_{stamp}"
        shutil.move(str(dst), str(trash))
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )


def build_bundle(
    *,
    out_dir: Path | str | None = None,
    database_url: str | None = None,
    dataset_csv: Path | str | None = None,
    skip_preflight: bool = False,
) -> Path:
    """Собирает `catalog_agent/` для копирования на Google Drive."""
    root = Path(out_dir) if out_dir is not None else BUNDLE_ROOT
    if not root.is_absolute():
        root = PROJECT_ROOT / root

    if not skip_preflight:
        preflight(database_url=database_url)

    root.mkdir(parents=True, exist_ok=True)
    # Preserve results/ if rebuilding.
    results_keep = root / "results"
    preserved_results: Path | None = None
    if results_keep.exists():
        preserved_results = PROJECT_ROOT / ".trash" / "colab_bundle_results_tmp"
        if preserved_results.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            preserved_results = preserved_results.parent / f"colab_bundle_results_tmp_{stamp}"
        shutil.move(str(results_keep), str(preserved_results))

    src_root = root / "src"
    src_root.mkdir(parents=True, exist_ok=True)
    for pkg in SRC_PACKAGES:
        _replace_dir(PROJECT_ROOT / "src" / pkg, src_root / pkg)

    cfg = root / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECT_ROOT / "config" / "agent.yaml", cfg / "agent.yaml")
    llm_dst = cfg / "llm"
    if llm_dst.exists():
        trash = PROJECT_ROOT / ".trash" / "colab_bundle" / "llm"
        trash.parent.mkdir(parents=True, exist_ok=True)
        if trash.exists():
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            trash = trash.parent / f"llm_{stamp}"
        shutil.move(str(llm_dst), str(trash))
    shutil.copytree(PROJECT_ROOT / "config" / "llm", llm_dst)

    dev_dst = root / "dev"
    dev_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECT_ROOT / "dev" / "__init__.py", dev_dst / "__init__.py")
    _replace_dir(PROJECT_ROOT / "dev" / "eval", dev_dst / "eval")

    catalog_dst = root / "catalog"
    catalog_dst.mkdir(parents=True, exist_ok=True)
    for slug in CATEGORY_SLUGS:
        shutil.copy2(PROJECT_ROOT / "data" / "catalog_ready" / f"{slug}.csv", catalog_dst / f"{slug}.csv")
    db_src = PROJECT_ROOT / "data" / "db" / "catalog.db"
    if not db_src.is_file():
        raise BundleError(f"missing catalog DB: {db_src}")
    shutil.copy2(db_src, catalog_dst / "catalog.db")
    shutil.copy2(PROJECT_ROOT / "data" / "taxonomy" / "taxonomy.sha256", catalog_dst / "taxonomy.sha256")
    xlsx = PROJECT_ROOT / "docs" / "1sm_price.xlsx"
    if xlsx.is_file():
        shutil.copy2(xlsx, catalog_dst / "1sm_price.xlsx")

    dataset_dst = root / "dataset"
    dataset_dst.mkdir(parents=True, exist_ok=True)
    frozen = DEFAULT_DATASET_DIR / "dataset_v1.csv"
    draft = Path(dataset_csv) if dataset_csv is not None else DEFAULT_DRAFT
    if not draft.is_absolute():
        draft = PROJECT_ROOT / draft
    dataset_source: Path
    dataset_status: str
    if frozen.is_file():
        dataset_source = frozen
        dataset_status = "frozen"
        shutil.copy2(frozen, dataset_dst / "dataset_v1.csv")
        manifest = DEFAULT_DATASET_DIR / "manifest.json"
        if manifest.is_file():
            shutil.copy2(manifest, dataset_dst / "manifest.json")
    else:
        if not draft.is_file():
            raise BundleError(f"no frozen dataset and missing draft: {draft}")
        dataset_source = draft
        dataset_status = "draft"
        shutil.copy2(draft, dataset_dst / "dataset_v1.csv")

    (root / "results").mkdir(exist_ok=True)
    if preserved_results is not None and preserved_results.exists():
        # Restore previous results tree.
        if (root / "results").exists():
            trash = PROJECT_ROOT / ".trash" / "colab_bundle" / "results_empty"
            trash.parent.mkdir(parents=True, exist_ok=True)
            if trash.exists():
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                trash = trash.parent / f"results_empty_{stamp}"
            shutil.move(str(root / "results"), str(trash))
        shutil.move(str(preserved_results), str(root / "results"))

    prompt_files = sorted((PROJECT_ROOT / "src" / "llm" / "prompts").glob("*.md"))
    meta = {
        **_git_meta(),
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "taxonomy_sha256": read_taxonomy_sha256(),
        "dataset_status": dataset_status,
        "dataset_sha256": file_sha256(dataset_source),
        "db_sha256": file_sha256(catalog_dst / "catalog.db"),
        "agent_yaml_sha256": file_sha256(cfg / "agent.yaml"),
        "prompts_sha256": _hash_tree(prompt_files),
        "llm_configs_sha256": _hash_tree(sorted((PROJECT_ROOT / "config" / "llm").glob("*.yaml"))),
        "csv_counts": csv_row_counts(),
    }
    (root / "bundle_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return root


def check_bundle_files(root: Path | str) -> list[str]:
    """Список отсутствующих обязательных файлов бандла (для notebook preflight)."""
    base = Path(root)
    required = [
        base / "bundle_meta.json",
        base / "catalog" / "catalog.db",
        base / "catalog" / "taxonomy.sha256",
        base / "dataset" / "dataset_v1.csv",
        *[base / "catalog" / f"{slug}.csv" for slug in CATEGORY_SLUGS],
        base / "src" / "agent",
        base / "dev" / "eval",
        base / "config" / "agent.yaml",
    ]
    missing = [str(p) for p in required if not p.exists()]
    return missing
