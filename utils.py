"""Alias de ``mangaba_agent.utils``: os dois nomes são o mesmo módulo."""

import importlib
import sys

sys.modules[__name__] = importlib.import_module("mangaba_agent.utils")
