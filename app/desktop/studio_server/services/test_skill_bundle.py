import os
from contextlib import closing
from unittest.mock import patch

import pytest
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.skill import Skill
from kiln_server.project_files import (
    Directory,
    UnsafeFile,
    open_directory,
    open_regular_file,
)

from app.desktop.studio_server.services.project_records import project_records_by_id
from app.desktop.studio_server.services.skill_bundle import (
    MAX_FILE_BYTES,
    MAX_FOLDER_BYTES,
    SkillBundleInvalid,
    SkillBundleWriteError,
    read_skill_bundle,
    write_skill_bundle,
)
from app.desktop.studio_server.services.skill_bundle import (
    list_skill_files as list_open_files,
)
from app.desktop.studio_server.services.skill_bundle import (
    read_skill_file as read_open_file,
)

MANIFEST = "---\nname: a-skill\ndescription: A skill.\n---\nDo the task.\n"


def list_skill_files(skill):
    with open_directory(skill.skill_md_path().parent, []) as folder:
        return list_open_files(folder)


def read_skill_file(skill, path):
    with open_directory(skill.skill_md_path().parent, []) as folder:
        return read_open_file(folder, path)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "bundle"
    root.mkdir()
    (root / "SKILL.md").write_text(MANIFEST)
    return root


@pytest.fixture
def project(tmp_path):
    project = Project(name="Test project", path=tmp_path / "project.kiln")
    project.save_to_file()
    return project


def test_missing_manifest_never_lists_folder(tmp_path):
    (tmp_path / "unrelated-private-file").touch()
    with pytest.raises(SkillBundleInvalid) as exc:
        read_skill_bundle(str(tmp_path))
    assert exc.value.errors == ["the folder has no SKILL.md at its root"]
    for path in (
        "relative",
        str(tmp_path / "unrelated-private-file"),
        str(tmp_path / "absent"),
    ):
        with pytest.raises(SkillBundleInvalid):
            read_skill_bundle(path)


@pytest.mark.parametrize(
    ("raw", "messages"),
    [
        ("x", ["must start with"]),
        ("---\nname: a-skill", ["no closing"]),
        ("---\n[broken\n---\n", ["not valid YAML", "must not be blank"]),
        ("---\n[name]\n---\nBody", ["must be a YAML mapping"]),
        (
            "---\n3: x\nother: true\n---\nBody",
            ["unexpected keys", "no `name`", "no `description`"],
        ),
        (
            "---\nname: '1--x'\ndescription: 123\n---\n  \n",
            [
                "consecutive hyphens",
                "start with a lowercase letter",
                "must be a string",
                "must not be blank",
            ],
        ),
        (MANIFEST.replace("A skill.", '""'), ["description must have 1 to 1024"]),
        (MANIFEST.replace("A skill.", "a" * 1025), ["it has 1025"]),
    ],
)
def test_front_matter_errors(source, raw, messages):
    (source / "SKILL.md").write_text(raw)
    with pytest.raises(SkillBundleInvalid) as failure:
        read_skill_bundle(str(source))
    assert all(text in str(failure.value) for text in messages)


def test_collects_folder_and_manifest_errors_without_opening_stray_entries(source):
    (source / "SKILL.md").write_text(MANIFEST.replace("a-skill", "-bad--name"))
    for i in range(25):
        stray = source / f"stray{i}"
        stray.mkdir()
        (stray / "not-a-resource").write_bytes(b"\xff")
    for folder in ("references", "assets"):
        (source / folder).mkdir()
        (source / folder / "bad").write_bytes(b"\xff")
    with pytest.raises(SkillBundleInvalid) as failure:
        read_skill_bundle(str(source))
    messages = failure.value.errors
    assert (
        sum("unexpected entry at the folder root:" in line for line in messages) == 20
    )
    assert "and 5 more unexpected entries at the folder root" in messages
    assert "file is not UTF-8 text: assets/bad" in messages
    assert "file is not UTF-8 text: references/bad" in messages
    assert "consecutive hyphens" in str(failure.value)
    assert "not-a-resource" not in str(failure.value)


def test_size_limits_include_manifest_and_hold_for_readback(source, project):
    refs = source / "references"
    refs.mkdir()
    for index in range(6):
        with (refs / str(index)).open("wb") as stream:
            stream.truncate(MAX_FILE_BYTES)
    extra = refs / "extra"
    with extra.open("wb") as stream:
        stream.truncate(MAX_FOLDER_BYTES - 6 * MAX_FILE_BYTES - len(MANIFEST))
    skill = write_skill_bundle(project, read_skill_bundle(str(source)), None)
    assert (
        sum(entry.size_bytes for entry in list_skill_files(skill)) <= MAX_FOLDER_BYTES
    )
    assert len(read_skill_file(skill, "references/0")) == MAX_FILE_BYTES
    with (refs / "0").open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(SkillBundleInvalid) as exc:
        read_skill_bundle(str(source))
    assert f"folder too large: {MAX_FOLDER_BYTES + 1}" in str(exc.value)
    assert f"file too large: references/0 is {MAX_FILE_BYTES + 1}" in str(exc.value)


def test_rejects_symlinks_and_special_entries_on_disk(source, project, tmp_path):
    outside = tmp_path / "outside"
    outside.write_text("outside")
    skill = write_skill_bundle(project, read_skill_bundle(str(source)), None)
    refs = skill.references_dir()
    other_refs = source / "references"
    other_refs.mkdir()
    for directory in (refs, other_refs):
        (directory / "link").symlink_to(outside)
        (directory / "linked-dir").symlink_to(tmp_path, target_is_directory=True)
        os.link(outside, directory / "hardlink")
        if hasattr(os, "mkfifo"):
            os.mkfifo(directory / "pipe")
    with pytest.raises(SkillBundleInvalid) as exc:
        read_skill_bundle(str(source))
    for name in ("link", "linked-dir", "hardlink"):
        assert name in str(exc.value)
    assert [f.path for f in list_skill_files(skill)] == ["SKILL.md"]
    for path in (
        "references/link",
        "references/linked-dir/outside",
        "references/hardlink",
    ):
        with pytest.raises(SkillBundleInvalid):
            read_skill_file(skill, path)
    if hasattr(os, "mkfifo"):
        with pytest.raises(SkillBundleInvalid, match="not a regular file"):
            read_skill_file(skill, "references/pipe")
        assert "not a regular file: references/pipe" in str(exc.value)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/SKILL.md",
        "references//x",
        "references/../a",
        "references/./a",
        "references/x\\y",
        "references/a\x00b",
        "skill.kiln",
        "assets",
        "references/",
    ],
)
def test_rejects_invalid_read_paths(path, project, source):
    skill = write_skill_bundle(project, read_skill_bundle(str(source)), None)
    with pytest.raises(SkillBundleInvalid):
        read_skill_file(skill, path)


def test_does_not_follow_root_manifest_or_collection_links(source, project, tmp_path):
    manifest = source / "SKILL.md"
    external = tmp_path / "manifest"
    manifest.rename(external)
    manifest.symlink_to(external)
    with pytest.raises(SkillBundleInvalid, match=r"regular SKILL\.md"):
        read_skill_bundle(str(source))
    manifest.unlink()
    manifest.write_text(MANIFEST)
    bundle = read_skill_bundle(str(source))
    target = tmp_path / "empty"
    target.mkdir()
    (tmp_path / "skills").symlink_to(target, target_is_directory=True)
    with pytest.raises(SkillBundleWriteError):
        write_skill_bundle(project, bundle, None)
    assert list(target.iterdir()) == []


def test_write_failure_and_collision_leave_other_skills_untouched(source, project):
    bundle = read_skill_bundle(str(source))
    original = write_skill_bundle(project, bundle, None)
    assert original.path is not None
    folder = original.path.parent
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    with patch.object(Skill, "model_dump_json", side_effect=OSError("disk full")):
        with pytest.raises(SkillBundleWriteError, match="disk full"):
            write_skill_bundle(project, bundle, None)
    with patch.object(Skill, "build_path", return_value=original.path):
        with pytest.raises(SkillBundleWriteError):
            write_skill_bundle(project, bundle, None)
    assert list(folder.parent.iterdir()) == [folder]
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == before


def test_identity_is_published_only_after_it_is_complete(source, project):
    bundle = read_skill_bundle(str(source))
    collection = project.path.parent / "skills"
    pending = collection / ".kiln-staging" / "pending"
    pending.mkdir(parents=True)
    (pending / "partial").write_text("interrupted write")
    rename = os.rename

    def inspect_identity(*args, **kwargs):
        assert project.skills() == []
        assert not (pending / "partial").exists()
        assert (pending / "SKILL.md").is_file() and (pending / "skill.kiln").is_file()
        return rename(*args, **kwargs)

    with patch.object(os, "rename", inspect_identity):
        created = write_skill_bundle(project, bundle, None)
    assert [skill.id for skill in project.skills()] == [created.id]
    assert list(collection.iterdir()) == [created.path.parent]


@pytest.mark.parametrize("name", ["assets", "references"])
def test_malformed_legacy_resource_root_is_never_a_readable_file(source, project, name):
    skill = write_skill_bundle(project, read_skill_bundle(str(source)), None)
    invalid = skill.skill_md_path().parent / name
    invalid.rmdir()
    invalid.write_text("legacy malformed resource")
    assert [file.path for file in list_skill_files(skill)] == ["SKILL.md"]
    with pytest.raises(SkillBundleInvalid, match="resource folder"):
        read_skill_file(skill, name)


@pytest.mark.parametrize("second", ["references/NAME", "references/NAME/b"])
def test_alias_on_destination_refuses_the_whole_bundle(source, project, second):
    probe = source / "case"
    probe.touch()
    if not (source / "CASE").exists():
        pytest.skip("Destination filesystem distinguishes the names")
    probe.unlink()
    bundle = read_skill_bundle(str(source))
    first = "references/name/a" if second.endswith("/b") else "references/name"
    bundle.files = {first: "first", second: "second"}
    with pytest.raises(SkillBundleWriteError):
        write_skill_bundle(project, bundle, None)
    assert project.skills() == []
    assert list((project.path.parent / "skills").iterdir()) == []


def test_open_skill_directory_tracks_the_identified_version_across_a_move(
    source, project
):
    bundle = read_skill_bundle(str(source))
    original = write_skill_bundle(project, bundle, None)
    bundle.body = "replacement body"
    replacement = write_skill_bundle(project, bundle, None)
    assert original.id is not None
    with closing(
        project_records_by_id(Skill, "", {original.id}, project.path)
    ) as records:
        _, _, folder = next(records)
        if folder.fd is None:
            pytest.skip("Directory descriptors unavailable")
        folder.path.rename(folder.path.with_name("moved"))
        replacement.skill_md_path().parent.rename(folder.path)
        assert "Do the task." in read_open_file(folder, "SKILL.md")
        assert [f.path for f in list_open_files(folder)] == ["SKILL.md"]


def test_open_regular_file_compares_the_opened_identity(tmp_path, monkeypatch):
    (tmp_path / "record").write_text("first")
    (tmp_path / "sibling").write_text("second")
    with open_directory(tmp_path, []) as directory:
        sibling = directory.stat("sibling")
        monkeypatch.setattr(Directory, "stat", lambda self, name: sibling)
        with pytest.raises(UnsafeFile, match="changed during the read"):
            with open_regular_file(directory, "record", "record"):
                pytest.fail("A different file was made available")


def test_identity_read_retries_torn_json_in_the_same_folder(
    source, project, monkeypatch
):
    skill = write_skill_bundle(project, read_skill_bundle(str(source)), None)
    assert skill.id is not None and skill.path is not None
    metadata = skill.path
    original = metadata.read_bytes()
    metadata.write_bytes(b"{")
    sleeps = []

    def finish_save(delay):
        sleeps.append(delay)
        metadata.write_bytes(original)

    monkeypatch.setattr("kiln_ai.utils.torn_read.time.sleep", finish_save)
    assert [
        model.id
        for _, model, _ in project_records_by_id(Skill, "", {skill.id}, project.path)
    ] == [skill.id]
    assert len(sleeps) == 1
