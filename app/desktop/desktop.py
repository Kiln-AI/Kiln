# Entry script of the desktop app, and the file pyinstaller builds from.
#
# Every multiprocessing child of the packaged app (code evals, code tools, PDF
# conversion) runs this script first, and `freeze_support()` hands the child
# its job and exits. Anything imported above that call is loaded again in each
# child, so keep this file to the stdlib and import the app inside `__main__`.
# PyInstaller's runtime hooks also run in each child, before this script.
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    multiprocessing.set_start_method("spawn", force=True)

    from app.desktop.studio_server.setup_certs import setup_certs

    setup_certs()

    if sys.argv[1:2] == ["harness-tuner"]:
        from kiln_harness_tuner.launch import main as tuner_main

        raise SystemExit(tuner_main(sys.argv[2:]))

    from app.desktop.desktop_main import main

    main()
