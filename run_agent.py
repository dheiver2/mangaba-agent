"""Alias de ``mangaba_agent.run_agent``: os dois nomes são o mesmo módulo."""

import importlib
import sys

if __name__ == "__main__":
    import runpy

    runpy.run_module("mangaba_agent.run_agent", run_name="__main__")
else:
    sys.modules[__name__] = importlib.import_module("mangaba_agent.run_agent")
