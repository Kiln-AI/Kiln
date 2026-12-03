"""Read and create the text files belonging to a Kiln project skill."""

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import yaml
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from kiln_ai.datamodel.skill import SKILL_MD_FILENAME, Skill
from kiln_ai.utils.validation import skill_name_errors

from app.desktop.studio_server.services.project_files import (
    Directory,
    UnsafeFile,
    is_link,
    is_regular_file,
    open_directory,
    open_regular_file,
)

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_FOLDER_BYTES = 25 * 1024 * 1024
RESOURCE_FOLDERS = ("references", "assets")


class SkillBundleInvalid(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


class SkillBundleWriteError(Exception):
    pass


@dataclass(frozen=True)
class SkillFileEntry:
    path: str
    size_bytes: int


@dataclass
class SkillBundle:
    name: str
    description: str
    body: str
    files: dict[str, str]
    manifest: str


def _check_path(path: str) -> list[str]:
    parts = path.split("/")
    if (
        any(part in ("", ".", "..") for part in parts)
        or "\\" in path
        or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in path)
        or (
            os.name == "nt"
            and any(
                (
                    PureWindowsPath(part).is_reserved()
                    or ":" in part
                    or part.endswith((" ", "."))
                )
                for part in parts
            )
        )
    ):
        raise SkillBundleInvalid(
            [
                "Skill file path is not valid: expected a relative path with ordinary file names"
            ]
        )
    if path != SKILL_MD_FILENAME and parts[0] not in RESOURCE_FOLDERS:
        raise SkillBundleInvalid(
            ["Only SKILL.md and files under references/ and assets/ can be read"]
        )
    return parts


def _scan(root: Path | Directory, errors: list[str] | None) -> list[SkillFileEntry]:
    files: list[SkillFileEntry] = []
    pending: list[list[str]] = [[]]
    while pending:
        parts = pending.pop()
        with open_directory(root, parts) as directory:
            stray = 0
            with os.scandir(directory.location) as entries:
                for entry in entries:
                    name = entry.name
                    rel = "/".join([*parts, name])
                    info = directory.stat(name)
                    is_dir = stat.S_ISDIR(info.st_mode) and not is_link(info)
                    is_file = is_regular_file(info)
                    if not parts and not (
                        (name == SKILL_MD_FILENAME and is_file)
                        or (name in RESOURCE_FOLDERS and is_dir)
                    ):
                        stray += 1
                        if errors is not None and stray <= 20:
                            errors.append(
                                f"unexpected entry at the folder root: {name!r}. Allowed: "
                                "SKILL.md (a file), references/ and assets/ (folders). Kiln writes skill.kiln itself"
                            )
                        continue
                    try:
                        _check_path(rel)
                    except SkillBundleInvalid as exc:
                        if errors is not None:
                            errors.extend(exc.errors)
                        continue
                    if is_dir:
                        pending.append([*parts, name])
                    elif is_file:
                        files.append(SkillFileEntry(rel, info.st_size))
                    elif errors is not None:
                        if is_link(info):
                            errors.append(f"symlink not allowed: {rel}")
                        else:
                            errors.append(f"not a regular file: {rel}")
            if errors is not None and stray > 20:
                errors.append(
                    f"and {stray - 20} more unexpected entries at the folder root"
                )
    order = (SKILL_MD_FILENAME, *RESOURCE_FOLDERS)
    return sorted(
        files, key=lambda file: (order.index(file.path.split("/")[0]), file.path)
    )


def _read_file(root: Path | Directory, path: str, budget: int) -> bytes:
    parts = _check_path(path)
    if path in RESOURCE_FOLDERS:
        raise SkillBundleInvalid([f"{path} is a resource folder, not a file"])
    try:
        with open_directory(root, parts[:-1]) as directory:
            with open_regular_file(directory, parts[-1], path) as stream:
                opened = os.fstat(stream.fileno())
                if opened.st_size > MAX_FILE_BYTES:
                    raise SkillBundleInvalid(
                        [
                            f"{path} has {opened.st_size} bytes, over the limit of {MAX_FILE_BYTES}"
                        ]
                    )
                data = stream.read(min(MAX_FILE_BYTES, budget) + 1)
    except UnsafeFile as exc:
        raise SkillBundleInvalid([str(exc)]) from exc
    except NotADirectoryError as exc:
        raise FileNotFoundError(path) from exc
    if len(data) > MAX_FILE_BYTES:
        raise SkillBundleInvalid(
            [f"{path} has over the limit of {MAX_FILE_BYTES} bytes"]
        )
    return data


def _parse_manifest(raw: str, errors: list[str]) -> tuple[str, str, str]:
    if not raw.startswith("---\n"):
        errors.append(
            "SKILL.md must start with a `---` front matter block that holds `name` and `description`"
        )
        return "", "", ""
    end = raw.find("\n---\n", 3)
    if end == -1:
        errors.append("SKILL.md front matter has no closing `---` line")
        return "", "", ""
    body = raw[end + 5 :].lstrip("\n")
    if not body.strip():
        errors.append("the SKILL.md body, after the front matter, must not be blank")
    try:
        # Only two scalar strings are consumed. Composing avoids expanding YAML merge keys.
        front = yaml.compose(raw[4:end], Loader=yaml.SafeLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        errors.append(f"SKILL.md front matter is not valid YAML: {exc}")
        return "", "", body
    if not isinstance(front, yaml.MappingNode):
        errors.append("SKILL.md front matter must be a YAML mapping")
        return "", "", body
    fields: dict[str, object] = {}
    extra: list[str] = []
    for key, value in front.value:
        label = key.value if isinstance(key, yaml.ScalarNode) else "<non-scalar>"
        if label not in ("name", "description"):
            extra.append(label)
            continue
        if label in fields:
            errors.append(f"SKILL.md front matter repeats `{label}`")
        fields[label] = value.value if value.tag == "tag:yaml.org,2002:str" else value
    if extra:
        errors.append(
            f"SKILL.md front matter must hold exactly `name` and `description`; unexpected keys: {sorted(extra)}"
        )
    for field in ("name", "description"):
        if field not in fields:
            errors.append(f"SKILL.md front matter has no `{field}`")
    name = fields.get("name")
    description = fields.get("description")
    if "name" in fields:
        errors.extend(skill_name_errors(name))
    if "description" in fields:
        if not isinstance(description, str):
            errors.append("SKILL.md front matter `description` must be a string")
        elif not 1 <= len(description) <= 1024:
            errors.append(
                f"description must have 1 to 1024 characters (it has {len(description)})"
            )
        else:
            try:
                description.encode("utf-8")
            except UnicodeEncodeError:
                errors.append("SKILL.md description is not UTF-8 text")
    return (
        name if isinstance(name, str) else "",
        description if isinstance(description, str) else "",
        body,
    )


def read_skill_bundle(folder_path: str) -> SkillBundle:
    root = Path(folder_path)
    if not root.is_absolute():
        raise SkillBundleInvalid(
            ["folder_path must be an absolute path on the machine that runs Kiln"]
        )
    try:
        with open_directory(root, []) as directory:
            info = directory.stat(SKILL_MD_FILENAME)
            if not is_regular_file(info):
                raise SkillBundleInvalid(
                    ["the folder has no regular SKILL.md at its root"]
                )
            return _read_bundle_contents(directory)
    except FileNotFoundError as exc:
        if not root.is_dir():
            raise SkillBundleInvalid([f"folder_path is not a folder: {root}"]) from exc
        raise SkillBundleInvalid(["the folder has no SKILL.md at its root"]) from exc
    except UnsafeFile as exc:
        raise SkillBundleInvalid([str(exc)]) from exc
    except SkillBundleInvalid:
        raise
    except (OSError, ValueError) as exc:
        raise SkillBundleInvalid([f"folder_path is not a folder: {root}"]) from exc


def _read_bundle_contents(root: Directory) -> SkillBundle:
    errors: list[str] = []
    contents: dict[str, str] = {}
    try:
        files = _scan(root, errors)
        total = sum(file.size_bytes for file in files)
        if total > MAX_FOLDER_BYTES:
            errors.append(
                f"folder too large: {total} bytes in all (limit {MAX_FOLDER_BYTES})"
            )
        remaining = MAX_FOLDER_BYTES
        for file in files:
            if file.size_bytes > MAX_FILE_BYTES:
                errors.append(
                    f"file too large: {file.path} is {file.size_bytes} bytes (limit {MAX_FILE_BYTES})"
                )
                continue
            if remaining < 0:
                continue
            try:
                data = _read_file(root, file.path, remaining)
                remaining -= len(data)
                if remaining < 0:
                    if total <= MAX_FOLDER_BYTES:
                        errors.append(
                            f"folder too large: over {MAX_FOLDER_BYTES} bytes in all"
                        )
                    continue
                contents[file.path] = data.decode("utf-8")
            except UnicodeDecodeError:
                errors.append(f"file is not UTF-8 text: {file.path}")
            except SkillBundleInvalid as exc:
                errors.extend(exc.errors)
    except OSError as exc:
        errors.append(f"could not read skill folder: {exc}")
    return _parse_contents(contents, errors)


def _parse_contents(contents: dict[str, str], errors: list[str]) -> SkillBundle:
    name = description = body = ""
    manifest = contents.pop(SKILL_MD_FILENAME, None)
    if manifest is not None:
        name, description, body = _parse_manifest(
            manifest.replace("\r\n", "\n"), errors
        )
    elif not errors:
        errors.append("the folder has no SKILL.md at its root")
    if errors:
        raise SkillBundleInvalid(errors)
    return SkillBundle(name, description, body, contents, manifest or "")


def skill_bundle_from_files(files: dict[str, str]) -> SkillBundle:
    errors: list[str] = []
    total = 0
    for path, text in files.items():
        parts = _check_path(path)
        if path != SKILL_MD_FILENAME and len(parts) == 1:
            raise SkillBundleInvalid([f"Resource folder used as a file: {path}"])
        if any("/".join(parts[:end]) in files for end in range(1, len(parts))):
            raise SkillBundleInvalid([f"File also used as a folder: {path}"])
        try:
            size = len(text.encode("utf-8"))
        except UnicodeEncodeError:
            raise SkillBundleInvalid([f"File is not UTF-8 text: {path}"]) from None
        if size > MAX_FILE_BYTES:
            errors.append(
                f"file too large: {path} is {size} bytes (limit {MAX_FILE_BYTES})"
            )
        total += size
    if total > MAX_FOLDER_BYTES:
        errors.append(
            f"folder too large: {total} bytes in all (limit {MAX_FOLDER_BYTES})"
        )
    return _parse_contents(dict(files), errors)


def _write_new_file(folder: Directory, name: str, content: bytes) -> None:
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    fd = os.open(folder.entry(name), flags, 0o666, dir_fd=folder.fd)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)


def _write_contents(folder: Directory, skill: Skill, bundle: SkillBundle) -> None:
    created_dirs: set[tuple[str, ...]] = set()
    for name in RESOURCE_FOLDERS:
        os.mkdir(folder.entry(name), dir_fd=folder.fd)
        created_dirs.add((name,))
    resource_bytes = 0
    for rel, content in bundle.files.items():
        parts = _check_path(rel)
        for end in range(2, len(parts)):
            relative_dir = tuple(parts[:end])
            if relative_dir not in created_dirs:
                with open_directory(folder, parts[: end - 1]) as parent:
                    os.mkdir(parent.entry(parts[end - 1]), dir_fd=parent.fd)
                created_dirs.add(relative_dir)
        data = content.encode("utf-8")
        with open_directory(folder, parts[:-1]) as parent:
            _write_new_file(parent, parts[-1], data)
        resource_bytes += len(data)

    manifest = skill.render_skill_md(bundle.body).encode("utf-8")
    # Canonical YAML can grow a boundary-sized input. Its original validated
    # front matter preserves readback within both limits.
    if (
        len(manifest) > MAX_FILE_BYTES
        or len(manifest) + resource_bytes > MAX_FOLDER_BYTES
    ):
        manifest = bundle.manifest.encode("utf-8")
    _write_new_file(folder, SKILL_MD_FILENAME, manifest)
    # The identity is the discovery marker. A reader can open it only after
    # its JSON and all the associated resources have been written.
    pending = ".skill.kiln.tmp"
    identity = skill.model_dump_json(indent=2, exclude={"path"}).encode("utf-8")
    _write_new_file(folder, pending, identity)
    os.rename(
        folder.entry(pending),
        folder.entry(Skill.base_filename()),
        src_dir_fd=folder.fd,
        dst_dir_fd=folder.fd,
    )


def write_skill_bundle(
    project: Project, bundle: SkillBundle, provenance: KilnArtifactProvenance | None
) -> Skill:
    skill = Skill(
        name=bundle.name,
        description=bundle.description,
        parent=project,
        provenance=provenance,
    )
    path = skill.build_path()
    if path is None:
        raise SkillBundleWriteError("Project has no saved path")
    skill.path = path
    collection_path = path.parent.parent
    name = path.parent.name
    try:
        with open_directory(collection_path.parent, []) as project_dir:
            try:
                os.mkdir(project_dir.entry(collection_path.name), dir_fd=project_dir.fd)
            except FileExistsError:
                pass
            with open_directory(project_dir, [collection_path.name]) as collection:
                os.mkdir(collection.entry(name), dir_fd=collection.fd)
                with open_directory(collection, [name]) as folder:
                    identity = (
                        os.fstat(folder.fd)
                        if folder.fd is not None
                        else folder.path.lstat()
                    )
                    try:
                        _write_contents(folder, skill, bundle)
                    except Exception:
                        # A moved folder name can now belong to another writer.
                        if os.path.samestat(identity, collection.stat(name)):
                            shutil.rmtree(collection.entry(name), dir_fd=collection.fd)
                        raise
    except Exception as exc:
        raise SkillBundleWriteError(str(exc)) from exc
    return skill


def list_skill_files(folder: Directory) -> list[SkillFileEntry]:
    return _scan(folder, errors=None)


def read_skill_file(folder: Directory, path: str) -> str:
    try:
        return _read_file(folder, path, MAX_FILE_BYTES).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SkillBundleInvalid([f"{path} is not UTF-8 text"]) from exc
