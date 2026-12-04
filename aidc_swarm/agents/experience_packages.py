"""Read and write data-only Markdown and asset packages without extracting to disk."""
from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import sha256
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

import yaml

from aidc_swarm.agents.experience_market import AssetContent, MAX_FILES, MAX_TEXT, KEY


MAX_ASSETS = 40
MAX_PACKAGE = 4 * 1024 * 1024
MANIFEST = "aidc-assets.json"
FORMAT = "aidc.swarm.experience/v1"


def _text(content: bytes) -> str:
    if len(content) > MAX_TEXT * 4:
        raise ValueError("单个 Markdown 或参考文件过大")
    return content.decode("utf-8-sig")


def _slug(value: str, text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:48].rstrip("-")
    if re.fullmatch(KEY, slug):
        return slug
    return "local-" + sha256(value.encode() if value else text.encode()).hexdigest()[:12]


def markdown(path: PurePosixPath, text: str, **kwargs) -> AssetContent:
    kind = "skill" if path.name.lower() == "skill.md" else "memory"
    metadata = {}
    if text.startswith("---\n") or text.startswith("---\r\n"):
        lines = text.splitlines()
        end = next((i for i, line in enumerate(lines[1:], 1) if line == "---"), None)
        if end is None or sum(map(len, lines[:end])) > 8000:
            raise ValueError(f"{path.name} 的 YAML 头格式有误或过长")
        raw = yaml.safe_load("\n".join(lines[1:end]))
        if not isinstance(raw, dict):
            raise ValueError(f"{path.name} 的 YAML 头应为键值表")
        metadata = raw
        text = "\n".join(lines[end+1:]).strip()
    if kind == "skill" and (not isinstance(metadata.get("name"), str) or not re.fullmatch(KEY, metadata["name"])
                            or not isinstance(metadata.get("description"), str) or not metadata["description"].strip()):
        raise ValueError("SKILL.md 需要短名称 name 和非空 description")
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "")
    slug = metadata.get("name", path.stem)
    if not isinstance(slug, str):
        raise ValueError("Markdown 的 name 应为文本")
    summary = next((line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")), title)
    display = metadata.get("title") or title or slug
    if not isinstance(display, str):
        raise ValueError("Markdown 的 title 应为文本")
    info = {"kind": kind, "name": _slug(slug, text), "title": display[:120],
            "summary": metadata.get("description") or summary[:500] or "导入的 Markdown",
            "source": "文件 · " + path.name, "body": text, "scope": metadata.get("scope", ""),
            "tags": metadata.get("tags", []), "requires": metadata.get("requires", [])}
    return AssetContent.model_validate(info | kwargs)


def _members(package: ZipFile) -> dict[str, bytes]:
    records = [entry for entry in package.infolist() if not entry.is_dir()]
    if (len(records) > MAX_ASSETS * (MAX_FILES+2) or sum(x.file_size for x in records) > MAX_PACKAGE):
        raise ValueError("资产包展开后过大，或包含过多文件")
    files = {}
    for entry in records:
        name = entry.filename
        if (name in files or name.startswith("/") or "\\" in name or ":" in name
                or any(p in {"", ".", ".."} for p in name.split("/"))
                or (entry.external_attr >> 16) & 0o170000 == 0o120000
                or entry.flag_bits & 1):
            raise ValueError("资产包包含重复、越界、链接或加密路径")
        if name.startswith("__MACOSX/") or PurePosixPath(name).name == ".DS_Store":
            continue
        files[name] = package.read(entry)
    return files


def _manifest(files: dict[str, bytes]) -> list[AssetContent]:
    manifest = json.loads(files[MANIFEST].decode("utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or not isinstance(manifest.get("assets"), list):
        raise ValueError("无法识别资产包清单")
    assets = []
    for item in manifest["assets"]:
        if not isinstance(item, dict):
            raise ValueError("资产包清单条目格式错误")
        item = dict(item)
        path = item.pop("path", None)
        references = item.pop("references", [])
        encoding = item.pop("markdown", "plain")
        if not isinstance(path, str) or path not in files or not isinstance(references, list) or any(
                not isinstance(ref, str) for ref in references):
            raise ValueError("资产包缺少正文或引用文件")
        parent = str(PurePosixPath(path).parent)
        prefix = "" if parent == "." else parent + "/"
        if any(prefix + ref not in files for ref in references):
            raise ValueError("资产包缺少引用文件")
        text = _text(files[path])
        if encoding == "skill":
            text = markdown(PurePosixPath(path), text).body
        elif encoding != "plain":
            raise ValueError("资产包的 Markdown 格式未知")
        assets.append(AssetContent.model_validate(item | {"body": text,
            "files": {ref: _text(files[prefix + ref]) for ref in references}}))
    return assets


def _zip(content: bytes) -> list[AssetContent]:
    with ZipFile(BytesIO(content)) as package:
        files = _members(package)
    if MANIFEST in files:
        return _manifest(files)
    skill_files = [PurePosixPath(name) for name in files if PurePosixPath(name).name.lower() == "skill.md"]
    used = set()
    assets = []
    for path in skill_files:
        parent = str(path.parent)
        prefix = "" if parent == "." else parent + "/"
        associated = {name: name.removeprefix(prefix) for name in files if name.startswith(prefix) and
                      name.removeprefix(prefix).split("/")[0] in {"references", "scripts", "assets"}}
        used.update([str(path), *associated])
        assets.append(markdown(path, _text(files[str(path)]), files={ref: _text(files[name]) for name, ref in associated.items()}))
    assets.extend(markdown(PurePosixPath(name), _text(content)) for name, content in files.items()
                  if name not in used and PurePosixPath(name).suffix.lower() in {".md", ".markdown"})
    return assets


def parse_uploads(uploads) -> list[AssetContent]:
    result = []
    remaining = MAX_PACKAGE
    for upload in uploads:
        try:
            content = b64decode(upload.content, validate=True)
            remaining -= len(content)
            if remaining < 0:
                raise ValueError("一次最多导入 4 MiB 数据")
            path = PurePosixPath(upload.name)
            if path.suffix.lower() == ".zip":
                result.extend(_zip(content))
            elif path.suffix.lower() in {".md", ".markdown"}:
                result.append(markdown(path, _text(content)))
            else:
                raise ValueError("请选择 Markdown 或 ZIP 资产包")
        except (Base64Error, BadZipFile, RuntimeError, TypeError, UnicodeError, yaml.YAMLError) as exc:
            raise ValueError("无法读取此文件，请检查 Markdown 编码或 ZIP 格式") from exc
    if not result or len(result) > MAX_ASSETS:
        raise ValueError("一次需要导入 1 到 40 份资产")
    keys = {(doc.kind, doc.name) for doc in result}
    if len(keys) != len(result):
        raise ValueError("导入批次包含同类型同名资产，请分开导入")
    return result


def pack(assets: list[AssetContent]) -> bytes:
    buffer = BytesIO()
    manifest: list[dict] = []
    with ZipFile(buffer, "w", ZIP_DEFLATED) as package:
        for asset in assets:
            directory = f"{asset.kind}/{asset.name}/"
            path = directory + ("SKILL.md" if asset.kind == "skill" else "knowledge.md")
            encoding = "skill" if asset.kind == "skill" else "plain"
            text = asset.body
            if encoding == "skill":
                text = f"---\nname: {asset.name}\ndescription: {json.dumps(asset.summary, ensure_ascii=False)}\n---\n\n{text}"
            package.writestr(path, text)
            for name, text in asset.files.items():
                package.writestr(directory + name, text)
            manifest.append(asset.model_dump(exclude={"body", "files"}) | {"path": path, "references": list(asset.files), "markdown": encoding})
        package.writestr(MANIFEST, json.dumps({"format": FORMAT, "assets": manifest}, ensure_ascii=False, indent=2))
    return buffer.getvalue()
