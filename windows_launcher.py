"""Entry point for the portable Windows bundle and source checkout."""
import sys


def main():
    mode = sys.argv[1:2]
    if mode == ["--hook"]:
        del sys.argv[1]
        from clawd_pet.attention_hook import main as run
    elif mode == ["--mobile"]:
        del sys.argv[1]
        from clawd_pet.mobile_server import main as run
    elif mode in (["--install-hooks"], ["--remove-hooks"]):
        from clawd_pet.integrations import install_hooks
        install_hooks(remove=mode == ["--remove-hooks"])
        return
    else:
        from clawd_pet.app import main as run
    run()


if __name__ == "__main__":
    main()
