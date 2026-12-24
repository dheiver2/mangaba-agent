"""Alias de ``mangaba_agent.mangaba_time``: os dois nomes são o mesmo módulo."""

import importlib
import sys

sys.modules[__name__] = importlib.import_module("mangaba_agent.mangaba_time")
