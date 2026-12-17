from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_submodules,
    copy_metadata,
)

# Textual resolves its widget modules by name when mounting a screen.
hiddenimports = collect_submodules("textual.widgets")
datas = (
    copy_metadata("kiln-harness-tuner")
    + collect_data_files("kiln_harness_tuner", excludes=["**/.*"])
    + collect_data_files(
        "kiln_harness_tuner",
        include_py_files=True,
        includes=["demo_project/**/scorer.py"],
    )
    + collect_data_files("textual")
)
